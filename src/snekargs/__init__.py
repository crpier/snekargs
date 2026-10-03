"""Typed command-line parsing with Pydantic models and argparse grammar."""

from snekargs.errors import (
    ArgumentValidationError,
    ParserDefinitionError,
    ParserExit,
    SnekargsError,
    ValidationIssue,
)
from snekargs.markers import CLI, Arg, Cmd, Delegated, Opt
from snekargs.parameters import Parameter
from snekargs.parser import BaseArgParser, Command

__all__ = [
    "Arg",
    "ArgumentValidationError",
    "BaseArgParser",
    "CLI",
    "Cmd",
    "Command",
    "Delegated",
    "Opt",
    "Parameter",
    "ParserDefinitionError",
    "ParserExit",
    "SnekargsError",
    "ValidationIssue",
]
