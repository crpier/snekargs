"""Domain exceptions and structured diagnostics, without raw user input."""

from dataclasses import dataclass


class SnekargsError(Exception):
    """Base exception for library failures, excluding CLI `SystemExit`."""


class ParserDefinitionError(SnekargsError):
    """A parser declaration cannot be represented as a CLI grammar."""


@dataclass(frozen=True)
class ValidationIssue:
    """A stable machine-readable diagnostic; `.location` is a Pydantic path.

    `code` follows Pydantic error codes, or `environment_value`/`validator_error`.
    Input values and Pydantic contexts are intentionally omitted.
    """

    code: str
    label: str
    location: tuple[str | int, ...]
    message: str


class ArgumentValidationError(SnekargsError):
    """Model validation failed; `.errors` retains lines and `.issues` adds structure."""

    def __init__(
        self, errors: list[str], *, issues: tuple[ValidationIssue, ...] = ()
    ) -> None:
        self.errors: list[str] = list(errors)
        self.issues: tuple[ValidationIssue, ...] = issues
        self.message: str = "Invalid argument values:\n" + "\n".join(
            f"  {error}" for error in self.errors
        )
        super().__init__(self.message)


class ParserExit(SnekargsError):
    """A non-exiting parse stopped for help, version, completion, or grammar errors.

    `status` matches the CLI exit code. `stdout` and `stderr` hold output that
    would otherwise have been printed. `parse()` never redirects globals.
    """

    def __init__(self, status: int, stdout: str = "", stderr: str = "") -> None:
        self.status: int = status
        self.stdout: str = stdout
        self.stderr: str = stderr
        super().__init__(stderr or stdout or f"Parser exited with status {status}")
