"""Public extension behavior: aliases, environment bindings, and embedded parsing."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from typing import Annotated, Any, Literal, Self
from unittest.mock import patch

from pydantic import Field, create_model, model_validator
from snektest import Param, assert_raises, test

from snekargs import (
    CLI,
    Arg,
    ArgumentValidationError,
    BaseArgParser,
    Cmd,
    Delegated,
    Opt,
    ParserDefinitionError,
    ParserExit,
)

type Count = Opt[int]
type Repeated[T] = Opt[tuple[T, ...]]
type Choice = Literal["fast", "slow"]
type Port = Annotated[int, Field(ge=1, le=65535)]


@test()
def marker_type_alias_is_exposed() -> None:
    """PEP 695 aliases cannot silently hide a CLI field."""

    class Args(BaseArgParser, cli_name="args"):
        count: Count

    assert Args.parse_safe(["--count=5"]).count == 5


@test()
def generic_alias_is_specialized() -> None:
    """Specialized parameters determine each repeated scalar conversion."""

    class Args(BaseArgParser, cli_name="args"):
        counts: Repeated[int]

    assert Args.parse_safe(["--counts=1", "--counts=2"]).counts == (1, 2)


@test()
def aliased_literals_supply_choices() -> None:
    """Aliases inside markers retain literal choices in help."""

    class Args(BaseArgParser, cli_name="args"):
        mode: Opt[Choice] = "fast"

    assert next(Args.iter_cli_fields()).choices == ("fast", "slow")


@test()
def aliased_constraints_still_validate() -> None:
    """Schema inspection must not replace the model's Pydantic annotations."""

    class Args(BaseArgParser, cli_name="args"):
        port: Opt[Port]

    with assert_raises(ArgumentValidationError):
        Args.parse_safe(["--port=0"])


@test()
def command_alias_selects_model() -> None:
    """A command union can itself be wrapped in a type alias."""

    class Child(BaseArgParser, cli_name="child"):
        pass

    type Command = Cmd[Delegated[Child]]

    class Root(BaseArgParser, cli_name="root"):
        command: Command

    assert isinstance(Root.parse_safe(["child"]).command, Child)


@test()
def unspecialized_generic_alias_is_rejected() -> None:
    """An unbound alias parameter has no concrete CLI conversion."""

    class Args(BaseArgParser, cli_name="args"):
        values: Repeated

    with assert_raises(ParserDefinitionError):
        Args.build_parser()


@test([Param(flag, flag) for flag in ("--count", "-c", "--number")])
def explicit_aliases_parse(flag: str) -> None:
    """Explicit spellings populate the declared Python field."""

    class Args(BaseArgParser, cli_name="args"):
        count: Annotated[Opt[int], CLI(aliases=("-c", "--number"))]

    assert Args.parse_safe([flag, "3"]).count == 3


@test(
    [Param(tokens, str(tokens)) for tokens in (["-vn3"], ["-v", "-n3"], ["-vn", "3"])]
)
def short_groups_parse(tokens: list[str]) -> None:
    """Argparse handles grouped flags and short attached values."""

    class Args(BaseArgParser, cli_name="args"):
        verbose: Annotated[Opt[bool], CLI(aliases=("-v",))] = False
        number: Annotated[Opt[int], CLI(aliases=("-n",))]

    assert Args.parse_safe(tokens).number == 3


@test(
    [
        Param(tokens, str(tokens))
        for tokens in (["--no-cache"], ["--cache", "--no-cache"], ["--no-memo"])
    ]
)
def negation_disables_true_default(tokens: list[str]) -> None:
    """Negative forms apply to canonical and aliased long options."""

    class Args(BaseArgParser, cli_name="args"):
        cache: Annotated[Opt[bool], CLI(aliases=("--memo",), negatable=True)] = True

    assert Args.parse_safe(tokens).cache is False


@test()
def last_boolean_spelling_wins() -> None:
    """Repeated positive/negative forms follow normal argparse assignment order."""

    class Args(BaseArgParser, cli_name="args"):
        cache: Annotated[Opt[bool], CLI(negatable=True)] = True

    assert Args.parse_safe(["--no-cache", "--cache"]).cache is True


@test(
    [
        Param(CLI(aliases=("-h",)), "help"),
        Param(CLI(aliases=("--value",)), "canonical-duplicate"),
        Param(CLI(aliases=("-x", "-x")), "duplicate"),
        Param(CLI(aliases=("plain",)), "no-dashes"),
        Param(CLI(aliases=("--x=y",)), "equals"),
        Param(CLI(aliases=("-long",)), "long-single-dash"),
        Param(CLI(env="BAD=NAME"), "bad-env"),
        Param(CLI(negatable=True), "nonboolean-negation"),
    ]
)
def invalid_option_settings_fail_lazily(config: CLI) -> None:
    """Ambiguous or malformed declarations cannot reach argparse."""
    parser = create_model(
        "Args",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "args"},
        value=(Annotated[Opt[str], config], "x"),
    )

    with assert_raises(ParserDefinitionError):
        parser.build_parser()


@test()
def generated_negative_name_collisions_are_rejected() -> None:
    """Automatic negative flags share the same uniqueness checks as aliases."""

    class Args(BaseArgParser, cli_name="args"):
        cache: Annotated[Opt[bool], CLI(negatable=True)] = False
        no_cache: Opt[str] = "value"

    with assert_raises(ParserDefinitionError):
        Args.build_parser()


@test(
    [
        Param(annotation, str(annotation))
        for annotation in (
            Annotated[str, CLI(env="VALUE")],
            Annotated[Arg[str], CLI(env="VALUE")],
        )
    ]
)
def option_settings_require_marker(annotation: Any) -> None:
    """Settings must not be silently ignored on unmarked or positional fields."""
    parser = create_model(
        "Args",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "args"},
        value=(annotation, ...),
    )

    with assert_raises(ParserDefinitionError):
        parser.build_parser()


@test()
def environment_satisfies_required_option() -> None:
    """A configured environment binding counts as an explicitly provided value."""

    class Args(BaseArgParser, cli_name="args"):
        port: Annotated[Opt[int], CLI(env="SNEK_PORT")]

    with patch.dict("os.environ", {"SNEK_PORT": "9000"}):
        parsed = Args.parse_safe([])

    assert parsed.port == 9000


@test()
def cli_overrides_invalid_environment() -> None:
    """An overridden environment value is never converted or validated."""

    class Args(BaseArgParser, cli_name="args"):
        port: Annotated[Opt[int], CLI(aliases=("-p",), env="SNEK_PORT")]

    with patch.dict("os.environ", {"SNEK_PORT": "broken"}):
        parsed = Args.parse_safe(["-p=9001"])

    assert parsed.port == 9001


@test(
    [
        Param(("true", True), "true"),
        Param(("OFF", False), "off"),
        Param(("1", True), "one"),
        Param(("no", False), "no"),
    ]
)
def environment_boolean(case: tuple[str, bool]) -> None:
    """Environment booleans use an explicit documented vocabulary."""

    class Args(BaseArgParser, cli_name="args"):
        cache: Annotated[Opt[bool], CLI(env="SNEK_CACHE", negatable=True)] = True

    with patch.dict("os.environ", {"SNEK_CACHE": case[0]}):
        parsed = Args.parse_safe([])

    assert parsed.cache is case[1]


@test()
def environment_repeated_values_use_json() -> None:
    """JSON arrays preserve spaces and commas inside individual values."""

    class Args(BaseArgParser, cli_name="args"):
        tags: Annotated[Opt[tuple[str, ...]], CLI(env="SNEK_TAGS")] = ()

    with patch.dict("os.environ", {"SNEK_TAGS": '["a,b", "two words"]'}):
        parsed = Args.parse_safe([])

    assert parsed.tags == ("a,b", "two words")


@test()
def repeated_cli_replaces_environment() -> None:
    """Repeated options replace, rather than append to, environment defaults."""

    class Args(BaseArgParser, cli_name="args"):
        tags: Annotated[Opt[tuple[str, ...]], CLI(env="SNEK_TAGS")] = ()

    with patch.dict("os.environ", {"SNEK_TAGS": '["default"]'}):
        parsed = Args.parse_safe(["--tags=cli"])

    assert parsed.tags == ("cli",)


@test()
def environment_errors_have_safe_structure() -> None:
    """Environment diagnostics identify the binding without retaining raw secrets."""

    class Args(BaseArgParser, cli_name="args"):
        port: Annotated[Opt[int], CLI(env="SNEK_PORT")]

    with (
        patch.dict("os.environ", {"SNEK_PORT": "secret-value"}),
        assert_raises(ArgumentValidationError) as caught,
    ):
        Args.parse_safe([])

    assert caught.exception.issues[0].code == "environment_value"
    assert "secret-value" not in str(caught.exception)


@test()
def unused_branch_environment_is_not_evaluated() -> None:
    """Only the selected command contributes environment bindings."""

    class Child(BaseArgParser, cli_name="child"):
        port: Annotated[Opt[int], CLI(env="SNEK_PORT")]

    class Other(BaseArgParser, cli_name="other"):
        pass

    class Root(BaseArgParser, cli_name="root"):
        command: Cmd[Child | Other]

    with patch.dict("os.environ", {"SNEK_PORT": "broken"}):
        parsed = Root.parse_safe(["other"])

    assert isinstance(parsed.command, Other)


@test()
def help_does_not_read_environment_values() -> None:
    """Help is independent of deployment secrets and malformed environment values."""

    class Args(BaseArgParser, cli_name="args"):
        port: Annotated[Opt[int], CLI(env="SNEK_PORT")]

    with (
        patch.dict("os.environ", {"SNEK_PORT": "secret-value"}),
        assert_raises(ParserExit) as caught,
    ):
        Args.parse_safe(["--help"])

    assert "secret-value" not in caught.exception.stdout


@test(
    [
        Param(tokens, str(tokens))
        for tokens in (
            ["--help"],
            ["--version"],
            ["completion", "bash"],
            ["__complete", "bash", "--", ""],
        )
    ]
)
def safe_information_commands_are_captured(tokens: list[str]) -> None:
    """Successful early exits return output without printing to process streams."""

    class Args(BaseArgParser, cli_name="args", version="1.2.3"):
        count: Opt[int]

    stdout, stderr = StringIO(), StringIO()
    with (
        redirect_stdout(stdout),
        redirect_stderr(stderr),
        assert_raises(ParserExit) as caught,
    ):
        Args.parse_safe(tokens)

    assert caught.exception.status == 0
    assert caught.exception.stdout
    assert stdout.getvalue() == stderr.getvalue() == ""


@test(
    [
        Param(tokens, str(tokens))
        for tokens in ([], ["--count=no"], ["--unknown"], ["completion", "no-shell"])
    ]
)
def safe_grammar_errors_are_captured(tokens: list[str]) -> None:
    """Grammar failures remain distinguishable from model validation failures."""

    class Args(BaseArgParser, cli_name="args"):
        count: Opt[int]

    with assert_raises(ParserExit) as caught:
        Args.parse_safe(tokens)

    assert caught.exception.status == 2
    assert caught.exception.stderr


@test()
def delegated_safe_exit_is_captured() -> None:
    """Capture state follows delegated parsers rather than redirecting globals."""

    class Child(BaseArgParser, cli_name="child", version="2"):
        pass

    class Root(BaseArgParser, cli_name="root"):
        command: Cmd[Delegated[Child]]

    with assert_raises(ParserExit) as caught:
        Root.parse_safe(["child", "--version"])

    assert caught.exception.stdout == "child 2\n"


@test()
def validation_issues_retain_pydantic_locations() -> None:
    """Structured errors expose stable codes without parsing rendered text."""

    class Args(BaseArgParser, cli_name="args"):
        port: Opt[int] = Field(gt=0)

    with assert_raises(ArgumentValidationError) as caught:
        Args.parse_safe(["--port=0"])

    issue = caught.exception.issues[0]
    assert (issue.code, issue.location, issue.label) == (
        "greater_than",
        ("port",),
        "--port",
    )


@test()
def nested_after_validation_matches_pydantic() -> None:
    """Pydantic may rerun after validators when already-built children are nested."""

    class Child(BaseArgParser, cli_name="child"):
        visits: int = 0

        @model_validator(mode="after")
        def visit(self) -> Self:
            self.visits += 1
            return self

    class Root(BaseArgParser, cli_name="root"):
        command: Cmd[Delegated[Child]]

    direct = Root(command=Child())
    parsed = Root.parse_safe(["child"])

    assert parsed.command.visits == direct.command.visits == 2


@test()
def environment_presence_does_not_change_help() -> None:
    """The grammar shown in help is stable across deployment environments."""

    class Args(BaseArgParser, cli_name="args"):
        port: Annotated[Opt[int], CLI(env="SNEK_PORT")]

    with patch.dict("os.environ", {}, clear=True), assert_raises(ParserExit) as absent:
        Args.parse_safe(["--help"])
    with (
        patch.dict("os.environ", {"SNEK_PORT": "9000"}),
        assert_raises(ParserExit) as present,
    ):
        Args.parse_safe(["--help"])

    assert absent.exception.stdout == present.exception.stdout


@test([Param(value, value) for value in ("100%", "%(prog)s", "1.2.3")])
def version_text_is_literal(value: str) -> None:
    """Version text cannot accidentally become an argparse formatting template."""
    parser = create_model(
        "Args",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "args", "version": value},
    )

    with assert_raises(ParserExit) as caught:
        parser.parse_safe(["--version"])

    assert caught.exception.stdout == f"args {value}\n"


@test(
    [
        Param((annotation, value), name)
        for annotation, value, name in (
            (Opt[bool], "not-bool", "boolean"),
            (Opt[tuple[str, ...]], "{}", "nonarray"),
            (Opt[tuple[str, ...]], "[1]", "wrong-item-type"),
            (Opt[Literal["fast", "slow"]], "invalid", "choice"),
            (Opt[tuple[int, ...]], "[1.5]", "fractional-integer"),
        )
    ]
)
def invalid_environment_values_raise_domain_error(case: tuple[Any, str]) -> None:
    """Environment conversion rejects values the CLI grammar cannot represent."""
    annotation, text = case
    parser = create_model(
        "Args",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "args"},
        value=(
            Annotated[annotation, CLI(env="SNEK_VALUE")],
            False if annotation == Opt[bool] else ...,
        ),
    )

    with (
        patch.dict("os.environ", {"SNEK_VALUE": case[1]}),
        assert_raises(ArgumentValidationError),
    ):
        parser.parse_safe([])


@test()
def nullable_repeated_environment_accepts_json_null() -> None:
    """Only nullable repeated fields interpret JSON null as None."""

    class Args(BaseArgParser, cli_name="args"):
        tags: Annotated[Opt[tuple[str, ...] | None], CLI(env="SNEK_TAGS")] = ()

    with patch.dict("os.environ", {"SNEK_TAGS": "null"}):
        parsed = Args.parse_safe([])

    assert parsed.tags is None


@test()
def unmarked_unspecialized_alias_stays_pydantic_only() -> None:
    """Inspection must not restrict ordinary non-CLI Pydantic fields."""
    type Values[T] = list[T]

    class Args(BaseArgParser, cli_name="args"):
        values: Values = Field(default_factory=list)

    assert Args.parse_safe([]).values == []


@test()
def generic_nullable_alias_is_supported() -> None:
    """Generic substitution must preserve union members and marker metadata."""
    type Maybe[T] = Opt[T | None]

    class Args(BaseArgParser, cli_name="args"):
        value: Maybe[int] = None

    assert Args.parse_safe(["--value=2"]).value == 2
