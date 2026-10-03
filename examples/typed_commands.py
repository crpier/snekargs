"""Static result contracts for commands, nested selections, and parameters."""

from pathlib import Path
from typing import TYPE_CHECKING, assert_type

from snekargs import Arg, Cmd, Command, Opt, Parameter


class Build(Command, cli_name="build"):
    project: Arg[Path]
    jobs: Opt[int] = Parameter(4, aliases=("-j",), ge=1)


class Serve(Command, cli_name="serve"):
    port: Opt[int] = Parameter(8000, aliases=("-p",), env="PORT", ge=1, le=65535)


class App(Command, cli_name="app"):
    command: Cmd[Build | Serve]


if TYPE_CHECKING:
    assert_type(Build.parse(["."]), Build)
    assert_type(Build.parse_cli(["."]), Build)
    assert_type(Build.parse(["."]).project, Path)
    assert_type(Build.parse(["."]).jobs, int)

    args = App.parse(["serve"])
    assert_type(args.command, Build | Serve)
    if isinstance(args.command, Serve):
        assert_type(args.command.port, int)
    else:
        assert_type(args.command.project, Path)
