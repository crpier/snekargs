"""Bundled applications exercised as subprocesses, not imported test doubles."""

import asyncio
import os
import sys
from hashlib import sha256
from json import loads
from pathlib import Path
from tempfile import TemporaryDirectory

from snektest import test


@test(mark="slow")
async def checksum_hashes_binary_file() -> None:
    """The example preserves binary bytes and bounds its read size."""
    directory = await asyncio.to_thread(TemporaryDirectory, prefix="snekargs-example-")
    try:
        assert isinstance(directory.name, str)
        path = Path(directory.name) / "with spaces.bin"
        await asyncio.to_thread(path.write_bytes, b"binary\x00\xffinput")
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "examples/checksum.py",
            str(path),
            "-c=3",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        output, errors = await process.communicate()
    finally:
        await asyncio.to_thread(directory.cleanup)

    assert process.returncode == 0, errors.decode()
    assert output.decode().split()[0] == sha256(b"binary\x00\xffinput").hexdigest()


@test(mark="slow")
async def jsonpick_reads_standard_input() -> None:
    """The JSON application supports pipes without requiring filesystem input."""
    environment = {
        key: value for key, value in os.environ.items() if key != "JSONPICK_FILE"
    }
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "examples/jsonpick.py",
        "name",
        "--no-pretty",
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    output, errors = await process.communicate(b'{"name": ["one", "two"]}')

    assert process.returncode == 0, errors.decode()
    assert loads(output) == ["one", "two"]


@test(mark="slow")
async def jsonpick_missing_key_has_failure_status() -> None:
    """Application errors remain distinct from parser failures."""
    environment = {
        key: value for key, value in os.environ.items() if key != "JSONPICK_FILE"
    }
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "examples/jsonpick.py",
        "missing",
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    _, errors = await process.communicate(b"{}")

    assert process.returncode == 1
    assert b"No top-level key" in errors
