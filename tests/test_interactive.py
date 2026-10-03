"""Real Zsh completion through a pseudo-terminal, without mocked native helpers."""

import asyncio
import os
from pathlib import Path
from shlex import quote, split
from shutil import which
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pexpect import spawn
from snektest import Param, test

from snekargs import CLI, BaseArgParser, Opt, ParserExit


class Interactive(BaseArgParser, cli_name="interactive"):
    mode: Annotated[
        Opt[
            Literal["fast", "slow", "two words", "quo'te", 'double"quote', "semi:colon"]
        ],
        CLI(aliases=("-m",)),
    ] = "fast"
    output: Opt[Path | None] = None
    verbose: Opt[bool] = False


def _complete_in_terminal(script: str, line: str, left: int) -> list[str]:
    """Run all blocking PTY and filesystem work in the calling test's executor."""
    executable = os.environ.get("SNEKARGS_TEST_ZSH") or which("zsh")
    assert executable, "Install zsh for interactive completion tests"
    with TemporaryDirectory(prefix="snekargs-zle-") as directory:
        source = Path(directory) / "completion.zsh"
        source.write_text(script)
        (Path(directory) / "two files.txt").touch()
        environment = dict(os.environ, TERM="xterm", LC_ALL="C", ZDOTDIR=directory)
        with spawn(
            executable, ["-f"], env=environment, encoding="utf-8", timeout=15
        ) as terminal:
            terminal.sendline(
                "PROMPT='SNEK> '; RPROMPT=''; "
                "autoload -Uz compinit; compinit -D -i; "
                "unsetopt correct correctall; bindkey -e; "
                f"source {quote(str(source))}; cd {quote(directory)}; "
                "_capture() { print -r -- ''; "
                "print -r -- __BUFFER__${BUFFER}__END__; "
                "BUFFER=''; zle reset-prompt; }; "
                "zle -N _capture; bindkey '^X^O' _capture; "
                "print -r -- __READY__"
            )
            terminal.expect(r"\r\n__READY__\r\n")
            terminal.send(line + "\x02" * left + "\t\x18\x0f")
            terminal.expect(r"\r\n__BUFFER__(.*?)__END__")
            buffer = terminal.match.group(1)
            return split(buffer)


@test(
    [
        Param(
            ("interactive --mode sl", 0, ["interactive", "--mode", "slow"]), "literal"
        ),
        Param(("interactive -m sl", 0, ["interactive", "-m", "slow"]), "short-option"),
        Param(
            ("interactive --mode tw", 0, ["interactive", "--mode", "two words"]),
            "space",
        ),
        Param(
            ("interactive --mode qu", 0, ["interactive", "--mode", "quo'te"]),
            "single-quote",
        ),
        Param(
            ("interactive --mode do", 0, ["interactive", "--mode", 'double"quote']),
            "double-quote",
        ),
        Param(
            ("interactive --mode se", 0, ["interactive", "--mode", "semi:colon"]),
            "colon",
        ),
        Param(
            ("interactive --mode 'tw", 0, ["interactive", "--mode", "two words"]),
            "quoted-prefix",
        ),
        Param(
            (
                "interactive --output tw",
                0,
                ["interactive", "--output", "two files.txt"],
            ),
            "native-path",
        ),
        Param(
            ("interactive --output=tw", 0, ["interactive", "--output=two files.txt"]),
            "attached-path",
        ),
        Param(
            (
                "interactive --mode sl --verbose",
                len(" --verbose"),
                ["interactive", "--mode", "slow", "--verbose"],
            ),
            "cursor-before-option",
        ),
    ],
    mark="slow",
)
async def zsh_interactive_completion(case: tuple[str, int, list[str]]) -> None:
    """ZLE exercises actual _describe, _files, quoting, and cursor state."""
    try:
        Interactive.parse_safe(["completion", "zsh"])
    except ParserExit as e:
        script = e.stdout
    else:
        raise AssertionError("Completion did not stop parsing")

    completed = await asyncio.to_thread(_complete_in_terminal, script, case[0], case[1])

    assert completed == case[2], completed
