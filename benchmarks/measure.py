"""Reproducible startup and command-tree measurements, with no timing assertions."""

import asyncio
import sys
from datetime import UTC, datetime
from functools import reduce
from importlib.metadata import version
from json import dumps, loads
from math import ceil
from operator import or_
from platform import platform
from statistics import median
from time import perf_counter
from typing import Any

from pydantic import Field, create_model

from snekargs import Cmd, Command, Opt, ParserExit


class Benchmark(Command, cli_name="benchmark"):
    commands: Opt[int] = Field(100, ge=2, le=1000)
    iterations: Opt[int] = Field(20, ge=1, le=1000)


def _measure_tree(commands: int, iterations: int) -> dict[str, Any]:
    """Measure uncached compilation, parsing, and generation in an executor."""
    children = tuple(
        create_model(
            f"Command{index}",
            __base__=Command,
            __cls_kwargs__={"cli_name": f"command-{index}"},
            count=(Opt[int], 1),
            verbose=(Opt[bool], False),
        )
        for index in range(commands)
    )
    command_union: Any = reduce(or_, children)
    root = create_model(
        "Root",
        __base__=Command,
        __cls_kwargs__={"cli_name": "benchmark-app"},
        command=(Cmd[command_union], ...),
    )
    samples: dict[str, list[float]] = {
        name: [] for name in ("build", "parse", "completion")
    }
    script_size = 0
    for _ in range(iterations):
        started = perf_counter()
        root.build_parser()
        samples["build"].append((perf_counter() - started) * 1000)
        started = perf_counter()
        root.parse(["command-0", "--count=2"])
        samples["parse"].append((perf_counter() - started) * 1000)
        started = perf_counter()
        try:
            root.parse(["completion", "bash"])
        except ParserExit as e:
            script_size = len(e.stdout.encode())
        samples["completion"].append((perf_counter() - started) * 1000)
    return {
        "tree": {"commands": commands, "options_per_command": 2},
        "milliseconds": {
            name: {
                "median": median(values),
                "p95": sorted(values)[ceil(len(values) * 0.95) - 1],
            }
            for name, values in samples.items()
        },
        "bash_script_bytes": script_size,
    }


async def main() -> None:
    """Emit machine-readable measurements suitable for CI artifact comparison."""
    args = Benchmark.parse_cli()
    startup: list[float] = []
    imports: list[float] = []
    for _ in range(args.iterations):
        started = perf_counter()
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "from time import perf_counter; t=perf_counter(); import snekargs; "
            "print((perf_counter()-t)*1000)",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        output, errors = await process.communicate()
        if process.returncode:
            raise ParserExit(process.returncode, stderr=errors.decode())
        startup.append((perf_counter() - started) * 1000)
        imports.append(loads(output))
    report = await asyncio.to_thread(_measure_tree, args.commands, args.iterations)
    report.update(
        measured_at=datetime.now(UTC).isoformat(),
        python=sys.version,
        platform=platform(),
        pydantic=version("pydantic"),
        iterations=args.iterations,
        startup_median_ms=median(startup),
        import_median_ms=median(imports),
    )
    print(dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
