# Performance measurements

```sh
uv run python benchmarks/measure.py --commands 100 --iterations 20
```

The JSON report records Python, Pydantic, OS, sample count, tree width, startup
wall time, fresh-process import time, parser construction, model parsing, static
Bash script generation, and generated script size. Times are milliseconds.

`baseline.json` is one local Linux run with Python 3.14.2, Pydantic 2.13.4,
100 commands, two options per command, and five iterations. Median fresh-process
startup was about 66 ms; median parsing was about 83 ms. Five samples are a smoke
measurement, not a reliable tail-latency estimate or a performance guarantee.
CI uploads independent reports for Linux and macOS without flaky timing gates.

Compilation deliberately does not cache mutable Pydantic definitions. Source
inspection and building unused command parsers contribute to wide-tree cost.
The benchmark excludes dynamic model declaration time from parser timings but
includes schema compilation on every operation. Import measurements launch a
fresh interpreter each time; they do not flush OS filesystem caches.

Before setting a regression budget, collect enough runs on fixed hardware.
Compare the same tree width and dependency versions. For a real application,
measure its complete process startup separately, including its own imports and
model declarations. Synthetic examples do not establish deployed performance.
