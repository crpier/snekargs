"""Argparse grammar construction and Pydantic model reconstruction."""

import os
import sys
from argparse import (
    SUPPRESS,
    Action,
    ArgumentParser,
    BooleanOptionalAction,
    HelpFormatter,
    Namespace,
)
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import (
    Any,
    ClassVar,
    NoReturn,
    Protocol,
    Self,
    cast,
    overload,
)

from pydantic import BaseModel, ValidationError

from snekargs.environment import environment_value
from snekargs.errors import (
    ArgumentValidationError,
    ParserDefinitionError,
    ParserExit,
    SnekargsError,
    ValidationIssue,
)
from snekargs.schema import CLIField, Schema, compile_schema


class _Writer(Protocol):
    def write(self, text: str, /) -> object: ...


class _StringValue(str):
    """Keep supplied text distinct from argparse's shared SUPPRESS string.

    Argparse tests that sentinel by identity after scalar conversion. A str
    subclass preserves string comparisons for choices while preventing real
    input from being dropped. Reconstruction restores builtin strings before
    invoking Pydantic, including user-defined before validators.
    """


class _Formatter(HelpFormatter):
    def __init__(self, prog: str) -> None:
        super().__init__(prog, width=80)


class _VersionAction(Action):
    def __call__(
        self,
        parser: ArgumentParser,
        namespace: Namespace,
        values: Any,
        option_string: str | None = None,
    ) -> None:
        parser._print_message(f"{self.const}\n", sys.stdout)
        parser.exit(0)


@dataclass
class _Output:
    stderr: list[str] = dataclass_field(default_factory=list)
    stdout: list[str] = dataclass_field(default_factory=list)


class _Parser(ArgumentParser):
    def __init__(
        self,
        *args: Any,
        schema: Schema | None = None,
        inject_completion: bool = False,
        delegated: bool = False,
        styled: bool = False,
        captured: _Output | None = None,
        **kwargs: Any,
    ) -> None:
        kwargs.update(allow_abbrev=False, color=False, formatter_class=_Formatter)
        super().__init__(*args, **kwargs)
        self.schema: Schema | None = schema
        self.inject_completion: bool = inject_completion
        self.delegated: bool = delegated
        self.styled: bool = styled
        self.captured: _Output | None = captured
        if inject_completion:
            self.epilog = (
                "Built-in commands:\n"
                "  completion [shell]  Print a static shell completion script."
            )

    @overload
    def parse_known_args(
        self, args: Iterable[str] | None = None, namespace: None = None
    ) -> tuple[Namespace, list[str]]: ...

    @overload
    def parse_known_args[N](
        self, args: Iterable[str] | None, namespace: N
    ) -> tuple[N, list[str]]: ...

    @overload
    def parse_known_args[N](self, *, namespace: N) -> tuple[N, list[str]]: ...

    def parse_known_args(
        self, args: Iterable[str] | None = None, namespace: Any = None
    ) -> tuple[Any, list[str]]:
        tokens = list(sys.argv[1:] if args is None else args)
        if self.inject_completion and self.schema is not None:
            from snekargs.completion import intercept_completion

            intercept_completion(self.schema, tokens, self)
        parsed, remaining = super().parse_known_args(tokens, namespace)
        if self.delegated and remaining:
            self.error(f"unrecognized arguments: {' '.join(remaining)}")
        return parsed, remaining

    def _print_message(self, message: str, file: _Writer | None = None) -> None:
        if self.captured is None:
            super()._print_message(message, file)
        elif message:
            stream = (
                self.captured.stdout if file is sys.stdout else self.captured.stderr
            )
            stream.append(message)

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        if self.captured is None:
            super().exit(status, message)
        if message:
            self.captured.stderr.append(message)
        raise ParserExit(
            status, "".join(self.captured.stdout), "".join(self.captured.stderr)
        )

    def error(self, message: str) -> NoReturn:
        if self.captured is None:
            super().error(message)
        self.captured.stderr.append(self.format_usage())
        self.exit(2, f"{self.prog}: error: {message}\n")

    def format_help(self) -> str:
        # Environment presence changes requiredness at parse time, never help.
        required = [(action, action.required) for action in self._actions]
        try:
            if self.schema is not None:
                for action in self._actions:
                    field = next(
                        (
                            field
                            for field in self.schema.fields
                            if field.kind == "option"
                            and field.flag in action.option_strings
                        ),
                        None,
                    )
                    if field is not None:
                        action.required = field.required
            text = super().format_help()
        finally:
            for action, original in required:
                action.required = original
        return f"\033[1m{text}\033[0m" if self.styled else text

    def format_usage(self) -> str:
        text = super().format_usage()
        return f"\033[1m{text}\033[0m" if self.styled else text


def _populate(
    parser: ArgumentParser,
    schema: Schema,
    scope: str,
    color: bool,
    inject_completion: bool,
    environment: Mapping[str, str] | None = None,
    captured: _Output | None = None,
) -> None:
    parser.allow_abbrev = False
    parser.description = schema.description or None
    parser.formatter_class = _Formatter
    if schema.version is not None:
        parser.add_argument(
            "--version",
            action=_VersionAction,
            nargs=0,
            const=f"{schema.name} {schema.version}",
            help="Show version and exit.",
        )
    for field in schema.fields:
        destination = scope + field.name
        if field.kind == "command":
            commands = parser.add_subparsers(
                dest=destination, required=True, metavar="COMMAND", parser_class=_Parser
            )
            for branch in field.branches:
                child = commands.add_parser(
                    branch.schema.name,
                    prog=(
                        branch.schema.name
                        if branch.delegated
                        else f"{parser.prog} {branch.schema.name}"
                    ),
                    help=branch.description.replace("%", "%%"),
                    schema=branch.schema,
                    inject_completion=inject_completion,
                    delegated=branch.delegated,
                    styled=color,
                    captured=captured,
                )
                _populate(
                    child,
                    branch.schema,
                    destination + ".",
                    color,
                    inject_completion,
                    environment,
                    captured,
                )
            continue
        description = field.description
        if not field.required:
            # Argparse defaults stay suppressed so Pydantic owns omitted values.
            # Render the declaration only, never an environment override.
            default = schema.model.model_fields[field.name].default
            description = f"{description} (default: {default!r})".strip()
        kwargs: dict[str, Any] = {
            "default": SUPPRESS,
            "help": description.replace("%", "%%"),
        }
        if field.scalar is bool:
            kwargs["action"] = (
                BooleanOptionalAction if field.negatable else "store_true"
            )
        else:
            kwargs["type"] = _StringValue if field.scalar is str else field.scalar
            if field.choices:
                kwargs["choices"] = field.choices
            if field.kind == "option":
                kwargs["metavar"] = field.name.upper()
                if field.repeated:
                    kwargs["action"] = "append"
            else:
                kwargs["metavar"] = (
                    "{" + ",".join(field.choices) + "}" if field.choices else field.name
                )
                if field.repeated:
                    kwargs["nargs"] = "+" if field.required else "*"
                elif not field.required:
                    kwargs["nargs"] = "?"
        if field.kind == "option":
            parser.add_argument(
                field.flag,
                *field.aliases,
                dest=destination,
                required=field.required
                and not (environment is not None and field.env in environment),
                **kwargs,
            )
        else:
            parser.add_argument(destination, **kwargs)


def _validation_issues(
    error: ValidationError, schema: Schema, supplied: dict[str, Any]
) -> list[ValidationIssue]:
    """Translate Pydantic locations to declared CLI names, including union paths."""
    issues: list[ValidationIssue] = []
    for detail in error.errors(include_url=False):
        active = schema
        inputs = supplied
        label = f"{schema.name} (model)"
        for segment in detail["loc"]:
            if isinstance(segment, int):
                label += f"[{segment}]"
                continue
            field = next((item for item in active.fields if item.name == segment), None)
            if field is not None and field.kind == "command":
                child = inputs.get(field.name)
                branch = next(
                    (
                        item
                        for item in field.branches
                        if isinstance(child, item.schema.model)
                    ),
                    None,
                )
                if branch is not None:
                    active = branch.schema
                    inputs = child.__dict__
                    label = f"{active.name} (model)"
                continue
            if segment in (active.model.__name__, active.model.__qualname__):
                continue
            if field is not None:
                label = field.flag if field.kind == "option" else field.name
            elif segment in active.model.model_fields:
                label = segment
            else:
                label += f".{segment}"
        issues.append(
            ValidationIssue(detail["type"], label, tuple(detail["loc"]), detail["msg"])
        )
    return issues


def _reconstruct(
    schema: Schema,
    namespace: dict[str, Any],
    scope: str,
    environment: Mapping[str, str],
) -> BaseModel:
    supplied: dict[str, Any] = {}
    for field in schema.fields:
        destination = scope + field.name
        if destination not in namespace:
            if field.env is not None and field.env in environment:
                supplied[field.name] = environment_value(field, environment[field.env])
            continue
        parsed = namespace[destination]
        if field.kind == "command":
            branch = next(item for item in field.branches if item.schema.name == parsed)
            supplied[field.name] = _reconstruct(
                branch.schema, namespace, destination + ".", environment
            )
        elif field.repeated:
            supplied[field.name] = tuple(
                str(item) if isinstance(item, _StringValue) else item for item in parsed
            )
        else:
            supplied[field.name] = (
                str(parsed) if isinstance(parsed, _StringValue) else parsed
            )
    try:
        return schema.model.model_validate(supplied, by_alias=False, by_name=True)
    except ValidationError as e:
        issues = tuple(_validation_issues(e, schema, supplied))
        raise ArgumentValidationError(
            [f"{issue.label}: {issue.message}" for issue in issues], issues=issues
        ) from e
    except Exception as e:
        issue = ValidationIssue("validator_error", f"{schema.name} (model)", (), str(e))
        raise ArgumentValidationError(
            [f"{issue.label}: {issue.message}"], issues=(issue,)
        ) from e


class Command(BaseModel):
    """Declare CLI fields on a Pydantic model, then parse tokens into an instance.

    ```python
    from snekargs import Command, Opt

    class Server(Command, cli_name="serve"):
        port: Opt[int] = 8000

    server = Server.parse(["--port", "9000"])
    ```
    """

    model_config = {"use_attribute_docstrings": True}
    _cli_name: ClassVar[str | None] = None
    _cli_version: ClassVar[str | None] = None

    def __init_subclass__(
        cls, *, cli_name: str | None = None, version: str | None = None, **kwargs: Any
    ) -> None:
        super().__init_subclass__(**kwargs)
        cls._cli_name = cli_name
        cls._cli_version = version

    @classmethod
    def parse(
        cls,
        argv: Sequence[str],
        *,
        inject_completion: bool = True,
        prog: str | None = None,
    ) -> Self:
        """Return a validated command without printing or exiting.

        Help, version, completion, and grammar errors raise `ParserExit` with
        captured output. Value errors raise `ArgumentValidationError`;
        declaration errors raise `ParserDefinitionError`. User validators
        remain ordinary application code and can have their own side effects.
        """
        return cls._parse(argv, inject_completion, prog, _Output())

    @classmethod
    def parse_cli(
        cls,
        argv: Sequence[str] | None = None,
        *,
        inject_completion: bool = True,
        prog: str | None = None,
    ) -> Self:
        """Parse process arguments, printing diagnostics and exiting on CLI stops.

        Pass tokens explicitly for tests, or omit them to read `sys.argv[1:]`.
        Help, version, and completion exit with status 0; grammar and value
        errors exit with status 2. Invalid declarations still raise exceptions.
        """
        try:
            return cls.parse(
                sys.argv[1:] if argv is None else argv,
                inject_completion=inject_completion,
                prog=prog,
            )
        except ParserExit as stop:
            sys.stdout.write(stop.stdout)
            sys.stderr.write(stop.stderr)
            raise SystemExit(stop.status) from None
        except ArgumentValidationError as error:
            print(error.message, file=sys.stderr)
            raise SystemExit(2) from None

    @classmethod
    def cli_name(cls) -> str:
        """Return this parser's validated command name."""
        return compile_schema(cls, Command).name

    @classmethod
    def parse_args(cls, args: Sequence[str] | None = None) -> Self:
        """Compatibility parser: grammar exits, value failures raise exceptions."""
        return cls.parse_argv(sys.argv[1:] if args is None else args)

    @classmethod
    def parse_argv(
        cls,
        argv: Sequence[str],
        *,
        inject_completion: bool = True,
        prog: str | None = None,
    ) -> Self:
        """Parse tokens with grammar errors exiting and validation errors wrapped."""
        return cls._parse(argv, inject_completion, prog, None)

    @classmethod
    def parse_safe(
        cls,
        argv: Sequence[str],
        *,
        inject_completion: bool = True,
        prog: str | None = None,
    ) -> Self:
        """Compatibility spelling for `parse()`; raises `ParserExit` for CLI stops.

        Validators remain ordinary user code and can have their own side effects.
        Definition and validation failures retain their domain exception types.
        """
        return cls.parse(argv, inject_completion=inject_completion, prog=prog)

    @classmethod
    def _parse(
        cls,
        argv: Sequence[str],
        inject_completion: bool,
        prog: str | None,
        captured: _Output | None,
    ) -> Self:
        schema = compile_schema(cls, Command)
        try:
            if not isinstance(argv, Sequence) or isinstance(argv, (str, bytes)):
                raise ParserDefinitionError("argv must be a sequence of strings")
            tokens = list(argv)
            if any(not isinstance(token, str) for token in tokens):
                raise ParserDefinitionError("argv must be a sequence of strings")
            environment = dict(os.environ)
            parser = cls._build(
                schema, False, inject_completion, prog, environment, captured
            )
            namespace = parser.parse_args(tokens)
            instance = _reconstruct(schema, vars(namespace), "", environment)
        except SnekargsError:
            raise
        except Exception as e:
            raise ParserDefinitionError(f"{schema.name}: {e}") from e
        # The compiled schema is always for cls, including dynamically made models.
        return cast(Self, instance)

    @classmethod
    def build_parser(
        cls,
        color: bool = False,
        inject_completion: bool = False,
        prog: str | None = None,
    ) -> ArgumentParser:
        """Build an argparse grammar; completion is opt-in for this lower-level API."""
        schema = compile_schema(cls, Command)
        try:
            return cls._build(schema, color, inject_completion, prog)
        except SnekargsError:
            raise
        except Exception as e:
            raise ParserDefinitionError(f"{schema.name}: {e}") from e

    @classmethod
    def populate_parser(cls, parser: ArgumentParser, color: bool = False) -> None:
        """Add this model's CLI fields to an existing argparse parser."""
        schema = compile_schema(cls, Command)
        try:
            _populate(parser, schema, "", color, False)
            if color:
                # External parsers keep their class; style through their formatter.
                class StyledFormatter(_Formatter):
                    def format_help(self) -> str:
                        return f"\033[1m{super().format_help()}\033[0m"

                parser.formatter_class = StyledFormatter
        except Exception as e:
            raise ParserDefinitionError(f"{schema.name}: {e}") from e

    @classmethod
    def iter_cli_fields(cls) -> Iterator[CLIField]:
        """Yield immutable field descriptors in model declaration order."""
        return iter(compile_schema(cls, Command).fields)

    @classmethod
    def _build(
        cls,
        schema: Schema,
        color: bool,
        inject_completion: bool,
        prog: str | None,
        environment: Mapping[str, str] | None = None,
        captured: _Output | None = None,
    ) -> _Parser:
        parser = _Parser(
            prog=schema.name if prog is None else prog,
            schema=schema,
            inject_completion=inject_completion,
            styled=color,
            captured=captured,
        )
        _populate(parser, schema, "", color, inject_completion, environment, captured)
        return parser


# Compatibility name; Command is the declaration type for new applications.
BaseArgParser = Command
