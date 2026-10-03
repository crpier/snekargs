"""Parameter declarations combine CLI settings and Pydantic value constraints."""

from typing import Any

from pydantic import Field
from pydantic_core import PydanticUndefined

from snekargs.markers import CLI


def Parameter(
    default: Any = PydanticUndefined,
    *,
    aliases: tuple[str, ...] = (),
    env: str | None = None,
    negatable: bool = False,
    description: str | None = None,
    gt: float | None = None,
    ge: float | None = None,
    lt: float | None = None,
    le: float | None = None,
    min_length: int | None = None,
    max_length: int | None = None,
    pattern: str | None = None,
    strict: bool | None = None,
    validate_default: bool | None = None,
) -> Any:
    """Configure a typed parameter without nesting annotation metadata.

    ```python
    from snekargs import Command, Opt, Parameter

    class Server(Command, cli_name="server"):
        port: Opt[int] = Parameter(8000, aliases=("-p",), env="PORT", ge=1)
    ```

    The annotation still owns the value type and grammar role. Aliases,
    environment bindings, and negation require `Opt`; other settings also
    work on positional fields. Omit `default` to require a value. For custom
    validation, use Pydantic validators or reusable annotated logical types.

    Parameters
    ----------
    default : Any
        Value used when neither the CLI nor a bound environment variable supplies
        one. Omit it to require a value. Declared defaults appear in help, so do
        not put secrets here. Supplied repeated values replace the default tuple.
    aliases : tuple[str, ...]
        Extra spellings for an option, such as `("-p", "--listen")`. The generated
        `--field-name` spelling remains available. Requires an `Opt` field.
    env : str | None
        Environment variable to read when the option is absent from the CLI.
        Precedence is CLI, then environment, then the declared default. Repeated
        values use a JSON array. Environment values never appear in help.
        Requires an `Opt` field. `None` disables environment lookup.
    negatable : bool
        Add a `--no-<name>` spelling to a boolean option, including its long
        aliases. For `punctuation`, this adds `--no-punctuation` to set the value
        to `False`; `--punctuation` sets it to `True`. The last spelling wins.
        Allows a default of `True`. Requires `Opt[bool]`; defaults to `False`.
    description : str | None
        Help text for the parameter. An attribute docstring takes precedence
        when source is available. Use this for dynamically created commands.
    gt : float | None
        Require a numeric value strictly greater than this bound. `None`
        disables the bound. `parse_cli()` exits with status 2 for validation failures.
    ge : float | None
        Require a numeric value greater than or equal to this bound.
        `None` disables the bound.
    lt : float | None
        Require a numeric value strictly less than this bound.
        `None` disables the bound.
    le : float | None
        Require a numeric value less than or equal to this bound.
        `None` disables the bound.
    min_length : int | None
        Minimum string length or number of items in a repeated tuple.
        `None` disables the limit.
    max_length : int | None
        Maximum string length or number of items in a repeated tuple.
        `None` disables the limit.
    pattern : str | None
        Pydantic regular expression constraint for string values. Matching is
        not implicitly anchored; use `^` and `$` to constrain the entire value.
        `None` disables the constraint.
    strict : bool | None
        Control Pydantic coercion after CLI token conversion. For example,
        integer tokens are already integers before strict validation. `None`
        leaves the model's strictness setting unchanged.
    validate_default : bool | None
        Whether Pydantic validates the declared default when it is used.
        `None` inherits the model setting, normally `False`. Help generation
        never runs validators, even when this is `True`.

    Notes
    -----
    Like Pydantic's `Field`, the return type allows assignment to the declared
    value type. It does not change the type of parsed attributes.
    """
    parameter = Field(
        default,
        description=description,
        gt=gt,
        ge=ge,
        lt=lt,
        le=le,
        min_length=min_length,
        max_length=max_length,
        pattern=pattern,
        strict=strict,
        validate_default=validate_default,
    )
    if aliases or env is not None or negatable:
        parameter.metadata.append(CLI(aliases=aliases, env=env, negatable=negatable))
    return parameter
