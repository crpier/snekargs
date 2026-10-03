"""Regressions for token preservation and public input contracts."""

from argparse import SUPPRESS
from typing import Any, Literal

from pydantic import create_model, field_validator
from snektest import Param, assert_raises, test

from snekargs import Arg, BaseArgParser, Opt, ParserDefinitionError


@test(
    [
        Param((Opt[str], ["--value", SUPPRESS], SUPPRESS), "option"),
        Param((Arg[str], [SUPPRESS], SUPPRESS), "positional"),
        Param(
            (Opt[Literal["==SUPPRESS=="]], ["--value", SUPPRESS], SUPPRESS),
            "literal-option",
        ),
        Param(
            (Arg[Literal["==SUPPRESS=="]], [SUPPRESS], SUPPRESS),
            "literal-positional",
        ),
        Param(
            (Opt[tuple[str, ...]], ["--value", SUPPRESS], (SUPPRESS,)),
            "repeated-option",
        ),
        Param((Arg[tuple[str, ...]], [SUPPRESS], (SUPPRESS,)), "variadic"),
    ]
)
def argparse_sentinel_is_user_data(case: tuple[Any, list[str], Any]) -> None:
    """User strings must not be mistaken for argparse's shared omission marker."""
    annotation, tokens, expected = case
    parser = create_model(
        "Sentinel",
        __base__=BaseArgParser,
        __cls_kwargs__={"cli_name": "sentinel"},
        value=(annotation, ...),
    )

    parsed = parser.parse_args(tokens)

    assert parsed.model_dump()["value"] == expected


@test()
def supplied_strings_have_builtin_type() -> None:
    """Internal token transport must not change the validated model's str type."""

    class Args(BaseArgParser, cli_name="args"):
        value: Opt[str]

    parsed = Args.parse_args(["--value", "hello"])

    assert type(parsed.value) is str


@test([Param(False, "scalar"), Param(True, "repeated")])
def before_validators_receive_builtin_strings(repeated: bool) -> None:
    """Transport wrappers cannot leak into user validation callbacks."""
    received: list[object] = []

    class Args(BaseArgParser, cli_name="args"):
        value: Opt[str]

        @field_validator("value", mode="before")
        @classmethod
        def inspect_input(cls, value: Any) -> Any:
            received.extend(value if repeated else (value,))
            return value

    parser = (
        create_model(
            "Repeated",
            __base__=Args,
            __cls_kwargs__={"cli_name": "repeated"},
            value=(Opt[tuple[str, ...]], ...),
        )
        if repeated
        else Args
    )

    parser.parse_args(["--value", SUPPRESS])

    assert len(received) == 1
    assert type(received[0]) is str


@test(
    [
        Param(iter(["--value", "1"]), "iterator"),
        Param({"--value": "1"}, "mapping"),
        Param(42, "integer"),
        Param(["--value", 1], "nonstring-token"),
    ]
)
def nonsequence_argv_is_rejected(argv: Any) -> None:
    """Reject invalid public input instead of consuming an iterator twice."""

    class Args(BaseArgParser, cli_name="args"):
        value: Opt[int] = 0

    with assert_raises(ParserDefinitionError):
        Args.parse_argv(argv)
