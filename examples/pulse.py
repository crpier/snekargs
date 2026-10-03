"""A small CLI demonstrating nested models, validation, and repeated options."""

from pathlib import Path
from typing import Literal

from snekargs import (
    Arg,
    Cmd,
    Command,
    Delegated,
    Opt,
    Parameter,
)


class Build(Command, cli_name="build"):
    """Build a project."""

    project: Arg[Path]
    """Project directory."""

    release: Opt[bool] = False
    """Enable release mode."""

    tags: Opt[tuple[str, ...]] = ()
    """Include a tag. May be repeated."""


class Serve(Command, cli_name="serve"):
    """Serve the application."""

    host: Opt[Literal["localhost", "0.0.0.0"]] = "localhost"
    port: Opt[int] = Parameter(8000, ge=1, le=65535)
    """Listening port."""


class Pulse(Command, cli_name="pulse"):
    """Build or serve a project."""

    verbose: Opt[bool] = False
    """Enable verbose logging."""

    command: Cmd[Build | Delegated[Serve]]


def main() -> int:
    """Print validated arguments as JSON, or report model validation errors."""
    args = Pulse.parse_cli()
    print(args.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
