"""Public parsing behavior and Pydantic validation boundaries."""

import sys
from argparse import ArgumentParser
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from unittest.mock import patch

from pydantic import Field, create_model, field_validator, model_validator
from snektest import Param, assert_raises, test

from snekargs import (
    Arg,
    ArgumentValidationError,
    BaseArgParser,
    Cmd,
    Delegated,
    Opt,
)


@test(
    [
        Param((str, "hello", "hello"), "str"),
        Param((int, "-7", -7), "int"),
        Param((float, "2.5", 2.5), "float"),
        Param((Path, "a/b", Path("a/b")), "path"),
        Param((Literal["one", "two"], "two", "two"), "literal"),
        Param((int | None, "5", 5), "nullable"),
    ]
)
def scalar_option(case: tuple[Any, str, Any]) -> None:
    annotation, token, expected = case
    parser = create_model(
        "Scalar",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "scalar"},
        value=(Opt[annotation], ...),
    )

    parsed = parser.parse_args(["--value", token])

    assert parsed.model_dump()["value"] == expected


@test(
    [
        Param((str, "hello", "hello"), "str"),
        Param((int, "-7", -7), "int"),
        Param((float, "2.5", 2.5), "float"),
        Param((Path, "a/b", Path("a/b")), "path"),
        Param((Literal["one", "two"], "two", "two"), "literal"),
        Param((int | None, "5", 5), "nullable"),
    ]
)
def scalar_positional(case: tuple[Any, str, Any]) -> None:
    annotation, token, expected = case
    parser = create_model(
        "Scalar",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "scalar"},
        value=(Arg[annotation], ...),
    )

    parsed = parser.parse_args([token])

    assert parsed.model_dump()["value"] == expected


@test(
    [
        Param((str, ["a,b", "c"], ("a,b", "c")), "str"),
        Param((int, ["1", "2"], (1, 2)), "int"),
        Param((float, ["1.5", "2.5"], (1.5, 2.5)), "float"),
        Param((Path, ["a", "b"], (Path("a"), Path("b"))), "path"),
        Param((Literal["a", "b"], ["a", "b"], ("a", "b")), "literal"),
    ]
)
def repeated_option(case: tuple[Any, list[str], tuple[Any, ...]]) -> None:
    annotation, tokens, expected = case
    parser = create_model(
        "Repeated",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "repeat"},
        values=(Opt[tuple[annotation, ...]], ...),
    )

    parsed = parser.parse_args([f"--values={token}" for token in tokens])

    assert parsed.model_dump()["values"] == expected


@test()
def variadic_positional() -> None:
    class Args(BaseArgParser, cli_name="args"):
        values: Arg[tuple[int, ...]]

    assert Args.parse_args(["1", "2"]).values == (1, 2)


@test(
    [
        Param((Opt[str | None], None), "nullable-option"),
        Param((Opt[tuple[str, ...] | None], None), "nullable-repeated"),
        Param((Opt[tuple[str, ...]], ("default",)), "repeated"),
        Param((Arg[int], 12), "int-positional"),
        Param((Arg[Literal["a", "b"]], "a"), "literal-positional"),
        Param((Arg[tuple[int, ...]], (4,)), "variadic-positional"),
        Param((Arg[tuple[int, ...] | None], None), "nullable-variadic"),
        Param((Arg[str | None], None), "nullable-positional"),
        Param((Opt[bool], False), "boolean"),
    ]
)
def omitted_defaults(case: tuple[Any, Any]) -> None:
    annotation, default = case
    parser = create_model(
        "Defaulted",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "defaulted"},
        value=(annotation, default),
    )

    assert parser.parse_args([]).model_dump()["value"] == default


@test()
def supplied_repeated_replaces_default() -> None:
    class Args(BaseArgParser, cli_name="args"):
        tags: Opt[tuple[str, ...]] = ("default",)

    assert Args.parse_args(["--tags", "supplied"]).tags == ("supplied",)


@test()
def boolean_presence() -> None:
    class Args(BaseArgParser, cli_name="args"):
        verbose: Opt[bool] = False

    assert Args.parse_args(["--verbose"]).verbose is True


@test()
def attached_values() -> None:
    class Args(BaseArgParser, cli_name="args"):
        user_name: Opt[str]

    assert Args.parse_args(["--user-name=a=b"]).user_name == "a=b"


@test()
def alias_does_not_change_cli() -> None:
    class Args(BaseArgParser, cli_name="args"):
        user_name: Opt[str] = Field(alias="external", validation_alias="input")

    assert Args.parse_args(["--user-name", "alice"]).user_name == "alice"


@test()
def unmarked_factory_runs_per_parse() -> None:
    class Args(BaseArgParser, cli_name="args"):
        state: list[int] = Field(default_factory=list)

    first = Args.parse_args([])
    first.state.append(1)

    assert Args.parse_args([]).state == []


@test()
def required_unmarked_field_fails_validation() -> None:
    class Args(BaseArgParser, cli_name="args"):
        secret: str

    with assert_raises(ArgumentValidationError) as caught:
        Args.parse_args([])

    assert caught.exception.errors == ["secret: Field required"]


@test()
def option_validator_labels() -> None:
    class Args(BaseArgParser, cli_name="args"):
        user_name: Opt[str] = Field(alias="external")

        @field_validator("user_name")
        @classmethod
        def forbid_bad(cls, value: str) -> str:
            if value == "bad":
                raise ValueError("must not be bad")
            return value

    with assert_raises(ArgumentValidationError) as caught:
        Args.parse_args(["--user-name=bad"])

    assert str(caught.exception) == (
        "Invalid argument values:\n  --user-name: Value error, must not be bad"
    )


@test()
def indexed_validation_label() -> None:
    class Args(BaseArgParser, cli_name="args"):
        values: Opt[tuple[Annotated[int, Field(gt=0)], ...]]

    with assert_raises(ArgumentValidationError) as caught:
        Args.parse_args(["--values=1", "--values=-2"])

    assert caught.exception.errors == ["--values[1]: Input should be greater than 0"]


@test()
def model_validator_label() -> None:
    class Args(BaseArgParser, cli_name="args"):
        @model_validator(mode="after")
        def fail(self) -> Self:
            raise ValueError("model failure")

    with assert_raises(ArgumentValidationError) as caught:
        Args.parse_args([])

    assert caught.exception.errors == ["args (model): Value error, model failure"]


@test()
def validator_type_error_is_wrapped() -> None:
    class Args(BaseArgParser, cli_name="args"):
        value: Opt[int]

        @field_validator("value")
        @classmethod
        def fail(cls, value: int) -> int:
            raise TypeError("validator broke")

    with assert_raises(ArgumentValidationError):
        Args.parse_args(["--value=1"])


@test()
def empty_tokens_do_not_use_sys_argv() -> None:
    class Args(BaseArgParser, cli_name="args"):
        count: Opt[int] = 1

    with patch.object(sys, "argv", ["args", "--count=9"]):
        parsed = Args.parse_args([])

    assert parsed.count == 1


@test()
def omitted_tokens_use_sys_argv() -> None:
    class Args(BaseArgParser, cli_name="args"):
        count: Opt[int] = 1

    with patch.object(sys, "argv", ["args", "--count=9"]):
        parsed = Args.parse_args()

    assert parsed.count == 9


@test(
    [
        Param(["--unknown"], "unknown"),
        Param(["--cou", "1"], "abbreviation"),
        Param(["--count", "bad"], "conversion"),
        Param(["--count"], "arity"),
        Param(["--verbose=false"], "boolean-value"),
        Param(["--no-verbose"], "boolean-negation"),
        Param(["-v"], "short-option"),
        Param(["--mode=other"], "literal"),
        Param(["--tags=a", "b"], "repeat-arity"),
        Param(["--internal=1"], "unmarked"),
    ]
)
def grammar_errors_exit(tokens: list[str]) -> None:
    class Args(BaseArgParser, cli_name="args"):
        count: Opt[int] = 1
        verbose: Opt[bool] = False
        mode: Opt[Literal["fast", "slow"]] = "fast"
        tags: Opt[tuple[str, ...]] = ()
        internal: int = 1

    with redirect_stderr(StringIO()), assert_raises(SystemExit) as caught:
        Args.parse_args(tokens)

    assert caught.exception.code == 2


@test(
    [
        Param(Opt[str], "option"),
        Param(Opt[str | None], "nullable-option"),
        Param(Opt[tuple[str, ...]], "repeated-option"),
        Param(Arg[str], "positional"),
        Param(Arg[str | None], "nullable-positional"),
        Param(Arg[tuple[str, ...]], "variadic"),
    ]
)
def missing_required_is_grammar_error(annotation: Any) -> None:
    parser = create_model(
        "Required",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "required"},
        value=(annotation, ...),
    )

    with redirect_stderr(StringIO()), assert_raises(SystemExit) as caught:
        parser.parse_args([])

    assert caught.exception.code == 2


class Build(BaseArgParser, cli_name="build"):
    """Build the application."""

    verbose: Opt[bool] = False
    count: Opt[int] = 2


class Run(BaseArgParser, cli_name="run"):
    """Run the application."""

    count: Opt[int] = 3


class Root(BaseArgParser, cli_name="root"):
    verbose: Opt[bool] = False
    count: Opt[int] = 1
    command: Cmd[Build | Run]


@test()
def subcommand_scope_isolation() -> None:
    parsed = Root.parse_args(["--count=10", "build", "--count=20"])

    assert parsed.model_dump() == {
        "verbose": False,
        "count": 10,
        "command": {"verbose": False, "count": 20},
    }


@test()
def child_defaults_do_not_overwrite_parent() -> None:
    parsed = Root.parse_args(["--verbose", "build"])

    assert parsed.verbose is True


@test()
def parent_options_after_selection_are_rejected() -> None:
    with redirect_stderr(StringIO()), assert_raises(SystemExit) as caught:
        Root.parse_args(["run", "--verbose"])

    assert caught.exception.code == 2


@test()
def missing_subcommand_exits() -> None:
    with redirect_stderr(StringIO()), assert_raises(SystemExit) as caught:
        Root.parse_args([])

    assert caught.exception.code == 2


@test()
def nested_subcommands() -> None:
    class Outer(BaseArgParser, cli_name="outer"):
        command: Cmd[Root | Run]

    parsed = Outer.parse_args(["root", "build", "--count=6"])

    assert isinstance(parsed.command, Root)
    assert isinstance(parsed.command.command, Build)
    assert parsed.command.command.count == 6


@test()
def nested_missing_subcommand_exits() -> None:
    class Outer(BaseArgParser, cli_name="outer"):
        command: Cmd[Root | Run]

    with redirect_stderr(StringIO()), assert_raises(SystemExit) as caught:
        Outer.parse_args(["root"])

    assert caught.exception.code == 2


@test()
def chained_delegation() -> None:
    class Middle(BaseArgParser, cli_name="middle"):
        command: Cmd[Delegated[Build]]

    class Outer(BaseArgParser, cli_name="outer"):
        command: Cmd[Delegated[Middle]]

    parsed = Outer.parse_args(["middle", "build", "--count=7"])

    assert parsed.command.command.count == 7


@test()
def delegated_suffix_preserves_end_of_options() -> None:
    class Child(BaseArgParser, cli_name="child"):
        values: Arg[tuple[str, ...]]

    class Parent(BaseArgParser, cli_name="parent"):
        command: Cmd[Delegated[Child]]

    assert Parent.parse_args(["child", "--", "--literal"]).command.values == (
        "--literal",
    )


@test()
def nested_validation_labels_child() -> None:
    class Child(BaseArgParser, cli_name="child"):
        value: Opt[int] = Field(gt=0)

    class Parent(BaseArgParser, cli_name="parent"):
        command: Cmd[Delegated[Child]]

    with assert_raises(ArgumentValidationError) as caught:
        Parent.parse_args(["child", "--value=-1"])

    assert caught.exception.errors == ["--value: Input should be greater than 0"]


@test()
def populate_external_parser() -> None:
    parser = ArgumentParser(prog="external")
    Build.populate_parser(parser)

    assert vars(parser.parse_args(["--count=12"])) == {"count": 12}


@test()
def build_parser_does_not_inject_completion_by_default() -> None:
    assert "completion" not in Build.build_parser().format_help()


@test()
def user_help_injects_visible_completion() -> None:
    output = StringIO()
    with redirect_stdout(output), assert_raises(SystemExit) as caught:
        Root.parse_args(["--help"])

    assert caught.exception.code == 0
    assert "completion" in output.getvalue()
    assert "__complete" not in output.getvalue()


@test()
def delegated_help_uses_child_prog() -> None:
    class Parent(BaseArgParser, cli_name="parent"):
        command: Cmd[Delegated[Build]]

    output = StringIO()
    with redirect_stdout(output), assert_raises(SystemExit):
        Parent.parse_args(["build", "--help"])

    assert output.getvalue().startswith("usage: build ")


@test()
def ordinary_child_help_uses_full_prog() -> None:
    output = StringIO()
    with redirect_stdout(output), assert_raises(SystemExit):
        Root.parse_argv(["build", "--help"], prog="custom")

    assert output.getvalue().startswith("usage: custom build ")


@test()
def help_uses_attribute_description_first() -> None:
    class Args(BaseArgParser, cli_name="args"):
        verbose: Opt[bool] = Field(False, description="Fallback.")
        """Enable   verbose\n        logging."""

    field = next(Args.iter_cli_fields())

    assert field.description == "Enable verbose logging."


@test()
def dynamic_field_description() -> None:
    parser = create_model(
        "Dynamic",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "dynamic"},
        verbose=(Opt[bool], Field(False, description="Enable   verbose\n logging.")),
    )

    assert next(parser.iter_cli_fields()).description == "Enable verbose logging."


@test()
def inherited_class_docstring_is_not_used() -> None:
    class Child(Build, cli_name="child"):
        pass

    assert "Build the application." not in Child.build_parser().format_help()


@test()
def cli_field_declaration_order() -> None:
    class Args(BaseArgParser, cli_name="args"):
        zed: Opt[int] = 0
        hidden: str = "hidden"
        alpha: Arg[str]

    assert [field.name for field in Args.iter_cli_fields()] == ["zed", "alpha"]


@test()
def colored_help_is_explicit() -> None:
    assert "\033[" in Build.build_parser(color=True).format_help()


@test()
def plain_help_is_deterministic() -> None:
    with patch.dict("os.environ", {"COLUMNS": "20", "FORCE_COLOR": "1"}):
        narrow = Build.build_parser().format_help()
    with patch.dict("os.environ", {"COLUMNS": "200", "NO_COLOR": "1"}):
        wide = Build.build_parser().format_help()

    assert narrow == wide
    assert "\033[" not in wide


@test()
def schema_build_does_not_run_default_validators() -> None:
    from pydantic import AfterValidator

    calls: list[str] = []

    def record(value: str) -> str:
        calls.append(value)
        return value

    class Args(BaseArgParser, cli_name="args"):
        tags: Opt[tuple[Annotated[str, AfterValidator(record)], ...]] = ("default",)

    Args.build_parser()
    Args.parse_args([])

    assert calls == []


@test()
def validate_default_remains_pydantic_behavior() -> None:
    class Args(BaseArgParser, cli_name="args"):
        value: Opt[int] = Field(0, gt=0, validate_default=True)

    with assert_raises(ArgumentValidationError) as caught:
        Args.parse_args([])

    assert caught.exception.errors == ["--value: Input should be greater than 0"]


@test()
def delegated_unknown_option_uses_child_diagnostic() -> None:
    class Parent(BaseArgParser, cli_name="parent"):
        command: Cmd[Delegated[Build]]

    errors = StringIO()
    with redirect_stderr(errors), assert_raises(SystemExit):
        Parent.parse_args(["build", "--unknown"])

    assert errors.getvalue().startswith("usage: build ")


@test()
def nested_revalidation_preserves_child_error_label() -> None:
    class Child(BaseArgParser, cli_name="child"):
        model_config = {"revalidate_instances": "always"}
        size: Opt[int] = Field(gt=0)

        @model_validator(mode="after")
        def invalidate(self) -> Self:
            self.size = 0
            return self

    class Parent(BaseArgParser, cli_name="parent"):
        command: Cmd[Delegated[Child]]

    with assert_raises(ArgumentValidationError) as caught:
        Parent.parse_args(["child", "--size=1"])

    assert caught.exception.errors == ["--size: Input should be greater than 0"]


@test()
def external_parser_color_is_explicit() -> None:
    parser = ArgumentParser(prog="external")
    Build.populate_parser(parser, color=True)

    assert "\033[" in parser.format_help()


@test()
def nullable_repeated_supplied_values() -> None:
    class Args(BaseArgParser, cli_name="args"):
        tags: Opt[tuple[str, ...] | None] = None

    assert Args.parse_args(["--tags=alpha", "--tags=beta"]).tags == ("alpha", "beta")


@test()
def repeated_parsing_does_not_accumulate_values() -> None:
    class Args(BaseArgParser, cli_name="args"):
        tags: Opt[tuple[str, ...]] = ()

    Args.parse_args(["--tags=alpha"])

    assert Args.parse_args(["--tags=beta"]).tags == ("beta",)


@test()
def options_after_terminal_positional_declaration() -> None:
    class Args(BaseArgParser, cli_name="args"):
        files: Arg[tuple[str, ...]]
        verbose: Opt[bool] = False

    assert Args.parse_args(["a", "b", "--verbose"]).verbose is True


@test()
def ordinary_pydantic_construction_keeps_alias_behavior() -> None:
    class Args(BaseArgParser, cli_name="args"):
        name: Opt[str] = Field(alias="external")

    assert Args.model_validate({"external": "alice"}).name == "alice"
