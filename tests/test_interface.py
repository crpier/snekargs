"""Declaration configuration and explicit library/process parsing contracts."""

import asyncio
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from unittest.mock import patch

from pydantic import Field
from snektest import Param, assert_raises, test

from snekargs import (
    Arg,
    ArgumentValidationError,
    BaseArgParser,
    Cmd,
    Command,
    Delegated,
    Opt,
    Parameter,
    ParserDefinitionError,
    ParserExit,
)


class Server(Command, cli_name="server", version="1.2.3"):
    port: Opt[int] = Parameter(8000, aliases=("-p",), env="SNEKARGS_PORT", ge=1)


@test()
def parameter_alias_selects_option() -> None:
    assert Server.parse(["-p9000"]).port == 9000


@test()
def parameter_environment_supplies_default() -> None:
    with patch.dict("os.environ", {"SNEKARGS_PORT": "9001"}):
        assert Server.parse([]).port == 9001


@test()
def parameter_constraints_validate_input() -> None:
    with assert_raises(ArgumentValidationError):
        Server.parse(["-p0"])


@test()
def parameter_default_is_validated_when_requested() -> None:
    class Invalid(Command, cli_name="invalid"):
        count: Opt[int] = Parameter(0, ge=1, validate_default=True)

    with assert_raises(ArgumentValidationError):
        Invalid.parse([])


@test()
def required_parameter_has_no_implicit_default() -> None:
    class Required(Command, cli_name="required"):
        name: Opt[str] = Parameter(description="Account name.")

    with assert_raises(ParserExit) as caught:
        Required.parse([])

    assert caught.exception.status == 2


@test()
def positional_parameter_preserves_constraints() -> None:
    class Named(Command, cli_name="named"):
        name: Arg[str] = Parameter(min_length=2)

    with assert_raises(ArgumentValidationError):
        Named.parse(["x"])


@test()
def option_settings_on_positionals_are_rejected() -> None:
    class Invalid(Command, cli_name="invalid"):
        name: Arg[str] = Parameter(aliases=("-n",))

    with assert_raises(ParserDefinitionError):
        Invalid.parse(["name"])


@test()
def parameter_negation_overrides_default() -> None:
    class Cached(Command, cli_name="cached"):
        cache: Opt[bool] = Parameter(True, negatable=True)

    assert Cached.parse(["--no-cache"]).cache is False


@test()
def reusable_logical_type_keeps_its_constraints() -> None:
    type Port = Annotated[int, Field(ge=1, le=65535)]

    class Typed(Command, cli_name="typed"):
        port: Opt[Port] = Parameter(8000, aliases=("-p",))

    with assert_raises(ArgumentValidationError):
        Typed.parse(["-p65536"])


@test()
def parameter_description_supplies_help() -> None:
    class Described(Command, cli_name="described"):
        port: Opt[int] = Parameter(8000, description="Listening port.")

    with assert_raises(ParserExit) as caught:
        Described.parse(["--help"])

    assert "Listening port." in caught.exception.stdout


@test(
    [Param(tokens, repr(tokens)) for tokens in (["--help"], ["--version"], ["--bad"])]
)
def parse_captures_terminal_output(tokens: list[str]) -> None:
    stdout, stderr = StringIO(), StringIO()

    with redirect_stdout(stdout), redirect_stderr(stderr), assert_raises(ParserExit):
        Server.parse(tokens)

    assert stdout.getvalue() == stderr.getvalue() == ""


@test()
def parse_cli_returns_the_declared_model() -> None:
    assert isinstance(Server.parse_cli(["-p9000"]), Server)


@test()
def parse_cli_reads_process_arguments() -> None:
    with patch.object(sys, "argv", ["server", "-p9002"]):
        assert Server.parse_cli().port == 9002


@test()
def parse_cli_preserves_explicit_empty_tokens() -> None:
    with patch.object(sys, "argv", ["server", "--bad"]):
        assert Server.parse_cli([]).port == 8000


@test(
    [
        Param((["--help"], 0, "usage:"), "help"),
        Param((["--version"], 0, "server 1.2.3"), "version"),
        Param((["--bad"], 2, "unrecognized arguments"), "grammar"),
        Param((["-p0"], 2, "Invalid argument values"), "validation"),
    ]
)
def parse_cli_prints_exit_diagnostics(case: tuple[list[str], int, str]) -> None:
    tokens, status, expected = case
    stdout, stderr = StringIO(), StringIO()

    with (
        redirect_stdout(stdout),
        redirect_stderr(stderr),
        assert_raises(SystemExit) as caught,
    ):
        Server.parse_cli(tokens)

    assert caught.exception.code == status
    assert expected in (stdout.getvalue() if status == 0 else stderr.getvalue())
    assert (stderr.getvalue() if status == 0 else stdout.getvalue()) == ""


@test()
def parse_cli_leaves_definition_failures_as_exceptions() -> None:
    class Invalid(Command):
        pass

    with assert_raises(ParserDefinitionError):
        Invalid.parse_cli([])


@test()
def delegated_help_uses_the_selected_execution_policy() -> None:
    class Root(Command, cli_name="root"):
        command: Cmd[Delegated[Server]]

    with assert_raises(ParserExit) as caught:
        Root.parse(["server", "--help"])

    assert caught.exception.stderr == ""
    assert "--port" in caught.exception.stdout
    assert caught.exception.status == 0


@test()
def legacy_base_is_the_same_declaration_type() -> None:
    assert BaseArgParser is Command


@test()
def parse_completion_uses_parameter_aliases() -> None:
    with assert_raises(ParserExit) as caught:
        Server.parse(["__complete", "bash", "--", "-"])

    assert "candidate\t-p\t" in caught.exception.stdout.splitlines()
    assert caught.exception.status == 0


@test()
def parse_cli_prints_completion_script() -> None:
    stdout, stderr = StringIO(), StringIO()

    with (
        redirect_stdout(stdout),
        redirect_stderr(stderr),
        assert_raises(SystemExit) as caught,
    ):
        Server.parse_cli(["completion", "bash"])

    assert caught.exception.code == 0
    assert "complete -F" in stdout.getvalue()
    assert stderr.getvalue() == ""


@test()
async def public_types_reject_invalid_usage() -> None:
    """Check accepted inference and rejected calls with the actual type checker."""
    positive = """from typing import assert_type
from snekargs import Arg, Cmd, Command, Opt, Parameter
class Child(Command, cli_name="child"):
    name: Arg[str] = Parameter(min_length=1)
    port: Opt[int] = Parameter(8000, aliases=("-p",))
class Root(Command, cli_name="root"):
    command: Cmd[Child]
assert_type(Child.parse(["name"]), Child)
assert_type(Child.parse_cli(["name"]), Child)
assert_type(Child.parse(["name"]).port, int)
assert_type(Root.parse(["child", "name"]).command, Child)
Child(name="name")
"""
    invalid = {
        "attribute": 'port: str = Child.parse(["name"]).port\n',
        "tokens": "Child.parse([1])\n",
        "implicit_argv": "Child.parse()\n",
        "aliases": 'Parameter(aliases="-p")\n',
        "constructor": "Child(name=1)\n",
    }
    # File operations are offloaded; only ty's subprocess runs on the event loop.
    directory = await asyncio.to_thread(TemporaryDirectory, prefix="snekargs-types-")
    try:
        assert isinstance(directory.name, str)
        source = Path(directory.name) / "contract.py"
        for name, extra in {"valid": "", **invalid}.items():
            await asyncio.to_thread(source.write_text, positive + extra)
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "ty",
                "check",
                str(source),
                "--python",
                sys.executable,
                cwd=directory.name,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            output, _ = await process.communicate()
            assert (process.returncode == 0) == (name == "valid"), (
                f"{name}: {output.decode()}"
            )
    finally:
        await asyncio.to_thread(directory.cleanup)


@test()
def help_shows_declared_default() -> None:
    with assert_raises(ParserExit) as caught:
        Server.parse(["--help"])

    assert "(default: 8000)" in caught.exception.stdout


@test()
def help_defaults_do_not_follow_environment() -> None:
    with patch.dict("os.environ", {"SNEKARGS_PORT": "9001"}):
        with assert_raises(ParserExit) as caught:
            Server.parse(["--help"])

    assert "(default: 8000)" in caught.exception.stdout
    assert "9001" not in caught.exception.stdout


@test()
def help_escapes_default_percent_signs() -> None:
    class Percentage(Command, cli_name="percentage"):
        template: Opt[str] = "100% %(prog)s"

    assert "(default: '100% %(prog)s')" in Percentage.build_parser().format_help()


@test()
def required_parameters_have_no_help_default() -> None:
    class Required(Command, cli_name="required"):
        name: Arg[str]
        count: Opt[int]

    assert "(default:" not in Required.build_parser().format_help()


@test()
def help_represents_empty_repeated_default() -> None:
    class Tagged(Command, cli_name="tagged"):
        tags: Opt[tuple[str, ...]] = ()

    assert "(default: ())" in Tagged.build_parser().format_help()


@test()
def help_shows_negatable_boolean_default() -> None:
    class Cached(Command, cli_name="cached"):
        cache: Opt[bool] = Parameter(True, negatable=True)

    assert "(default: True)" in Cached.build_parser().format_help()


@test()
def positional_help_shows_nullable_default() -> None:
    class OptionalName(Command, cli_name="optional-name"):
        name: Arg[str | None] = None

    assert "(default: None)" in OptionalName.build_parser().format_help()
