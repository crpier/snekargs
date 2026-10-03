"""Extract a top-level JSON key from a file or standard input."""

import asyncio
import sys
from json import JSONDecodeError, dumps, loads
from pathlib import Path
from typing import Any

from snekargs import (
    Arg,
    Command,
    Opt,
    Parameter,
    SnekargsError,
)


class JsonPick(Command, cli_name="jsonpick", version="0.1.0"):
    """Extract a key without interpreting it as a dotted path."""

    key: Arg[str]
    source: Opt[Path | None] = Parameter(
        None, aliases=("-s", "--file"), env="JSONPICK_FILE"
    )
    """Read this UTF-8 file instead of stdin."""
    pretty: Opt[bool] = Parameter(True, aliases=("-p",), negatable=True)
    """Indent the extracted JSON value."""


class JsonPickError(SnekargsError):
    """The source is unreadable, malformed, or missing the requested key."""


def _extract(source: Path | None, key: str) -> Any:
    """Keep blocking file and stdin reads inside an executor."""
    try:
        text = (
            sys.stdin.read() if source is None else source.read_text(encoding="utf-8")
        )
        document = loads(text)
    except (OSError, UnicodeError, JSONDecodeError) as e:
        raise JsonPickError("Cannot read a valid UTF-8 JSON document") from e
    if not isinstance(document, dict) or key not in document:
        raise JsonPickError(f"No top-level key {key!r}")
    return document[key]


async def main() -> int:
    """Write the selected value as JSON; never evaluate input as Python code."""
    try:
        args = JsonPick.parse_cli()
        selected = await asyncio.to_thread(_extract, args.source, args.key)
        print(dumps(selected, indent=2 if args.pretty else None, ensure_ascii=False))
    except JsonPickError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
