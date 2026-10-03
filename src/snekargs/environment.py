"""Decode explicit environment bindings only for options missing from argv."""

from json import loads
from typing import Any

from snekargs.errors import ArgumentValidationError, ValidationIssue
from snekargs.schema import CLIField


def environment_value(field: CLIField, text: str) -> Any:
    """Use CLI scalar conversions and JSON arrays, never delimiter splitting."""
    try:
        if field.scalar is bool:
            normalized = text.strip().lower()
            if normalized in ("1", "true", "yes", "on"):
                return True
            if normalized in ("0", "false", "no", "off"):
                return False
            raise ArgumentValidationError(["Expected a boolean environment value"])
        raw = loads(text) if field.repeated else text
        if field.repeated and raw is None and field.nullable:
            return None
        if field.repeated and not isinstance(raw, list):
            raise ArgumentValidationError(["Expected a JSON array"])
        converted: list[Any] = []
        for item in raw if field.repeated else (raw,):
            if not isinstance(item, str) and not (
                field.scalar in (int, float)
                and isinstance(item, (int, float))
                and not isinstance(item, bool)
            ):
                raise ArgumentValidationError(["Invalid environment item type"])
            assert field.scalar is not None
            scalar = field.scalar(str(item))
            if field.choices and scalar not in field.choices:
                raise ArgumentValidationError(["Invalid environment choice"])
            converted.append(scalar)
        return tuple(converted) if field.repeated else converted[0]
    except Exception as e:
        issue = ValidationIssue(
            code="environment_value",
            label=field.flag,
            location=(field.name,),
            message=f"Invalid value in environment variable {field.env}",
        )
        raise ArgumentValidationError(
            [f"{issue.label}: {issue.message}"], issues=(issue,)
        ) from e
