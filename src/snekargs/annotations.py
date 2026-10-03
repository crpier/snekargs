"""Resolve PEP 695 aliases without changing Pydantic's validation definitions."""

from functools import reduce
from operator import or_
from types import UnionType
from typing import Annotated, Any, Literal, TypeAliasType, Union, get_args, get_origin

from snekargs.errors import ParserDefinitionError


def _substitute(annotation: Any, parameters: dict[Any, Any]) -> Any:
    """Specialize an alias body, leaving literal values and metadata untouched."""
    for parameter, replacement in parameters.items():
        if annotation is parameter:
            return replacement
    origin = get_origin(annotation)
    arguments = get_args(annotation)
    if not arguments or origin is Literal:
        return annotation
    if origin is Annotated:
        return Annotated[_substitute(arguments[0], parameters), *arguments[1:]]
    replaced = tuple(_substitute(argument, parameters) for argument in arguments)
    if replaced == arguments:
        return annotation
    if origin in (Union, UnionType):
        return reduce(or_, replaced)
    if hasattr(annotation, "copy_with"):
        return annotation.copy_with(replaced)
    return origin[replaced]


def annotation_parts(annotation: Any) -> tuple[Any, list[Any]]:
    """Unwrap outer aliases and Annotated metadata, rejecting alias-only cycles."""
    metadata: list[Any] = []
    seen: set[TypeAliasType] = set()
    while True:
        origin = get_origin(annotation)
        if origin is Annotated:
            annotation, *outer = get_args(annotation)
            metadata = outer + metadata
            continue
        alias = origin if isinstance(origin, TypeAliasType) else annotation
        if not isinstance(alias, TypeAliasType):
            return annotation, metadata
        if alias in seen:
            raise ParserDefinitionError(f"Recursive type alias: {alias.__name__}")
        seen.add(alias)
        arguments = get_args(annotation)
        parameters = dict(zip(alias.__type_params__, arguments, strict=False))
        annotation = _substitute(alias.__value__, parameters)
