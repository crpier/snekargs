# Compatibility and release policy

## Supported configurations

- Python 3.14. Earlier versions are unsupported. New Python minor versions become
  supported after their stable release and a passing compatibility matrix.
- Pydantic `>=2.13.4,<3`. CI tests the minimum and newest available v2 release.
- Core parsing on Linux, macOS, and Windows. CI tests installed wheels on all three.
- Bash, Zsh, and Fish completion on Linux and macOS. CI exercises Ubuntu's shells,
  macOS's system Bash and Zsh, and Homebrew Fish. Interactive tests require a PTY.
- Windows shell completion is not supported. Core parsing remains independent of
  the Unix shells and the test-only `pexpect` dependency.

CI configuration is not a claim that remote jobs have already passed. Check the
workflow run for each release. `uv.lock` fixes the development environment; users
installing wheels select dependencies within the published version range.

## Stability

Before 1.0, breaking public changes require a minor version bump and a changelog
entry. Patch releases preserve documented behavior. After 1.0, breaking changes
require a major version bump. Deprecations remain supported for at least one
minor release before removal in the next allowed breaking release.

The public interface consists of exports in `snekargs.__all__`, documented parser
methods, CLI metadata, and documented field descriptors. Internal parser
classes, completion function names, generated script text, and exact argparse
wording are not stable interfaces. Grammar failures retain status 2; successful
help, version, and completion retain status 0.

Structured issue `code` values follow Pydantic where applicable and may gain new
values. Callers must handle unknown codes. `.location` retains Pydantic locations.
`.label` supplies the CLI name. Raw input and validation contexts are not copied
into issues. Custom validator messages can still contain anything supplied by
application code. Exception causes preserve original diagnostics and can contain
raw inputs. Avoid logging full exception chains when parsing secrets.

## Execution contract

`Command.parse(tokens)` is the library operation. It returns the command model
or raises `ParserExit`, `ArgumentValidationError`, or `ParserDefinitionError`.
It neither prints library output nor exits the process.

`Command.parse_cli(tokens=None)` owns terminal output and process exits. It
prints help/version/completion and exits 0, or prints grammar/value diagnostics
and exits 2. Declaration errors still raise. Omitted tokens read `sys.argv[1:]`.

`BaseArgParser` remains an alias for `Command`. Legacy `parse_args`, `parse_argv`,
`parse_safe`, and `CLI` metadata retain their documented behavior. In particular,
`parse_args` and `parse_argv` still raise value errors rather than exiting for
those failures. No existing caller silently adopts the new execution policy.

## Validation contract

Grammar conversion precedes Pydantic validation. Selected children are validated
first, then supplied as model instances to the parent. This deliberately preserves
ordinary Pydantic nesting behavior, including `revalidate_instances` settings.
After-model validators can run again when a child enters its parent, even with
Pydantic's default instance revalidation policy.

Validators should be idempotent and must not perform irreversible actions. Run
side effects after parsing succeeds. The library does not bypass parent field
validators, union validation, or user model configuration to force exactly-once
validator execution. `parse()` suppresses library printing/exits only, not
arbitrary user-validator side effects or exceptions derived from `BaseException`.

## Release checklist

1. Update the package version and changelog. Review all compatibility jobs.
2. Build and test both distribution formats. `uv build` builds the wheel from
   the source distribution; CI then installs that wheel before running tests.
3. Run the release workflow manually to validate artifacts without publishing.
4. Configure a PyPI trusted publisher for repository `crpier/snekargs`, workflow
   `release.yml`, environment `pypi`. Configure required reviewers on that GitHub
   environment. These account settings cannot be created by source code alone.
5. Create a GitHub release tagged `v<package-version>`. A non-prerelease publishes
   only after checks and the configured environment approval. Pre-releases and
   manual workflow runs build artifacts without publishing.
6. Install the published package into a clean environment and smoke-test it.

No release has been published by implementing these workflows. The package remains
beta pending real application adoption. Bundled examples and synthetic benchmarks
are useful evidence, but do not substitute for deployed use.
