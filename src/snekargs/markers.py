"""Annotation markers that leave ordinary Pydantic model types unchanged."""

from dataclasses import dataclass
from typing import Annotated, TypeVar


@dataclass(frozen=True)
class Marker:
    """Metadata identifying the grammar role of an annotated field."""

    kind: str


T = TypeVar("T")
Opt = Annotated[T, Marker("option")]
Arg = Annotated[T, Marker("argument")]
Cmd = Annotated[T, Marker("command")]
Delegated = Annotated[T, Marker("delegated")]


@dataclass(frozen=True)
class CLI:
    """Extra option behavior, independent of Pydantic aliases.

    ```python
    from typing import Annotated
    from snekargs import CLI, Opt

    verbose: Annotated[Opt[bool], CLI(aliases=("-v",), negatable=True)] = False
    ```

    Environment values apply only when that option is absent on the CLI.
    Repeated environment values use a JSON array. No secret values enter help.
    """

    aliases: tuple[str, ...] = ()
    env: str | None = None
    negatable: bool = False
