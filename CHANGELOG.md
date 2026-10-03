# Changelog

## 0.1.0, unreleased

- `Command` declarations with `Parameter` defaults, CLI settings, and constraints.
- Explicit library `parse(tokens)` and terminal-owning `parse_cli()` operations.
  Existing parsing entry points keep their original behavior.
- Static inference examples and negative type-checker contract tests.

- Typed options, positionals, repeated values, nested commands, and delegation.
- PEP 695 aliases, including specialized generic aliases.
- Explicit short and long aliases through `CLI` metadata.
- Optional boolean negation and per-command version output.
- Explicit environment bindings with CLI > environment > model default precedence.
- Structured validation issues and non-exiting `parse_safe()`.
- Static Bash, Zsh, and Fish completion with no application callbacks.
- Interactive Zsh coverage for native completion helpers and quoted input.
- Wheel compatibility CI for Linux, macOS, and Windows, with minimum and latest
  Pydantic v2 dependencies.
- MIT license, guarded release publishing, runnable applications, and benchmarks.
