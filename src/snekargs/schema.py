"""Lazy schema compilation shared by parsing, help, and shell completion."""

from ast import AnnAssign, ClassDef, Constant, Expr, Name, parse
from copy import copy
from dataclasses import dataclass, replace
from inspect import cleandoc, getsource
from pathlib import Path
from re import fullmatch
from textwrap import dedent
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from snekargs.annotations import annotation_parts
from snekargs.errors import ParserDefinitionError
from snekargs.markers import CLI, Marker


@dataclass(frozen=True)
class Branch:
    """A command selection and its compiled child grammar."""

    delegated: bool
    schema: Schema

    @property
    def description(self) -> str:
        return (
            self.schema.description + (" (delegated)" if self.delegated else "")
        ).strip()


@dataclass(frozen=True)
class CLIField:
    """Immutable field descriptor returned by `iter_cli_fields()`.

    `kind` is `option`, `argument`, or `command`. `name` always uses the Python
    field name, never an alias. `branches` is populated only for commands.
    """

    # Grammar identity precedes value shape and command alternatives.
    name: str
    kind: str
    description: str
    required: bool
    scalar: type | None = None
    choices: tuple[str, ...] = ()
    repeated: bool = False
    nullable: bool = False
    branches: tuple[Branch, ...] = ()
    aliases: tuple[str, ...] = ()
    env: str | None = None
    negatable: bool = False

    @property
    def flag(self) -> str:
        """Return the long option spelling derived from the declared name."""
        return "--" + self.name.replace("_", "-")

    @property
    def flags(self) -> tuple[str, ...]:
        """All accepted option spellings, including explicit negative forms."""
        positive = (self.flag, *self.aliases)
        return positive + tuple(
            "--no-" + flag[2:]
            for flag in positive
            if self.negatable and flag.startswith("--")
        )


@dataclass(frozen=True)
class Schema:
    """A finite tree of validated parser declarations."""

    description: str
    fields: tuple[CLIField, ...]
    model: type[BaseModel]
    name: str
    version: str | None = None


def _unwrap(annotation: Any) -> tuple[Any, list[Marker]]:
    """Inspect nested metadata without changing Pydantic's validation schema."""
    annotation, metadata = annotation_parts(annotation)
    return annotation, [item for item in metadata if isinstance(item, Marker)]


def _shape(annotation: Any, label: str) -> tuple[type, tuple[str, ...], bool, bool]:
    annotation, markers = _unwrap(annotation)
    if markers:
        raise ParserDefinitionError(f"{label}: nested CLI markers are not supported")
    nullable = False
    if get_origin(annotation) in (Union, UnionType):
        members = get_args(annotation)
        if len(members) != 2 or type(None) not in members:
            raise ParserDefinitionError(f"{label}: unsupported union")
        nullable = True
        annotation = next(member for member in members if member is not type(None))
        annotation, markers = _unwrap(annotation)
        if markers:
            raise ParserDefinitionError(
                f"{label}: nested CLI markers are not supported"
            )
    repeated = get_origin(annotation) is tuple
    if repeated:
        members = get_args(annotation)
        if len(members) != 2 or members[1] is not Ellipsis:
            raise ParserDefinitionError(
                f"{label}: use tuple[T, ...] for repeated values"
            )
        annotation, markers = _unwrap(members[0])
        if markers:
            raise ParserDefinitionError(
                f"{label}: nested CLI markers are not supported"
            )
    choices: tuple[str, ...] = ()
    if get_origin(annotation) is Literal:
        choices = get_args(annotation)
        if not choices or any(not isinstance(choice, str) for choice in choices):
            raise ParserDefinitionError(f"{label}: Literal choices must be strings")
        annotation = str
    if annotation not in (str, int, float, Path, bool):
        raise ParserDefinitionError(f"{label}: unsupported CLI type {annotation!r}")
    return annotation, choices, repeated, nullable


def _compile_field(
    name: str,
    field: FieldInfo,
    kind: str,
    parser_base: type[BaseModel],
    ancestors: tuple[type[BaseModel], ...],
    *,
    single_delegated: bool = False,
) -> CLIField:
    label = f"{ancestors[-1].__name__}.{name}"
    if field.default_factory is not None:
        raise ParserDefinitionError(
            f"{label}: CLI fields cannot have default factories"
        )
    description = " ".join((field.description or "").split())
    if kind == "command":
        if not field.is_required():
            raise ParserDefinitionError(f"{label}: Cmd must be required")
        annotation = field.annotation
        if single_delegated and get_origin(annotation) in (Union, UnionType):
            raise ParserDefinitionError(f"{label}: Delegated must wrap one parser")
        members = (
            get_args(annotation)
            if get_origin(annotation) in (Union, UnionType)
            else (annotation,)
        )
        branches: list[Branch] = []
        for member in members:
            model, markers = _unwrap(member)
            delegated = single_delegated or markers == [Marker("delegated")]
            if markers and not delegated:
                raise ParserDefinitionError(f"{label}: invalid command branch markers")
            if not isinstance(model, type) or not issubclass(model, parser_base):
                raise ParserDefinitionError(
                    f"{label}: command branches must be parsers"
                )
            branches.append(Branch(delegated, _compile(model, parser_base, ancestors)))
        if len(branches) < 2 and not branches[0].delegated:
            raise ParserDefinitionError(
                f"{label}: a single Cmd branch must be Delegated"
            )
        names = [branch.schema.name for branch in branches]
        if len(names) != len(set(names)):
            raise ParserDefinitionError(f"{label}: duplicate sibling command names")
        return CLIField(name, kind, description, True, branches=tuple(branches))

    scalar, choices, repeated, nullable = _shape(field.annotation, label)
    settings = [item for item in field.metadata if isinstance(item, CLI)]
    if len(settings) > 1:
        raise ParserDefinitionError(f"{label}: duplicate CLI settings")
    config = settings[0] if settings else CLI()
    if kind != "option" and settings:
        raise ParserDefinitionError(f"{label}: CLI settings require Opt")
    if not isinstance(config.negatable, bool) or (
        config.negatable and scalar is not bool
    ):
        raise ParserDefinitionError(f"{label}: negatable requires a boolean option")
    if not isinstance(config.aliases, tuple) or any(
        not isinstance(alias, str)
        or not fullmatch(r"(?:-[A-Za-z]|--[A-Za-z0-9][A-Za-z0-9_-]*)", alias)
        for alias in config.aliases
    ):
        raise ParserDefinitionError(f"{label}: invalid option aliases")
    if config.env is not None and (
        not isinstance(config.env, str)
        or not fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", config.env)
    ):
        raise ParserDefinitionError(f"{label}: invalid environment variable name")
    if scalar is bool and (
        kind != "option"
        or repeated
        or nullable
        or field.is_required()
        or not isinstance(field.default, bool)
        or (field.default is not False and not config.negatable)
    ):
        raise ParserDefinitionError(f"{label}: booleans must be Opt[bool] = False")
    if not field.is_required():
        # Check the declared value shape, not Pydantic validators. User validators
        # must never run while building help or compiling completion scripts.
        default = field.default
        if default is None:
            valid_default = nullable
        else:
            defaults = (
                default if repeated and isinstance(default, tuple) else (default,)
            )
            valid_default = not repeated or isinstance(default, tuple)
            for item in defaults:
                if scalar in (int, float):
                    valid_scalar = isinstance(
                        item, (int, float) if scalar is float else int
                    )
                    valid_scalar = valid_scalar and not isinstance(item, bool)
                else:
                    valid_scalar = isinstance(item, scalar)
                valid_default = valid_default and valid_scalar
                if choices:
                    valid_default = valid_default and item in choices
        if not valid_default:
            raise ParserDefinitionError(f"{label}: invalid default {default!r}")
    return CLIField(
        name,
        kind,
        description,
        field.is_required(),
        scalar,
        choices,
        repeated,
        nullable,
        aliases=config.aliases,
        env=config.env,
        negatable=config.negatable,
    )


def _attribute_descriptions(model: type[BaseModel]) -> dict[str, str]:
    """Attribute docs override Field descriptions, including inherited fields.

    Source is optional. Runtime-created classes and unavailable source fall back
    to Pydantic descriptions. Parsing AST nodes never executes source code.
    """
    descriptions: dict[str, str] = {}
    for base in reversed(model.__mro__):
        if not issubclass(base, BaseModel) or base is BaseModel:
            continue
        for field_name in base.__dict__.get("__annotations__", {}):
            descriptions.pop(field_name, None)
        try:
            tree = parse(dedent(getsource(base)))
        except OSError, TypeError, SyntaxError, IndentationError:
            continue
        declaration = next(
            (node for node in tree.body if isinstance(node, ClassDef)), None
        )
        if declaration is None:
            continue
        for field_node, following in zip(
            declaration.body, declaration.body[1:], strict=False
        ):
            if (
                isinstance(field_node, AnnAssign)
                and isinstance(field_node.target, Name)
                and isinstance(following, Expr)
                and isinstance(following.value, Constant)
                and isinstance(following.value.value, str)
            ):
                descriptions[field_node.target.id] = " ".join(
                    following.value.value.split()
                )
    return descriptions


def _compile(
    model: type[BaseModel],
    parser_base: type[BaseModel],
    ancestors: tuple[type[BaseModel], ...],
) -> Schema:
    if model in ancestors:
        raise ParserDefinitionError(
            f"{model.__name__}: recursive command trees are invalid"
        )
    name = model.__dict__.get("_cli_name")
    if (
        not isinstance(name, str)
        or not fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name)
        or name in ("completion", "__complete")
    ):
        raise ParserDefinitionError(
            f"{model.__name__}: missing, invalid, or reserved cli_name"
        )
    model.model_rebuild()
    descriptions = _attribute_descriptions(model)
    fields: list[CLIField] = []
    terminal = False
    for field_name, field in model.model_fields.items():
        annotation, metadata = annotation_parts(field.annotation)
        field = copy(field)
        field.annotation = annotation
        field.metadata = metadata + field.metadata
        markers = [item for item in field.metadata if isinstance(item, Marker)]
        if any(isinstance(item, CLI) for item in field.metadata) and (
            not markers or markers[-1].kind != "option"
        ):
            raise ParserDefinitionError(f"{field_name}: CLI settings require Opt")
        if not markers:
            continue
        # Cmd[Delegated[X]] has both markers on the outer Annotated value.
        single_delegated = markers == [Marker("delegated"), Marker("command")]
        if single_delegated:
            markers = [Marker("command")]
        if len(markers) != 1 or markers[0].kind == "delegated":
            raise ParserDefinitionError(
                f"{model.__name__}.{field_name}: invalid CLI markers"
            )
        descriptor = _compile_field(
            field_name,
            field,
            markers[0].kind,
            parser_base,
            (*ancestors, model),
            single_delegated=single_delegated,
        )
        if field_name in descriptions:
            descriptor = replace(descriptor, description=descriptions[field_name])
        if descriptor.kind == "argument":
            if terminal:
                raise ParserDefinitionError(
                    f"{field_name}: positional follows terminal positional"
                )
            terminal = descriptor.repeated or not descriptor.required
        fields.append(descriptor)
    commands = [field for field in fields if field.kind == "command"]
    if len(commands) > 1:
        raise ParserDefinitionError(f"{name}: at most one Cmd field is allowed")
    if commands and any(field.kind == "argument" for field in fields):
        raise ParserDefinitionError(f"{name}: Cmd and Arg fields cannot coexist")
    version = model.__dict__.get("_cli_version")
    if version is not None and (not isinstance(version, str) or not version.strip()):
        raise ParserDefinitionError(f"{name}: version must be a nonempty string")
    flags = [flag for field in fields if field.kind == "option" for flag in field.flags]
    reserved = {"--help", "-h"} | ({"--version"} if version is not None else set())
    if len(flags) != len(set(flags)) or reserved.intersection(flags):
        raise ParserDefinitionError(f"{name}: duplicate or reserved option name")
    return Schema(
        " ".join(cleandoc(model.__dict__.get("__doc__") or "").split()),
        tuple(fields),
        model,
        name,
        version,
    )


def compile_schema(model: type[BaseModel], parser_base: type[BaseModel]) -> Schema:
    """Validate lazily, without caching mutable Pydantic field definitions."""
    try:
        return _compile(model, parser_base, ())
    except ParserDefinitionError:
        raise
    except Exception as e:
        raise ParserDefinitionError(f"{model.__name__}: {e}") from e
