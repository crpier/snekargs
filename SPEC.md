# snekargs Specification

> **Status: TENTATIVE.** This is a working draft, not a final contract. Behavior,
> API shapes, and naming are still open to revision. Open questions are collected
> in [§17](#17-open-questions).

## 1. Purpose

`snekargs` is a typed command-line interface library built on Pydantic models and
`argparse` behavior.

CLI authors declare parser types by subclassing `BaseArgParser`. Marked model
fields define options, positional arguments, and subcommands. Parsing returns
validated instances of those parser types.

This document is the sole source of truth for the project. There is no
compatibility requirement with any earlier implementation.

## 2. Public API

The top-level `snekargs` package exports:

- `BaseArgParser`
- `Arg`
- `Opt`
- `Cmd`
- `Delegated`
- `SnekargsError`
- `ParserDefinitionError`
- `ArgumentValidationError`

Example:

```python
from snekargs import BaseArgParser, Opt


class ServeArgs(BaseArgParser, cli_name="serve"):
    """Serve the application."""

    host: Opt[str] = "127.0.0.1"
    """Host to bind."""

    port: Opt[int] = 8000
    """Port to bind."""

    reload: Opt[bool] = False
    """Reload when source files change."""
```

### 2.1 `BaseArgParser` public methods

Exact signatures (no hidden parameters):

```python
@classmethod
def cli_name(cls) -> str: ...

@classmethod
def parse_args(cls, args: Sequence[str] | None = None) -> Self: ...

@classmethod
def parse_argv(
    cls,
    argv: Sequence[str],
    *,
    inject_completion: bool = True,
    prog: str | None = None,
) -> Self: ...

@classmethod
def build_parser(
    cls,
    color: bool = False,
    inject_completion: bool = False,
    prog: str | None = None,
) -> argparse.ArgumentParser: ...

@classmethod
def populate_parser(cls, parser: argparse.ArgumentParser, color: bool = False) -> None: ...

@classmethod
def iter_cli_fields(cls) -> Iterator[...]: ...
```

- `parse_args(args=None)` parses the supplied tokens or `sys.argv[1:]` when
  omitted. It is equivalent to `parse_argv(args or sys.argv[1:])`.
- `parse_argv` parses an explicit token sequence. `inject_completion=True` makes
  the built-in `completion` / `__complete` entrypoints available for this parse.
- `build_parser` returns an `argparse.ArgumentParser` for the parser type. It
  does not advertise completion commands unless `inject_completion=True`.
- `populate_parser` adds the parser type's grammar to an existing
  `argparse.ArgumentParser`.
- `iter_cli_fields` yields CLI-participating fields in declaration order.
- `color=True` renders help and usage with ANSI styling. `color=False` output is
  plain and byte-deterministic for tests.
- The program name defaults to `cli_name` and may be overridden via `prog`.

Normal parsing returns a validated instance of the requested parser type. Help,
completion, and command-line grammar failures terminate through `SystemExit`.

## 3. Marker Types

- `Opt[T]`: named option, exposed as `--field-name`.
- `Arg[T]`: positional argument.
- `Cmd[T1 | T2 | ...]`: subcommand union.
- `Delegated[T]`: subcommand branch that hands the remaining token stream to
  another parser type.

Only fields marked with `Opt`, `Arg`, or `Cmd` participate in CLI grammar.

Unmarked fields remain ordinary Pydantic fields. They are not shown in help and
cannot be supplied through the CLI. Their defaults, default factories, and
validation still run normally. An unresolved required unmarked field causes
post-parse model validation to fail with `ArgumentValidationError`.

Pydantic aliases never affect CLI option names, positional labels, help,
completion, or diagnostics. Those always derive from declared Python field
names.

## 4. Parser Type Rules

Every concrete parser type must define a stable `cli_name`, supplied as a class
keyword argument: `class X(BaseArgParser, cli_name="x")`.

A CLI name must:

- Match `[A-Za-z0-9][A-Za-z0-9._-]*`.
- Not equal the reserved names `completion` or `__complete`.

Missing or invalid CLI names produce `ParserDefinitionError` when the parser
schema is first needed (lazy validation: at build, introspection, completion, or
parse time — not necessarily at class definition time).

Statically declared and dynamically created parser types (e.g. via
`pydantic.create_model` or runtime registries) must behave equivalently.

Parser types remain ordinary Pydantic model types outside CLI operations.

## 5. Field Order and Descriptions

CLI fields are processed in model declaration order. This order controls
positional grammar and deterministic help ordering.

A parser type's own class docstring supplies its command description. Inherited
docstrings do not.

CLI field descriptions are resolved in this priority:

1. The attribute docstring:

   ```python
   verbose: Opt[bool] = False
   """Enable verbose logging."""
   ```

2. `pydantic.Field(description=...)` — the fallback, and the only channel
   available to dynamically created parser types.
3. Otherwise the description is empty.

Descriptions used by help and completion collapse consecutive whitespace into
single spaces and trim leading and trailing whitespace.

## 6. Options

Option names derive from field names by replacing underscores with hyphens and
prefixing `--`: `junit_xml: Opt[str]` becomes `--junit-xml`.

Long-option abbreviation is disabled everywhere: `--junit` must not match
`--junit-xml`. There are no short flags and no `--no-x` negation flags. Both
`--opt value` and `--opt=value` spellings are accepted.

### 6.1 Supported option types

- `str`
- `int`
- `float`
- `pathlib.Path`
- `bool`
- `Literal[...]` containing only string choices
- `tuple[T, ...]` for repeated options, where `T` is a supported non-boolean
  scalar or string `Literal`
- Nullable forms (`T | None`) of supported non-boolean option types

Unsupported shapes produce `ParserDefinitionError`.

### 6.2 Requiredness and defaults

An option is required if and only if it has no default value. A nullable
annotation does not make it optional.

```python
path: Opt[str]                  # required
target: Opt[str | None]         # required
target: Opt[str | None] = None  # optional, defaults to None
```

Default factories are not permitted on `Opt` fields and produce
`ParserDefinitionError`. (Rationale: factory defaults cannot be rendered in help
or compiled into static completion scripts, and they muddy the requiredness
invariant. Factories remain legal on unmarked fields.)

Defaults are applied by Pydantic model validation, not eagerly by the parser:
omitted defaulted fields behave like ordinary model defaults.

### 6.3 Boolean options

Boolean options are presence flags. Supplying the flag produces `True`.

A boolean option must:

- Have an explicit default of `False`.
- Never be required.
- Never be nullable.
- Never be repeated.
- Never default to `True`.

Any other boolean shape produces `ParserDefinitionError`.

### 6.4 Repeated options

`Opt[tuple[T, ...]]` declares a repeated option. Each occurrence consumes
exactly one value.

- `--tags alpha --tags beta` produces `("alpha", "beta")`.
- `--tags alpha beta` is a grammar error; one occurrence takes one value.
- `--tags alpha,beta` produces `("alpha,beta",)`; values are never comma-split.
- A required repeated option requires at least one occurrence.
- A nullable repeated option defaulting to `None` produces `None` when omitted
  and a tuple when present.
- A defaulted repeated option may default to `()` or any valid non-empty tuple.
- Fixed-length and heterogeneous tuples (e.g. `tuple[str, int]`) are
  unsupported.

### 6.5 Literal options

All `Literal` choices must be strings; non-string choices produce
`ParserDefinitionError`. Supplying a value outside the choices is a grammar
error. A `Literal` default must be one of the declared choices, or `None` where
nullability permits it.

## 7. Positional Arguments

### 7.1 Supported positional types

- `str`
- `int`
- `float`
- `pathlib.Path`
- `Literal[...]` containing only string choices
- `tuple[T, ...]` for variadic positionals, where `T` is a supported non-boolean
  scalar or string `Literal`
- Nullable forms of supported non-boolean positional types

Boolean positionals (scalar or variadic) produce `ParserDefinitionError`.

### 7.2 Requiredness and defaults

A positional is required if and only if it has no default value. A nullable
annotation alone does not make it optional.

```python
project: Arg[str]                # required
project: Arg[str | None]         # required
project: Arg[str | None] = None  # optional
action: Arg[Literal["serve", "seed"]] = "serve"  # optional, defaults to "serve"
```

When a defaulted positional is omitted, normal Pydantic default handling
applies. Default factories are not permitted on `Arg` fields.

### 7.3 Terminal positionals

A terminal positional is either:

- A defaulted scalar positional; or
- Any variadic positional.

No positional may follow a terminal positional; violations produce
`ParserDefinitionError`. Options may still be declared after one.

### 7.4 Variadic positionals

`Arg[tuple[T, ...]]` declares a variadic positional.

- Without a default, it requires one or more values.
- With a default, it accepts zero or more values.
- Supplied values produce a tuple.
- Defaults may be `()`, a valid non-empty tuple, or `None` where nullability
  permits it.

## 8. Subcommands

A parser type may declare at most one `Cmd` field. It may not mix a `Cmd` field
with `Arg` fields. Options may coexist with a `Cmd` field.

A `Cmd` field:

- Is a union of parser types and/or `Delegated[...]` branches.
- Must contain at least two branches, **unless** its sole branch is
  `Delegated[...]` — `Cmd[Delegated[X]]` is valid, `Cmd[X]` alone is not.
  (Rationale: a single plain branch forces a token that selects nothing;
  delegation changes parse semantics, so a single delegated branch earns its
  keep — notably for runtime-generated registries with one entry.)
- Is required and non-nullable.
- Has no default and no default factory.
- Has unique sibling command names after resolving each branch's `cli_name`.
- Contains no non-parser branches.

Violations produce `ParserDefinitionError`.

Example:

```python
class BuildArgs(BaseArgParser, cli_name="build"):
    release: Opt[bool] = False


class TestArgs(BaseArgParser, cli_name="test"):
    junit_xml: Opt[str | None] = None


class RootArgs(BaseArgParser, cli_name="pulse"):
    verbose: Opt[bool] = False
    command: Cmd[BuildArgs | TestArgs]


parsed = RootArgs.parse_args(["--verbose", "build", "--release"])
assert parsed.verbose is True
assert isinstance(parsed.command, BuildArgs)
assert parsed.command.release is True
```

Subcommands nest recursively. Selecting a parser whose own required subcommand
is omitted is a grammar error (`SystemExit`). Fields with the same Python name
in different parser scopes do not collide during parsing or reconstruction.

Parent options must appear before the selected subcommand. After selection,
only options belonging to the active child parser are accepted.

## 9. Delegated Subcommands

`Delegated[T]` is valid only as a branch of `Cmd[...]`. It wraps exactly one
parser type, never a union.

A delegated branch behaves as follows:

1. The parent recognizes the delegated parser's command token.
2. The parent stops consuming tokens.
3. The unchanged remaining suffix is parsed as a fresh invocation of the
   delegated parser.
4. The resulting child instance is stored in the parent's `Cmd` field.

Parent options are not accepted after delegated handoff. Delegation may chain
through multiple levels.

```python
class DevArgs(BaseArgParser, cli_name="dev"):
    reload: Opt[bool] = False
    host: Opt[Literal["localhost", "0.0.0.0"]] = "localhost"


class WorkbenchArgs(BaseArgParser, cli_name="workbench"):
    verbose: Opt[bool] = False
    command: Cmd[Delegated[DevArgs]]


parsed = WorkbenchArgs.parse_args(["--verbose", "dev", "--reload", "--host", "0.0.0.0"])
assert isinstance(parsed.command, DevArgs)
```

(Note: argv excludes the executable/root name, per `sys.argv[1:]` convention.)

Parent help labels delegated branches with `(delegated)`. Delegated child help
uses the child's own program name, such as `usage: dev`. Non-delegated nested
help uses the full command chain, such as `usage: pulse workbench fmt`.

Completion hands off at the same boundary: after handoff it offers delegated
child candidates and no parent candidates.

## 10. Parsing and Validation

Command-line grammar and Pydantic validation are distinct failure phases.

### 10.1 Command-line grammar (parser layer)

Enforces option spelling, scalar conversion, required options and positionals,
literal choices, required subcommands, token arity, help, and completion
command usage.

Grammar failures follow normal `argparse` behavior: print a usage/error message
and raise `SystemExit` with a nonzero status.

### 10.2 Model validation (Pydantic layer)

After grammar parsing, Pydantic applies defaults, field validators, model
validators, nullable/default semantics, and validation of unmarked fields.

The result is a validated instance of the requested parser type. Nested and
delegated instances are also validated Pydantic models.

Any Pydantic validation failure arising during CLI parsing is wrapped in
`ArgumentValidationError`. Pydantic exception types must not escape the public
CLI parsing API.

## 11. Exceptions

Except for `SystemExit` used by command-line control flow, the library raises
only its own exception types from public operations. Built-in and dependency
exception types must not escape.

### 11.1 Hierarchy

- `SnekargsError` — base for all library errors.
  - `ParserDefinitionError` — invalid parser declarations or unsupported CLI
    field schemas.
  - `ArgumentValidationError` — post-parse Pydantic model validation failures.

### 11.2 Definition errors

Raised lazily, when parser construction, introspection, completion, or parsing
first requires the schema. Rejected declarations include, at minimum:

- Missing, malformed, or reserved `cli_name`
- Multiple `Cmd` fields
- Mixing `Arg` and `Cmd`
- Nullable or defaulted `Cmd`, or `Cmd` with a default factory
- Single-branch `Cmd` whose branch is not `Delegated`
- Duplicate sibling command names
- A non-parser `Cmd` branch
- `Delegated` outside `Cmd`, or `Delegated` wrapping a union
- A parser type inside `Opt` or `Arg`
- Unsupported scalar, literal, nullable, or tuple shapes
- Default factories on `Opt`, `Arg`, or `Cmd`
- Invalid boolean option forms (required, nullable, repeated, default `True`,
  missing default)
- Boolean positionals
- A positional after a terminal positional

### 11.3 Argument validation errors

`ArgumentValidationError` provides:

- `.message`: the complete human-readable message.
- `.errors`: an ordered `list[str]` of formatted error lines.
- `str(error) == error.message`.

The message begins with `Invalid argument values:`. Each error line uses the
most specific user-facing label:

- Options use their full flag, such as `--user-name`.
- Positionals use their field name without `--`.
- Unmarked fields use their field name.
- Nested failures identify the failing child field, not the parent `Cmd` field.
- Indexed failures retain enough location information to identify the failing
  element.
- Model-level failures use a clear model-level label rather than inventing an
  option.

Example:

```text
Invalid argument values:
  --name: Value error, must not be bad
```

## 12. Help

Help follows standard `argparse` conventions.

- Program name defaults to `cli_name`; callers may override via `prog`.
- Long-option abbreviation is disabled.
- Required named options appear as named options, such as `--path PATH`.
- Repeated options appear as repeatable flags, such as `--tags TAGS`.
- Positionals appear in help; literal positionals show choices such as
  `{build,test}`.
- Subcommand help lists command names and descriptions.
- Delegated commands are marked `(delegated)`.
- With `color=False`, output is deterministic for test assertions.
- `build_parser()` does not advertise completion commands by default.
- User-facing parsing (`parse_args`) with `--help` shows the visible
  `completion` command but never `__complete`.

Help prints to stdout and raises `SystemExit(0)`.

## 13. Completion Commands

Every parser type supports two built-in entrypoints during user-facing parsing:

```text
completion [shell]
__complete <shell> -- <words...>
```

These are recognized by first-token interception, before user-defined grammar —
including for parsers with positionals. Consequence: a first positional can
never receive the literal value `completion` or `__complete`. The words passed
to hidden completion exclude the executable name.

Supported shells: `bash`, `zsh`, `fish`.

### 13.1 Static completion scripts

`completion [shell]` prints a self-contained static completion script to stdout
and raises `SystemExit(0)`.

If `shell` is omitted, detection order is:

1. `FISH_VERSION`
2. `ZSH_VERSION`
3. `BASH_VERSION`
4. Basename of `SHELL`, when it is `bash`, `zsh`, or `fish`

(Practical note: `ZSH_VERSION`/`BASH_VERSION` are shell variables, not exported
env vars, so detection usually falls through to `SHELL`.)

On detection failure, print:

```text
Unable to detect shell. Pass one of: bash, zsh, fish.
```

and raise `SystemExit` with a nonzero status.

Generated scripts:

- Never invoke Python, `snekargs`, or `__complete` during tab completion.
- Derive candidates from the live parser schema at generation time.
- Include all reachable command names, option flags, and string-literal values.
- Follow nested and delegated parser trees.
- Use shell-native path completion for `pathlib.Path` values.
- Include normalized field and parser descriptions where the shell supports
  them.
- Register completion for the root `cli_name`.

### 13.2 Hidden completion

`__complete` exists for tests and debugging and is absent from visible help.

Shape: `__complete <shell> -- <words...>`. A missing `--` separator,
unsupported shell, or malformed invocation prints a usage/error message and
raises `SystemExit` with a nonzero status. Success raises `SystemExit(0)` after
printing line-oriented records:

```text
candidate<TAB>VALUE<TAB>DESCRIPTION
directive<TAB>NAME<TAB>
```

Descriptions may be empty. Duplicate candidates and directives are suppressed,
preserving first-seen order.

### 13.3 Completion resolution

The final word is the active prefix; earlier words are already-consumed tokens.
To complete from an empty prefix, callers include a final empty word.

Completion must:

- Filter option, command, and literal candidates by active prefix.
- Offer a pending option's values instead of unrelated options or commands.
- Support attached long-option values such as `--mode=s`.
- Return `directive<TAB>paths<TAB>` for an active `pathlib.Path` option or
  positional.
- Offer active positional `Literal` values.
- Stop offering a consumed non-repeatable option; continue offering repeatable
  ones.
- Treat `--` as end-of-options and thereafter offer only positional candidates.
- Follow ordinary nested subcommands.
- Hand off completely after delegated subcommands; never offer parent options
  after any subcommand is selected.

Example cases:

- `["__complete", "bash", "--", "--v"]` includes `candidate\t--verbose`.
- `["__complete", "bash", "--", "test", "--j"]` includes
  `candidate\t--junit-xml`.
- `["__complete", "bash", "--", "--mode", "s"]` includes `candidate\tslow` and
  not `candidate\tfast`.
- `["__complete", "fish", "--", ""]` for a `Path` positional includes
  `directive\tpaths`.
- A documented option produces `candidate\t--verbose\tEnable verbose logging.`.
- A documented command produces `candidate\tserve\tServe the application.`.

Option descriptions come from field descriptions (§5). Command descriptions
come from parser class docstrings. Delegated command descriptions include a
delegated marker.

## 14. Non-goals

- Dynamic completion backed by live systems, networks, subprocesses, or Python
  callbacks during tab completion
- Shell support beyond bash, zsh, and fish
- Positional operands and subcommands in the same parser type
- Multiple `Cmd` fields in one parser type
- Short flags and `--no-x` negation flags
- CLI names derived from Pydantic aliases
- Compatibility with any prior implementation

## 15. Testing Direction

Tests assert externally observable behavior, not private implementation
structure: parser declarations in, argv in, model instances / help text /
diagnostics / completion records out.

Coverage includes: public imports; valid and invalid CLI names; static and
dynamic parser types; every option and positional shape above; every
`ParserDefinitionError` rejection listed in §11.2; nested, delegated, and
chained-delegated parsing; help program names; disabled abbreviation;
validation wrapping and labels; exception hierarchy and non-leakage; static
script generation for all three shells; hidden completion records; and
completion resolution rules in §13.3.

## 16. Dependencies

- Python ≥ 3.14 (per `pyproject.toml`)
- Pydantic v2 (with `use_attribute_docstrings` for §5)
- `argparse` (stdlib) as the grammar and help substrate

## 17. Open Questions

Deliberately unresolved; the spec above records current leanings, not final
answers.

1. **Public API surface.** `parse_args`/`parse_argv` split, `build_parser`,
   `populate_parser`, and `iter_cli_fields` are inherited shapes. In particular:
   should `populate_parser` be public at all, and should `argparse.ArgumentParser`
   appear in the public contract (`build_parser`) or stay internal?
2. **`iter_cli_fields` yield type** — the item shape (field name? marker kind?
   full descriptor?) is unspecified.
3. **`color=True` styling** — which help elements get ANSI styling, and whether
   `NO_COLOR`/`FORCE_COLOR`/TTY detection should influence it.
4. **First-token interception trade-off** — a root parser with positionals can
   never take `completion` as its first positional value; acceptable, or should
   a `--` escape hatch be specified?
5. **Exception granularity** — whether `ParserDefinitionError` should carry
   structured data (offending field, parser type) beyond its message.
