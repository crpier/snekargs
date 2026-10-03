"""Completion protocol, script generation, and real-shell execution."""

import asyncio
import os
from collections.abc import AsyncGenerator
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from re import search
from shlex import quote
from shutil import rmtree, which
from tempfile import mkdtemp
from typing import Annotated, Literal
from unittest.mock import patch

from pydantic import Field
from snektest import Param, assert_raises, fixture, load_fixture, test

from snekargs import CLI, Arg, BaseArgParser, Cmd, Delegated, Opt, ParserExit


class Serve(BaseArgParser, cli_name="serve"):
    """Serve the application."""

    mode: Opt[Literal["fast", "slow"]] = "fast"
    """Choose a mode."""
    tags: Opt[tuple[Literal["alpha", "beta"], ...]] = ()
    output: Opt[Path | None] = None
    verbose: Opt[bool] = False
    action: Arg[Literal["build", "test"]] = "build"


class Inspect(BaseArgParser, cli_name="inspect"):
    """Inspect files."""

    paths: Arg[tuple[Path, ...]] = ()


class Root(BaseArgParser, cli_name="snek-test"):
    verbose: Opt[bool] = False
    """Enable verbose logging."""
    command: Cmd[Serve | Delegated[Inspect]]


def _invoke(parser: type[BaseArgParser], tokens: list[str]) -> tuple[int, str, str]:
    output = StringIO()
    errors = StringIO()
    with (
        redirect_stdout(output),
        redirect_stderr(errors),
        assert_raises(SystemExit) as caught,
    ):
        parser.parse_args(tokens)
    assert isinstance(caught.exception.code, int)
    return caught.exception.code, output.getvalue(), errors.getvalue()


def _script(parser: type[BaseArgParser], shell: str) -> str:
    code, output, errors = _invoke(parser, ["completion", shell])
    assert code == 0, errors
    return output


async def _run_shell(shell: str, script: str) -> str:
    executable = os.environ.get(f"SNEKARGS_TEST_{shell.upper()}") or which(shell)
    assert executable, f"Install {shell} to run the shell integration tests"
    process = (
        await asyncio.create_subprocess_exec(
            executable,
            "--noprofile",
            "--norc",
            "-s",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        if shell == "bash"
        else await asyncio.create_subprocess_exec(
            executable,
            "-f" if shell == "zsh" else "--no-config",
            "-s" if shell == "zsh" else "-c",
            *([] if shell == "zsh" else [script]),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    )
    output, errors = await asyncio.wait_for(
        process.communicate(script.encode() if shell != "fish" else None), timeout=15
    )
    assert process.returncode == 0, errors.decode()
    assert not errors, errors.decode()
    return output.decode()


@test(
    [
        Param(
            (["--v"], ["candidate\t--verbose\tEnable verbose logging."]), "root-option"
        ),
        Param((["ser"], ["candidate\tserve\tServe the application."]), "command"),
        Param(
            (["ins"], ["candidate\tinspect\tInspect files. (delegated)"]), "delegated"
        ),
        Param(
            (["serve", "--mode", "s"], ["candidate\tslow\tChoose a mode."]), "pending"
        ),
        Param(
            (["serve", "--mode=s"], ["candidate\t--mode=slow\tChoose a mode."]),
            "attached",
        ),
        Param((["serve", "t"], ["candidate\ttest\t"]), "positional"),
        Param((["serve", "--", "t"], ["candidate\ttest\t"]), "end-options"),
        Param((["serve", "--", "--"], []), "end-options-no-flags"),
        Param((["serve", "--mode=fast", "--mo"], []), "consumed-option"),
        Param(
            (["serve", "--tags=alpha", "--ta"], ["candidate\t--tags\t"]), "repeatable"
        ),
        Param((["serve", "--output", "f"], ["directive\tpaths\t"]), "option-path"),
        Param((["serve", "--output=f"], ["directive\tpaths\t"]), "attached-path"),
        Param(
            (
                ["inspect", ""],
                [
                    "candidate\t--help\tShow help and exit.",
                    "candidate\tcompletion\tPrint a static shell completion script.",
                    "directive\tpaths\t",
                ],
            ),
            "positional-path",
        ),
        Param((["inspect", "--v"], ["directive\tpaths\t"]), "delegated-scope"),
        Param((["serve", "completion", "f"], ["candidate\tfish\t"]), "nested-builtin"),
        Param((["completion", "b"], ["candidate\tbash\t"]), "builtin"),
    ]
)
def completion_records(case: tuple[list[str], list[str]]) -> None:
    words, expected = case

    code, output, errors = _invoke(Root, ["__complete", "bash", "--", *words])

    assert code == 0, errors
    assert output.splitlines() == expected


@test([Param(shell, shell) for shell in ("bash", "zsh", "fish")])
def protocol_is_shell_independent(shell: str) -> None:
    _, output, _ = _invoke(Root, ["__complete", shell, "--", "--v"])

    assert output == "candidate\t--verbose\tEnable verbose logging.\n"


@test(
    [
        Param(["__complete"], "missing-shell"),
        Param(["__complete", "bash"], "missing-separator"),
        Param(["__complete", "powershell", "--", ""], "unsupported-hidden-shell"),
        Param(["__complete", "bash", "value", "--", ""], "misplaced-separator"),
        Param(["completion", "powershell"], "unsupported-shell"),
        Param(["completion", "bash", "extra"], "extra-script-token"),
    ]
)
def malformed_completion_exits(tokens: list[str]) -> None:
    code, _, errors = _invoke(Root, tokens)

    assert code == 2
    assert "error:" in errors


@test(
    [
        Param(
            ({"FISH_VERSION": "1", "ZSH_VERSION": "1", "BASH_VERSION": "1"}, "fish"),
            "fish-first",
        ),
        Param(({"ZSH_VERSION": "1", "BASH_VERSION": "1"}, "zsh"), "zsh-next"),
        Param(({"BASH_VERSION": "1"}, "bash"), "bash-next"),
        Param(({"SHELL": "/usr/bin/fish"}, "fish"), "shell-fallback"),
    ]
)
def shell_detection(case: tuple[dict[str, str], str]) -> None:
    environment, shell = case
    with patch.dict(os.environ, environment, clear=True):
        code, output, _ = _invoke(Root, ["completion"])

    assert code == 0
    assert output.startswith(f"# Static {shell} completion")


@test()
def detection_failure_is_actionable() -> None:
    with patch.dict(os.environ, {}, clear=True):
        code, _, errors = _invoke(Root, ["completion"])

    assert code == 2
    assert errors == "Unable to detect shell. Pass one of: bash, zsh, fish.\n"


@test()
def positional_can_escape_reserved_command() -> None:
    class Args(BaseArgParser, cli_name="args"):
        value: Arg[str]

    assert Args.parse_args(["--", "completion"]).value == "completion"


@test()
def injection_can_be_disabled() -> None:
    class Args(BaseArgParser, cli_name="args"):
        value: Arg[str]

    assert (
        Args.parse_argv(["completion"], inject_completion=False).value == "completion"
    )


@test()
def pending_scalar_offers_nothing_unrelated() -> None:
    class Args(BaseArgParser, cli_name="args"):
        number: Opt[int] = 1
        verbose: Opt[bool] = False

    _, output, _ = _invoke(Args, ["__complete", "bash", "--", "--number", ""])

    assert output == ""


@test()
def candidates_are_deduplicated() -> None:
    class Args(BaseArgParser, cli_name="args"):
        value: Arg[Literal["--help", "--help"]] = "--help"

    _, output, _ = _invoke(Args, ["__complete", "bash", "--", "--h"])

    assert len(output.splitlines()) == 1


@test([Param(shell, shell) for shell in ("bash", "zsh", "fish")])
def script_contains_reachable_schema(shell: str) -> None:
    script = _script(Root, shell)

    assert "--mode" in script
    assert "slow" in script
    assert "inspect" in script
    assert "__complete" not in script
    assert "python" not in script.lower()


@test(
    [Param(shell, shell) for shell in ("bash", "zsh", "fish")],
    [
        Param((["serve", "--mode", "s"], ["slow"]), "pending"),
        Param((["serve", "--mode=s"], ["--mode=slow"]), "attached"),
        Param((["serve", "--mode=fast", "--mo"], []), "consumed"),
        Param((["serve", "--tags=alpha", "--ta"], ["--tags"]), "repeatable"),
        Param((["serve", "--", "t"], ["test"]), "end-options"),
        Param((["serve", "--", "--"], []), "ended-options"),
        Param((["inspect", "--v"], []), "delegated"),
        Param((["serve", "completion", "f"], ["fish"]), "builtin"),
    ],
    mark="slow",
)
async def static_shell_resolution(
    shell: str, case: tuple[list[str], list[str]]
) -> None:
    words, expected = case
    script = _script(Root, shell)
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    function = match.group()
    quoted = " ".join(quote(word) for word in ["snek-test", *words])
    if shell == "bash":
        script += (
            f"\nCOMP_WORDS=({quoted}); COMP_CWORD={len(words)}\n{function}\n"
            'for candidate in "${COMPREPLY[@]}"; do printf "%s\\n" "$candidate"; done\n'
        )
    elif shell == "zsh":
        # _describe and _files need an interactive completion context. Capture
        # the native wrapper's calls while still executing its real resolver.
        script = "compdef() { :; }\n" + script
        script += (
            '_describe() { local entry; for entry in "${described[@]}"; '
            'do print -r -- "${entry%%:*}"; done; }\n_files() { :; }\n'
            f"words=({quoted}); CURRENT={len(words) + 1}\n{function}\n"
        )
    else:
        # Fish exposes its real completion machinery for noninteractive tests.
        line = " ".join(["snek-test", *words])
        script += f"\ncomplete -C {quote(line)}\n"

    output = await _run_shell(shell, script)

    assert [line.split("\t")[0] for line in output.splitlines()] == expected


@test(mark="slow")
async def bash_wordbreak_attached_value() -> None:
    script = _script(Root, "bash")
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    script += (
        f"\nCOMP_WORDS=(snek-test serve --mode = s); COMP_CWORD=4\n{match.group()}\n"
        'printf "%s\\n" "${COMPREPLY[@]}"\n'
    )

    assert await _run_shell("bash", script) == "slow\n"


@test([Param(shell, shell) for shell in ("bash", "zsh", "fish")], mark="slow")
async def shell_literal_quoting(shell: str) -> None:
    class Hostile(BaseArgParser, cli_name="hostile"):
        value: Opt[Literal["$(echo injected)", "a'b", "two words", "a:b", "a\\b"]] = (
            "a:b"
        )
        """Don't run $(echo injected), 100% literal."""

    script = _script(Hostile, shell)
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    function = match.group()
    if shell == "bash":
        script += (
            f"\nCOMP_WORDS=(hostile --value 'a'); COMP_CWORD=2\n{function}\n"
            'printf "%s\\n" "${COMPREPLY[@]}"\n'
        )
    elif shell == "zsh":
        script = "compdef() { :; }\n" + script
        script += (
            '_describe() { printf "%s\\n" "${replies[@]}"; }\n'
            f"words=(hostile --value 'a'); CURRENT=3\n{function}\n"
        )
    else:
        script += "\ncomplete -C 'hostile --value a'\n"

    output = await _run_shell(shell, script)

    assert set(line.split("\t")[0] for line in output.splitlines()) == {
        "a'b",
        "a:b",
        "a\\b",
    }


@test()
def percent_description_renders_literally() -> None:
    class Args(BaseArgParser, cli_name="args"):
        verbose: Opt[bool] = Field(False, description="100% %(prog)s %s literal")

    assert "100% %(prog)s %s literal" in Args.build_parser().format_help()


@fixture
async def path_directory() -> AsyncGenerator[Path]:
    """Create a path with spaces for shell-native filename completion."""
    directory_name = await asyncio.to_thread(mkdtemp, prefix="snekargs-")
    assert isinstance(directory_name, str)
    directory = Path(directory_name)
    await asyncio.to_thread((directory / "two words.txt").touch)
    try:
        yield directory
    finally:
        await asyncio.to_thread(rmtree, directory)


@test(
    [Param(shell, shell) for shell in ("bash", "fish")],
    [Param(False, "separate"), Param(True, "attached")],
    mark="slow",
)
async def native_path_completion(shell: str, attached: bool) -> None:
    directory = await load_fixture(path_directory())
    prefix = str(directory / "tw")
    script = _script(Root, shell)
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    words = ["snek-test", "serve"] + (
        ["--output=" + prefix] if attached else ["--output", prefix]
    )
    if shell == "bash":
        script += (
            f"\nCOMP_WORDS=({' '.join(quote(word) for word in words)})\n"
            f"COMP_CWORD={len(words) - 1}\n{match.group()}\n"
            'printf "%s\\n" "${COMPREPLY[@]}"\n'
        )
    else:
        script += f"\ncomplete -C {quote(' '.join(words))}\n"

    output = await _run_shell(shell, script)

    expected = ("--output=" if attached else "") + str(directory / "two words.txt")
    assert expected in [line.split("\t")[0] for line in output.splitlines()]


@test([Param(False, "separate"), Param(True, "attached")], mark="slow")
async def zsh_delegates_paths_to_native_helper(attached: bool) -> None:
    script = "compdef() { :; }\n" + _script(Root, "zsh")
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    words = ["snek-test", "serve"] + (
        ["--output=path"] if attached else ["--output", "path"]
    )
    script += (
        "compset() { print -r -- trim-attached-prefix; }\n"
        "_files() { print -r -- native-paths; }\n"
        f"words=({' '.join(quote(word) for word in words)})\n"
        f"CURRENT={len(words)}\n{match.group()}\n"
    )

    output = await _run_shell("zsh", script)

    assert output == ("trim-attached-prefix\n" if attached else "") + "native-paths\n"


@test(mark="slow")
async def bash_consumed_empty_attached_value() -> None:
    script = _script(Root, "bash")
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    script += (
        "\nCOMP_WORDS=(snek-test serve --mode= --verbose --v); COMP_CWORD=4\n"
        f"{match.group()}\n"
        'for candidate in "${COMPREPLY[@]}"; do printf "%s\\n" "$candidate"; done\n'
    )

    assert await _run_shell("bash", script) == ""


@test([Param(shell, shell) for shell in ("bash", "zsh", "fish")], mark="slow")
async def empty_pending_literal_prefix(shell: str) -> None:
    script = _script(Root, shell)
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    if shell == "bash":
        script += (
            f"\nCOMP_WORDS=(snek-test serve --mode ''); COMP_CWORD=3\n{match.group()}\n"
            'printf "%s\\n" "${COMPREPLY[@]}"\n'
        )
    elif shell == "zsh":
        script = "compdef() { :; }\n" + script
        script += (
            '_describe() { printf "%s\\n" "${replies[@]}"; }\n'
            f"words=(snek-test serve --mode ''); CURRENT=4\n{match.group()}\n"
        )
    else:
        script += "\ncomplete -C 'snek-test serve --mode '\n"

    output = await _run_shell(shell, script)

    assert {line.split("\t")[0] for line in output.splitlines()} == {"fast", "slow"}


@test([Param(shell, shell) for shell in ("bash", "zsh", "fish")], mark="slow")
async def static_candidates_are_deduplicated(shell: str) -> None:
    """A literal matching an option spelling produces one completion candidate."""

    class Args(BaseArgParser, cli_name="args"):
        value: Arg[Literal["--help"]] = "--help"

    script = _script(Args, shell)
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    if shell == "bash":
        script += (
            f"\nCOMP_WORDS=(args --h); COMP_CWORD=1\n{match.group()}\n"
            'printf "%s\\n" "${COMPREPLY[@]}"\n'
        )
    elif shell == "zsh":
        script = "compdef() { :; }\n" + script
        script += (
            '_describe() { printf "%s\\n" "${replies[@]}"; }\n'
            f"words=(args --h); CURRENT=2\n{match.group()}\n"
        )
    else:
        script += "\ncomplete -C 'args --h'\n"

    output = await _run_shell(shell, script)

    assert [line.split("\t")[0] for line in output.splitlines()] == ["--help"]


class Features(BaseArgParser, cli_name="features", version="1"):
    mode: Annotated[Opt[Literal["fast", "slow"]], CLI(aliases=("-m", "--style"))] = (
        "fast"
    )
    verbose: Annotated[Opt[bool], CLI(aliases=("-v",), negatable=True)] = False
    tags: Annotated[
        Opt[tuple[Literal["alpha", "beta"], ...]], CLI(aliases=("-t",))
    ] = ()


CASES: tuple[tuple[list[str], str, bool], ...] = (
    (["-m", "s"], "slow", True),
    (["--style=s"], "--style=slow", True),
    (["-m=s"], "-m=slow", True),
    (["-ms"], "-mslow", True),
    (["-vms"], "-vmslow", True),
    (["-vm", "s"], "slow", True),
    (["-mslow", "--m"], "--mode", False),
    (["-vmslow", "--v"], "--verbose", False),
    (["--no-verbose", "--v"], "--verbose", False),
    (["-talpha", "-t"], "-t", True),
    (["--no"], "--no-verbose", True),
    (["--vers"], "--version", True),
)


@test([Param(case, str(case[0])) for case in CASES])
def protocol_handles_aliases(case: tuple[list[str], str, bool]) -> None:
    """The debugging resolver understands every advertised spelling."""
    tokens, candidate, expected = case
    with assert_raises(ParserExit) as caught:
        Features.parse_safe(["__complete", "bash", "--", *tokens])

    candidates = [line.split("\t")[1] for line in caught.exception.stdout.splitlines()]
    assert (candidate in candidates) is expected


@test(
    [
        Param((shell, *case), f"{shell}-{case[0]}")
        for shell in ("bash", "zsh", "fish")
        for case in CASES
    ],
    mark="slow",
)
async def static_aliases_match_protocol(case: tuple[str, list[str], str, bool]) -> None:
    """Native engines must agree with the protocol after aliases and groups."""
    shell, tokens, candidate, expected = case
    script = _script(Features, shell)
    match = search(r"_snekargs_[a-f0-9]+", script)
    assert match
    words = " ".join(quote(word) for word in ["features", *tokens])
    if shell == "bash":
        script += f"\nCOMP_WORDS=({words}); COMP_CWORD={len(tokens)}\n{match.group()}\n"
        script += 'printf "%s\\n" "${COMPREPLY[@]}"\n'
    elif shell == "zsh":
        script = "compdef() { :; }\n" + script
        script += '_describe() { printf "%s\\n" "${replies[@]}"; }\n'
        script += f"words=({words}); CURRENT={len(tokens) + 1}\n{match.group()}\n"
    else:
        script += f"\ncomplete -C {quote('features ' + ' '.join(tokens))}\n"

    output = await _run_shell(shell, script)

    candidates = [line.split("\t")[0] for line in output.splitlines()]
    assert (candidate in candidates) is expected, output
