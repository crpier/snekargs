"""Lazy rejection of invalid CLI schemas without changing ordinary models."""

from typing import Any, Literal

from pydantic import Field, create_model
from snektest import Param, assert_raises, test

from snekargs import (
    Arg,
    BaseArgParser,
    Cmd,
    Delegated,
    Opt,
    ParserDefinitionError,
)


class First(BaseArgParser, cli_name="first"):
    pass


class Second(BaseArgParser, cli_name="second"):
    pass


@test(
    [
        Param(None, "missing"),
        Param("", "empty"),
        Param("has space", "space"),
        Param("-starts-wrong", "leading-hyphen"),
        Param("completion", "completion"),
        Param("__complete", "hidden-completion"),
        Param("a/b", "slash"),
        Param("a\n", "newline"),
    ]
)
def invalid_names_are_lazy(name: str | None) -> None:
    class Args(BaseArgParser, cli_name=name):
        value: int = 1

    assert Args().value == 1
    with assert_raises(ParserDefinitionError):
        Args.build_parser()


@test([Param(name, name) for name in ("app", "A.b_c-1", "9")])
def valid_names(name: str) -> None:
    class Args(BaseArgParser, cli_name=name):
        pass

    assert Args.cli_name() == name


@test()
def subclass_must_declare_own_name() -> None:
    class Child(First):
        pass

    with assert_raises(ParserDefinitionError):
        Child.cli_name()


@test(
    [
        Param((Opt[bool], ...), "required-bool"),
        Param((Opt[bool], True), "true-bool"),
        Param((Opt[bool], 0), "int-bool-default"),
        Param((Opt[bool | None], None), "nullable-bool"),
        Param((Opt[tuple[bool, ...]], ()), "repeated-bool"),
        Param((Arg[bool], False), "positional-bool"),
        Param((Arg[tuple[bool, ...]], ()), "variadic-bool"),
        Param((Opt[list[str]], []), "list"),
        Param((Arg[dict[str, int]], ...), "dict"),
        Param((Opt[int | str], ...), "union"),
        Param((Opt[tuple[str, int]], ...), "heterogeneous-tuple"),
        Param((Arg[tuple[int, int]], ...), "fixed-tuple"),
        Param((Opt[tuple[int | None, ...]], ...), "nullable-element"),
        Param((Opt[Literal[1, 2]], ...), "int-literal"),
        Param((Arg[Literal["a", 1]], ...), "mixed-literal"),
        Param((Opt[Literal["a", "b"]], "c"), "invalid-literal-default"),
        Param((Opt[str], None), "nonnullable-none-default"),
        Param((Opt[tuple[str, ...]], (1,)), "invalid-repeated-default"),
        Param((Opt[First], ...), "model-option"),
        Param((Arg[First], ...), "model-positional"),
        Param((Opt[int], Field(default_factory=int)), "option-factory"),
        Param((Arg[str], Field(default_factory=str)), "positional-factory"),
        Param((Cmd[First | Second], Field(default_factory=First)), "command-factory"),
        Param((Cmd[First], ...), "single-command"),
        Param((Cmd[First | None], ...), "nullable-command"),
        Param((Cmd[First | Second], None), "defaulted-command"),
        Param((Cmd[First | str], ...), "nonparser-command"),
        Param((Delegated[First], ...), "delegated-outside-command"),
        Param((Cmd[Delegated[First | Second]], ...), "delegated-union"),
        Param((Opt[Delegated[First]], ...), "delegated-option"),
        Param((Cmd[First | Delegated[First]], ...), "duplicate-name"),
        Param((Arg[Opt[str]], ...), "nested-markers"),
    ]
)
def invalid_field_shapes(case: tuple[Any, Any]) -> None:
    annotation, default = case
    parser = create_model(
        "Invalid",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "invalid"},
        value=(annotation, default),
    )

    with assert_raises(ParserDefinitionError):
        parser.build_parser()


@test()
def multiple_command_fields() -> None:
    class Invalid(BaseArgParser, cli_name="invalid"):
        first: Cmd[First | Second]
        second: Cmd[First | Second]

    with assert_raises(ParserDefinitionError):
        Invalid.build_parser()


@test()
def command_mixed_with_positional() -> None:
    class Invalid(BaseArgParser, cli_name="invalid"):
        value: Arg[str]
        command: Cmd[First | Second]

    with assert_raises(ParserDefinitionError):
        Invalid.build_parser()


@test([Param(False, "defaulted"), Param(True, "variadic")])
def positional_after_terminal(variadic: bool) -> None:
    parser = create_model(
        "Invalid",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "invalid"},
        first=(Arg[tuple[str, ...]], ...) if variadic else (Arg[str], "default"),
        second=(Arg[str], ...),
    )

    with assert_raises(ParserDefinitionError):
        parser.build_parser()


@test()
def reserved_help_option() -> None:
    class Invalid(BaseArgParser, cli_name="invalid"):
        help: Opt[bool] = False

    with assert_raises(ParserDefinitionError):
        Invalid.build_parser()


@test()
def recursive_schema_fails_cleanly() -> None:
    class Recursive(BaseArgParser, cli_name="recursive"):
        command: "Cmd[Recursive | First]"  # noqa: UP037 - Python 3.14 forward union

    with assert_raises(ParserDefinitionError):
        Recursive.build_parser()


@test()
def unresolved_forward_ref_fails_cleanly() -> None:
    class Invalid(BaseArgParser, cli_name="invalid"):
        # Deliberately unresolved to verify the lazy exception boundary.
        value: Opt[DoesNotExist]  # noqa: F821  # ty: ignore[unresolved-reference]

    with assert_raises(ParserDefinitionError):
        Invalid.build_parser()


@test()
def invalid_argv_is_domain_error() -> None:
    with assert_raises(ParserDefinitionError):
        First.parse_args("not a sequence of tokens")
