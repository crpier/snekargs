"""A greeting and text-counting CLI built with typed command declarations."""

import asyncio
import sys
from pathlib import Path
from typing import Literal

from snekargs import Arg, Cmd, Command, Delegated, Opt, Parameter

__all__ = ["Count", "Greet", "Tiny", "main", "run"]


class Greet(Command, cli_name="greet"):
    """Say hello, with a few optional flourishes."""

    name: Arg[str] = Parameter(min_length=1, description="Who to greet.")
    times: Opt[int] = Parameter(1, aliases=("-n",), env="TINY_TIMES", ge=1, le=5)
    """Repeat the greeting, between one and five times."""
    style: Opt[Literal["casual", "formal"]] = "casual"
    """Choose the greeting style."""
    tags: Opt[tuple[str, ...]] = Parameter((), aliases=("-t",))
    """Append a tag. Repeat this option for more tags."""
    punctuation: Opt[bool] = Parameter(True, negatable=True)
    """Finish each greeting with an exclamation mark."""


class Count(Command, cli_name="count"):
    """Count words or lines in a UTF-8 text file."""

    file: Arg[Path]
    """Text file to read. Shell completion suggests paths."""
    unit: Opt[Literal["words", "lines"]] = Parameter("words", aliases=("-u",))
    """What to count. An empty file has zero lines."""


class Tiny(Command, cli_name="tiny", version="0.1.0"):
    """Greet a friend or count a text file."""

    verbose: Opt[bool] = Parameter(False, aliases=("-v",))
    """Print the validated command as JSON to stderr."""
    command: Cmd[Greet | Delegated[Count]]


async def run(args: Tiny) -> int:
    """Dispatch typed commands; keep file IO off the event loop."""
    if args.verbose:
        print(args.model_dump_json(indent=2), file=sys.stderr)
    command = args.command
    if isinstance(command, Greet):
        greeting = "Hello" if command.style == "casual" else "Good day"
        tags = "".join(f" [{tag}]" for tag in command.tags)
        punctuation = "!" if command.punctuation else ""
        for _ in range(command.times):
            print(f"{greeting}, {command.name}{punctuation}{tags}")
        return 0
    try:
        text = await asyncio.to_thread(command.file.read_text, encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(f"Cannot read {command.file}: {error}", file=sys.stderr)
        return 1
    count = len(text.split() if command.unit == "words" else text.splitlines())
    print(f"{count} {command.unit}")
    return 0


def main() -> int:
    """Let snekargs own help, completion, and invalid-input exit codes."""
    return asyncio.run(run(Tiny.parse_cli()))
