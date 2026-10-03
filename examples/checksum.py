"""A usable streaming SHA-256 CLI with explicit environment-bound chunk size."""

import asyncio
import sys
from hashlib import sha256
from pathlib import Path

from snekargs import (
    Arg,
    Command,
    Opt,
    Parameter,
    SnekargsError,
)


class Checksum(Command, cli_name="checksum", version="0.1.0"):
    """Print SHA-256 checksums for one or more files."""

    files: Arg[tuple[Path, ...]]
    """Files to hash, in input order."""
    chunk_size: Opt[int] = Parameter(
        1024 * 1024,
        aliases=("-c",),
        env="CHECKSUM_CHUNK_SIZE",
        ge=1,
        le=64 * 1024 * 1024,
    )


class ChecksumError(SnekargsError):
    """A requested file could not be read."""


def _checksum(path: Path, chunk_size: int) -> str:
    """Bound memory usage independently of file size; called in an executor."""
    digest = sha256()
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(chunk_size):
                digest.update(chunk)
    except OSError as e:
        raise ChecksumError(f"{path}: {e.strerror}") from e
    return digest.hexdigest()


async def main() -> int:
    """Hash files sequentially and return a process-compatible status."""
    try:
        args = Checksum.parse_cli()
        for path in args.files:
            digest = await asyncio.to_thread(_checksum, path, args.chunk_size)
            print(f"{digest}  {path}")
    except ChecksumError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
