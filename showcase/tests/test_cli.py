"""Small checks of the showcase's public parsing and application behavior."""

import asyncio
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from snektest import assert_raises, test
from tiny_cli import Greet, Tiny, run

from snekargs import ArgumentValidationError, ParserExit


@test()
async def greeting_options_control_output() -> None:
    args = Tiny.parse(
        [
            "greet",
            "Ada",
            "-n2",
            "--style=formal",
            "-tfriend",
            "--no-punctuation",
        ]
    )
    stdout = StringIO()

    with redirect_stdout(stdout):
        await run(args)

    assert stdout.getvalue() == "Good day, Ada [friend]\n" * 2


@test()
def environment_sets_repeat_count() -> None:
    with patch.dict("os.environ", {"TINY_TIMES": "3"}):
        args = Tiny.parse(["greet", "Ada"])

    assert isinstance(args.command, Greet)
    assert args.command.times == 3


@test()
def explicit_count_overrides_environment() -> None:
    with patch.dict("os.environ", {"TINY_TIMES": "invalid"}):
        args = Tiny.parse(["greet", "Ada", "-n2"])

    assert isinstance(args.command, Greet)
    assert args.command.times == 2


@test()
def repeat_count_is_bounded() -> None:
    with assert_raises(ArgumentValidationError) as caught:
        Tiny.parse(["greet", "Ada", "-n9"])

    assert caught.exception.issues[0].label == "--times"


@test()
async def count_reads_utf8_words() -> None:
    directory = await asyncio.to_thread(TemporaryDirectory, prefix="tiny-test-")
    try:
        assert isinstance(directory.name, str)
        path = Path(directory.name) / "sample.txt"
        await asyncio.to_thread(
            path.write_text, "hello world\nhello café\n", encoding="utf-8"
        )
        args = Tiny.parse(["count", str(path)])
        stdout = StringIO()

        with redirect_stdout(stdout):
            status = await run(args)

        assert status == 0
        assert stdout.getvalue() == "4 words\n"
    finally:
        await asyncio.to_thread(directory.cleanup)


@test()
def completion_offers_styles() -> None:
    with assert_raises(ParserExit) as caught:
        Tiny.parse(["__complete", "bash", "--", "greet", "Ada", "--style", ""])

    assert "candidate\tcasual\t" in caught.exception.stdout
    assert "candidate\tformal\t" in caught.exception.stdout
