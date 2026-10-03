"""Property checks for token preservation through scalar conversion."""

from hypothesis import strategies
from snektest import test_hypothesis

from snekargs import Arg, BaseArgParser, Opt


class Options(BaseArgParser, cli_name="options"):
    values: Opt[tuple[str, ...]] = ()


class Positionals(BaseArgParser, cli_name="positionals"):
    values: Arg[tuple[str, ...]] = ()


@test_hypothesis(strategies.lists(strategies.text(), max_size=10))
def repeated_options_preserve_tokens(tokens: list[str]) -> None:
    parsed = Options.parse_args([f"--values={token}" for token in tokens])

    assert parsed.values == tuple(tokens)


@test_hypothesis(strategies.lists(strategies.text(), max_size=10))
def escaped_positionals_preserve_tokens(tokens: list[str]) -> None:
    parsed = Positionals.parse_args(["--", *tokens])

    assert parsed.values == tuple(tokens)
