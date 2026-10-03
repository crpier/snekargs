# Tiny CLI

A small snekargs application. All command declarations and behavior live in
[`tiny_cli/__init__.py`](tiny_cli/__init__.py).

Requires Python 3.14 and `uv`. The local dependency points to the parent
snekargs checkout; no published package or separate installation is needed.

## Try it

```sh
cd showcase
uv run tiny --help
uv run tiny --version
uv run tiny greet Ada
# Hello, Ada!

uv run tiny greet Ada -n2 --style formal -t friend -t python --no-punctuation
# Good day, Ada [friend] [python]
# Good day, Ada [friend] [python]

TINY_TIMES=3 uv run tiny greet Ada
# Three greetings. Explicit -n overrides the environment.

uv run tiny greet Ada -n9
# Validation error; exit status 2.

uv run tiny -v greet Ada
# Validated command JSON on stderr; greeting on stdout.

uv run tiny count README.md
uv run tiny count README.md -u lines
uv run tiny count --help
```

Root options such as `-v` go before the subcommand. Command options go after it.
`count` reads UTF-8 files and returns status 1 for unreadable files. It never
modifies them.

## What to look at

- `Command` describes a command; `Cmd[Greet | Delegated[Count]]` selects a typed
  child. Delegation gives `count` its own argument parser and diagnostics.
- `Arg[str]` and `Arg[Path]` declare positional values.
- `Opt[T]` declares named options. `Parameter` groups defaults, aliases,
  environment bindings, and Pydantic constraints.
- `Literal` supplies accepted choices and completion candidates.
- `tuple[str, ...]` collects repeated tags. `negatable=True` adds
  `--no-punctuation` alongside `--punctuation`.
- `parse_cli()` handles help, version, grammar errors, and validation failures.
  Successful parsing returns an ordinary typed model.

## Parse without terminal effects

Run this from `showcase/`:

```sh
uv run python - <<'PY'
from snekargs import ArgumentValidationError, ParserExit
from tiny_cli import Tiny

args = Tiny.parse(["greet", "Ada", "-n2"])
print(args.model_dump_json(indent=2))

try:
    Tiny.parse(["greet", "Ada", "-n0"])
except ArgumentValidationError as error:
    for issue in error.issues:
        print(issue.label, issue.code, issue.message)

try:
    Tiny.parse(["greet", "--help"])
except ParserExit as stop:
    print(stop.stdout)  # The caller chooses whether to print captured help.
PY
```

## Shell completion

Generate a static script for Bash, Zsh, or Fish:

```sh
uv run tiny completion bash > tiny.bash
uv run tiny completion zsh > tiny.zsh
uv run tiny completion fish > tiny.fish
```

In Bash, install and enable the local command for the current shell:

```sh
uv sync
export PATH="$PWD/.venv/bin:$PATH"
source tiny.bash
tiny greet Ada --style <TAB>
tiny count <TAB>
```

`<TAB>` means press Tab, not type those characters. Completion covers the direct
`tiny` command, not the `uv run` wrapper. For Zsh, initialize `compinit` before
sourcing `tiny.zsh`. In Fish, add `.venv/bin` with `fish_add_path`, then source
`tiny.fish`. Generated scripts never launch Python or the application.

## Checks

```sh
uv run python -m snektest tests
```
