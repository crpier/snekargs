"""Schema-driven completion resolution and command-line entrypoints."""

import os
import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from snekargs.schema import CLIField, Schema


@dataclass(frozen=True)
class Completion:
    """A candidate or shell-native completion directive."""

    description: str
    kind: str
    value: str

    def record(self) -> str:
        # The debugging protocol is line-oriented, even for unusual literals.
        value = (
            self.value.replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
        )
        return f"{self.kind}\t{value}\t{self.description}"


def resolve(schema: Schema, words: Sequence[str]) -> list[Completion]:
    """Resolve an active prefix against the consumed words in its parser scope."""
    prefix = words[-1] if words else ""
    consumed = words[:-1]
    seen: set[str] = set()
    position = 0
    ended = False
    pending: CLIField | None = None
    builtin = False
    fresh = True
    for token in consumed:
        if builtin:
            return []
        if fresh and token == "completion":
            builtin = True
            fresh = False
            continue
        fresh = False
        if pending is not None:
            pending = None
            continue
        if token == "--" and not ended:
            ended = True
            continue
        if not ended:
            flag, separator, _ = token.partition("=")
            option = next(
                (
                    field
                    for field in schema.fields
                    if field.kind == "option" and flag in field.flags
                ),
                None,
            )
            if option is not None:
                seen.add(option.name)
                if option.scalar is not bool and not separator:
                    pending = option
                continue
            branch = next(
                (
                    branch
                    for field in schema.fields
                    for branch in field.branches
                    if branch.schema.name == token
                ),
                None,
            )
            if branch is not None:
                schema = branch.schema
                seen = set()
                position = 0
                ended = False
                fresh = True
                continue
            if token.startswith("-") and not token.startswith("--"):
                remaining = token[1:]
                while remaining:
                    short = "-" + remaining[0]
                    remaining = remaining[1:]
                    option = next(
                        (
                            field
                            for field in schema.fields
                            if field.kind == "option" and short in field.flags
                        ),
                        None,
                    )
                    if option is None:
                        break
                    seen.add(option.name)
                    if option.scalar is not bool:
                        if not remaining:
                            pending = option
                        remaining = ""
                        break
                else:
                    continue
                if option is not None:
                    continue
            if token.startswith("--"):
                return []
        position += 1

    records: list[Completion] = []

    def offer(value: str, description: str = "") -> None:
        if value.startswith(prefix):
            record = Completion(description, "candidate", value)
            if not any(
                item.kind == "candidate" and item.value == value for item in records
            ):
                records.append(record)

    def values(field: CLIField, attachment: str = "") -> None:
        for choice in field.choices:
            offer(attachment + choice, field.description)
        if field.scalar is Path:
            directive = Completion("", "directive", "paths")
            if directive not in records:
                records.append(directive)

    if builtin:
        for shell in ("bash", "zsh", "fish"):
            offer(shell)
        return records
    if pending is not None:
        values(pending)
        return records
    if not ended and prefix.startswith("-") and "=" in prefix:
        flag = prefix.partition("=")[0]
        option = next(
            (
                field
                for field in schema.fields
                if field.kind == "option" and flag in field.flags
            ),
            None,
        )
        if option is not None and option.scalar is not bool:
            values(option, flag + "=")
        return records
    if not ended and prefix.startswith("-") and not prefix.startswith("--"):
        for index in range(1, len(prefix)):
            option = next(
                (
                    field
                    for field in schema.fields
                    if field.kind == "option" and "-" + prefix[index] in field.flags
                ),
                None,
            )
            if option is None:
                break
            if option.scalar is not bool:
                if index + 1 < len(prefix):
                    values(option, prefix[: index + 1])
                    return records
                break
    if not ended:
        for field in schema.fields:
            if field.kind == "option" and (field.repeated or field.name not in seen):
                for flag in field.flags:
                    offer(flag, field.description)
            for branch in field.branches:
                offer(branch.schema.name, branch.description)
        offer("--help", "Show help and exit.")
        if schema.version is not None:
            offer("--version", "Show version and exit.")
        if fresh:
            offer("completion", "Print a static shell completion script.")
    positionals = [field for field in schema.fields if field.kind == "argument"]
    if position < len(positionals):
        values(positionals[position])
    elif positionals and positionals[-1].repeated:
        values(positionals[-1])
    return records


def intercept_completion(
    schema: Schema, tokens: Sequence[str], parser: ArgumentParser
) -> None:
    """Handle reserved first-token commands before argparse checks user grammar."""
    if not tokens or tokens[0] not in ("completion", "__complete"):
        return
    shells = ("bash", "zsh", "fish")
    if tokens[0] == "__complete":
        if len(tokens) < 3 or tokens[1] not in shells or tokens[2] != "--":
            parser.error("usage: __complete <bash|zsh|fish> -- <words...>")
        for record in resolve(schema, tokens[3:]):
            parser._print_message(record.record() + "\n", sys.stdout)
        parser.exit(0)
    if len(tokens) > 2:
        parser.error("usage: completion [bash|zsh|fish]")
    shell = tokens[1] if len(tokens) == 2 else None
    if shell is None:
        for variable, candidate in (
            ("FISH_VERSION", "fish"),
            ("ZSH_VERSION", "zsh"),
            ("BASH_VERSION", "bash"),
        ):
            if variable in os.environ:
                shell = candidate
                break
        if shell is None:
            candidate = Path(os.environ.get("SHELL", "")).name
            shell = candidate if candidate in shells else None
    if shell is None:
        parser.exit(2, "Unable to detect shell. Pass one of: bash, zsh, fish.\n")
    if shell not in shells:
        parser.error("unsupported shell; choose bash, zsh, or fish")
    from snekargs.scripts import render_script

    parser._print_message(render_script(schema, shell), sys.stdout)
    parser.exit(0)
