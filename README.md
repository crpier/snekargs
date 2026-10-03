# snekargs

Typed CLI parsing with Pydantic v2 models and `argparse` grammar. Python 3.14+.

## Install

From a checkout:

```sh
python -m pip install .
```

## Declare a command

```python
from pathlib import Path
from typing import Literal

from snekargs import Arg, Command, Opt, Parameter


class Export(Command, cli_name="export"):
    """Export a project."""

    project: Arg[Path]
    """Project directory."""

    format: Opt[Literal["json", "csv"]] = "json"
    """Output format."""

    tags: Opt[tuple[str, ...]] = ()
    """Include a tag. Repeat to include more."""

    verbose: Opt[bool] = False


args = Export.parse(["./project", "--format=csv", "--tags=a", "--tags=b"])
assert args.project == Path("./project")
assert args.tags == ("a", "b")
```

Call `Export.parse_cli()` to read `sys.argv[1:]`. An explicit empty list parses
no tokens. Explicit arguments must be a sequence of strings, such as a list or
tuple. Iterators and mappings raise `ParserDefinitionError`.

Parsing returns an `Export`, so normal Pydantic methods and validators remain
available.

### Field rules

| Marker | CLI behavior |
| --- | --- |
| `Opt[T]` | `--field-name VALUE`, also accepts `--field-name=VALUE` |
| `Opt[bool] = False` | Presence flag, sets `True` |
| `Opt[tuple[T, ...]]` | One value per occurrence; returns a tuple |
| `Arg[T]` | Positional value |
| `Arg[tuple[T, ...]]` | Variadic positional; returns a tuple |
| `Cmd[A \| B]` | Required selection between parser types |
| Unmarked field | Pydantic-only field, never exposed through the CLI |

Scalar types are `str`, `int`, `float`, `Path`, and string-only `Literal`.
Non-boolean values can be nullable. A field is required when it has no default;
`T | None` alone does not make it optional.

Boolean flags default to `False`, unless explicitly configured as negatable.
Short options, extra long spellings, and negation are opt-in through
`Parameter`. Long-option abbreviations remain disabled. Pydantic aliases affect
ordinary model construction, not CLI spelling.

A defaulted scalar positional or any variadic positional must be the last
positional. Options can follow it in the declaration. Default factories are
allowed only on unmarked fields. Supplied repeated values replace the default.
Defaults and validators run through Pydantic after grammar parsing; building
help does not execute user validators.

### Parameter declarations

The annotation declares the value type and grammar role. `Parameter(...)`
configures defaults, descriptions, CLI spellings, environment bindings, and
Pydantic constraints in one place. Ordinary defaults still work:

```python
class Upload(Command, cli_name="upload"):
    file: Arg[Path] = Parameter(description="File to upload.")
    retries: Opt[int] = Parameter(3, aliases=("-r",), ge=0, le=10)
    verbose: Opt[bool] = False
```

Omitting the `Parameter` default makes the field required.
It accepts `gt`, `ge`, `lt`, `le`, `min_length`, `max_length`, `pattern`, `strict`,
and `validate_default`. These are Pydantic constraints, not a second validation
system. For reusable logical types, keep constraints and custom validators in
`Annotated` aliases. Ordinary Pydantic `Field` declarations also remain valid.

`Parameter` documents every keyword for editor hover and signature help.
Keyword hover is verified with `ty`, including explanations for `negatable`,
`env`, and validation constraints in the function docstring.

Parsed attributes retain their annotated types. `ty` checks parsing inputs and
inferred results; it may treat a constructor field assigned `Parameter()` as
optional even when no default was supplied. Runtime construction and parsing
still require that field. See `examples/typed_commands.py`.

## Option settings and version output

```python
from snekargs import Command, Opt, Parameter


class Server(Command, cli_name="server", version="1.2.3"):
    port: Opt[int] = Parameter(
        8000, aliases=("-p", "--listen"), env="SERVER_PORT", ge=1, le=65535
    )
    cache: Opt[bool] = Parameter(True, negatable=True)
```

`-p 9000`, `-p9000`, `-p=9000`, `--listen 9000`, and `--port=9000` all
populate `port`. Argparse also supports short flag groups. `--no-cache` disables
the default; the last positive or negative spelling wins. Negative spellings
are generated for all long aliases, but not short ones. Collisions with another
option or built-in fail schema validation. `--version` prints `server 1.2.3`.
Each child can declare its own version. Without `version=`, no version flag is
reserved or injected.

Explicit environment bindings follow **CLI > environment > model default**.
Only absent options read the environment, and only the selected command branch
is validated. Repeated options replace environment values rather than append.

- Scalar environment values use the same scalar conversion as CLI values.
- Booleans accept `1/0`, `true/false`, `yes/no`, and `on/off`, case-insensitively.
- Repeated values use JSON arrays, such as `TAGS='["a,b", "two words"]'`.
  Numeric arrays may contain numbers or strings. Fractional integers are rejected.
- Nullable repeated fields also accept JSON `null`. Scalar strings always remain
  literal strings, including `null` and empty strings.
- Malformed environment values raise `ArgumentValidationError`. Diagnostics name
  the variable but omit its value. Exception causes can retain raw inputs, so
  avoid logging full tracebacks for secrets. Help never reveals values or changes with
  environment presence.

Aliases, environment bindings, and negation apply only to `Opt` fields. Low-level `build_parser()` and
`populate_parser()` produce grammar only and do not read environment bindings.
Use the model parsing methods to apply defaults, bindings, and validation.

Python 3.14 type aliases work both around and inside markers:

```python
type Count = Opt[int]
type Values[T] = Opt[tuple[T, ...]]
```

Aliases retain their Pydantic constraints and validators. Unsupported CLI shapes
still raise `ParserDefinitionError`; unmarked fields remain Pydantic-only.

## Subcommands and delegation

```python
from snekargs import Command, Cmd, Delegated, Opt


class Build(Command, cli_name="build"):
    """Build the application."""

    release: Opt[bool] = False


class Serve(Command, cli_name="serve"):
    """Serve the application."""

    port: Opt[int] = 8000


class App(Command, cli_name="app"):
    verbose: Opt[bool] = False
    command: Cmd[Build | Delegated[Serve]]


args = App.parse(["--verbose", "serve", "--port=9000"])
assert isinstance(args.command, Serve)
```

Parent options must precede the command token. Only child options apply after
selection. Ordinary nested help uses the full command chain. Delegated help and
grammar diagnostics use the child's own program name, and completion switches
entirely to that child.

One `Cmd` field is allowed per parser, with no `Arg` fields in the same parser.
A single branch is allowed only as `Cmd[Delegated[Child]]`. Trees can nest, but
cannot contain cycles.

## Errors

Choose the execution policy explicitly:

| Operation | Input | Behavior |
| --- | --- | --- |
| `Command.parse(tokens)` | Explicit sequence | Returns a model or raises a domain exception; no library output or process exit |
| `Command.parse_cli(tokens=None)` | Explicit sequence or `sys.argv[1:]` | Returns a model; prints help or diagnostics and exits when parsing stops |

Both accept `prog=` and `inject_completion=`. An explicit empty sequence never
reads process arguments. Both return the concrete command subclass.

`parse()` raises `ParserExit` for help, version, completion, or grammar errors.
Its `status`, `stdout`, and `stderr` describe the requested CLI response.
Value failures raise `ArgumentValidationError`. Invalid declarations raise
`ParserDefinitionError` lazily, when the schema is needed.

`parse_cli()` handles those CLI responses for you. Help, version, and completion
exit with status 0; grammar and value failures exit with status 2. Declaration
errors still raise `ParserDefinitionError`, because they are programming errors.
A standalone application normally needs only:

```python
args = Export.parse_cli()
```

When catching `ArgumentValidationError` from `parse()`,
`error.errors` contains ordered, CLI-labelled lines, such as
`--port: Input should be greater than 0`. All library exceptions derive from
`SnekargsError`. Direct Pydantic model construction keeps Pydantic's normal
exception behavior.

`error.issues` adds immutable `ValidationIssue` records with `code`, `label`,
`location`, and `message`. Existing `error.errors` and `error.message` remain
available. Issues omit raw inputs and Pydantic contexts. Validator-authored
messages can still contain application data.

For embedding, `parse()` returns the model or raises a domain exception.
It never prints library output or calls `sys.exit()`:

```python
from snekargs import ParserExit

try:
    args = Export.parse(["--help"])
except ParserExit as stop:
    # status 0: help/version/completion; status 2: grammar failure
    captured_help = stop.stdout
    captured_errors = stop.stderr
```

Definition and model-validation failures retain their existing exception types.
Capture is per parse, not a process-wide stdout/stderr redirect. User validators
can still print or perform other side effects.

Nested models follow ordinary Pydantic behavior. After-model validators can run
again when a validated child enters its parent. Keep validators idempotent and
perform actions only after parsing succeeds. See the
[validation contract](docs/compatibility.md#validation-contract).

## Help and introspection

Use `parse(["--help"])` to capture help, or `parse_cli(["--help"])` to print it.
The methods below support inspection and integration with existing argparse code.
Most applications do not need them.

- The parser's own class docstring supplies its description.
- Attribute docstrings override `Parameter(description=...)`. When source is
  unavailable, such as runtime-created models, use `Parameter(description=...)`.
- Descriptions collapse whitespace. Field order follows model declaration order.
- Optional parameters show their declared defaults using Python representations.
  Help never substitutes environment values or runs validators. Declared defaults
  are visible, so do not put secrets in them.
- `build_parser(color=False, inject_completion=False, prog=None)` returns an
  `argparse.ArgumentParser`. Parsing it directly returns a `Namespace`, not a
  validated model. Nested destinations use dotted scope names.
- `populate_parser(parser, color=False)` adds grammar to an existing parser.
- `iter_cli_fields()` returns immutable `CLIField` descriptors with `name`,
  `kind`, `description`, `required`, `scalar`, `choices`, `repeated`, `nullable`,
  and `branches`, plus `aliases`, `env`, `negatable`, and `flags`. `kind` is `option`, `argument`, or `command`.

Plain help has a fixed 80-column layout. Explicit `color=True` wraps help and
usage in ANSI bold styling, regardless of terminal or color environment variables.

For dynamic models, pass the class keyword through Pydantic:

```python
from pydantic import create_model
from snekargs import Command, Opt, Parameter

Dynamic = create_model(
    "Dynamic",
    __base__=Command,
    __cls_kwargs__={"cli_name": "dynamic"},
    port=(Opt[int], Parameter(8000, description="Listening port.")),
)
```

## Compatibility entry points

New code should use `Command`, `Parameter`, `parse()`, and `parse_cli()`.
Existing declarations and execution behavior remain supported:

- `BaseArgParser` is the same class as `Command`.
- `Annotated[Opt[T], CLI(...)]` remains supported for existing metadata.
- `parse_safe(tokens)` retains the no-output behavior of `parse(tokens)`.
- `parse_args(tokens=None)` and `parse_argv(tokens)` retain their original mixed
  policy: grammar errors exit, but value errors raise `ArgumentValidationError`.
  They are not aliases for `parse_cli()`, which handles both kinds of user error.
- `build_parser()` and `populate_parser()` remain argparse interoperability tools.

## Shell completion

For an executable named `app`, generate a script once, then source it:

```sh
app completion bash > app.bash
source app.bash
```

Zsh requires `autoload -Uz compinit; compinit` before sourcing its generated
script. For Fish, save `app completion fish` to
`~/.config/fish/completions/app.fish`.

Scripts register the root `cli_name`, follow nested and delegated commands,
complete literals, and use native path completion. They never invoke Python or
the application during tab completion. Regenerate after changing the schema.
Bash, Zsh, and Fish are supported; no bash-completion package is required.

`completion` without a shell checks `FISH_VERSION`, `ZSH_VERSION`, `BASH_VERSION`,
then `SHELL`. For debugging:

```sh
app __complete bash -- serve --port ''
```

The hidden command emits tab-separated `candidate` or `directive` records. The
last word is the active prefix. Include `''` to complete from an empty prefix.

Built-ins intercept the first token in each parser scope, even for parsers with
positionals. Use `-- completion` to pass that word as a positional, or disable
interception with `parse(..., inject_completion=False)`.

## Development

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run ty check src tests examples benchmarks
uv run coverage run -m snektest tests
uv run coverage report
uv build
uv run python examples/pulse.py --help
```

Shell integration tests require `bash`, `zsh`, and `fish` on `PATH`. Override a
binary with `SNEKARGS_TEST_BASH`, `SNEKARGS_TEST_ZSH`, or `SNEKARGS_TEST_FISH`.
Tests exercise native Bash and Fish completion and real interactive Zsh through
a pseudo-terminal. Zsh tests use actual `_describe`, `_files`, quoting, and cursor
state. Additional resolver tests and token-preservation properties run separately.

Bundled applications:

```sh
uv run python examples/checksum.py README.md -c 4096
printf '{"name": "snekargs"}' | uv run python examples/jsonpick.py name --no-pretty
uv run python benchmarks/measure.py --commands 100 --iterations 20
```

The applications run as subprocesses in tests. They are working examples, not
claims of production deployment. See [benchmark notes](benchmarks/README.md),
[compatibility and release policy](docs/compatibility.md), and
[changelog](CHANGELOG.md). MIT licensed.

Implementation review order: `schema.py`, `parser.py`, then `completion.py` and
`scripts.py`. The original behavior contract is in [SPEC.md](SPEC.md). The opt-in settings,
version output, type-alias support, structured diagnostics, and embedded parsing
documented above extend that original spec. In particular, explicit CLI aliases
and negation supersede its earlier restriction to canonical long options.
