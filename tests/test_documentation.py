"""Verify parameter documentation through the editor's language-server protocol."""

import asyncio
import sys
from inspect import getdoc, signature
from json import dumps, loads
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from snektest import test

from snekargs import Parameter


@test()
def every_parameter_has_keyword_documentation() -> None:
    """New keywords must not silently lose editor documentation."""
    documentation = getdoc(Parameter)
    assert documentation is not None
    for name in signature(Parameter).parameters:
        assert f"\n{name} : " in documentation


@test()
async def negatable_keyword_hover_explains_behavior() -> None:
    """Ask ty for keyword hover, not the documentation of the whole function."""
    directory = await asyncio.to_thread(TemporaryDirectory, prefix="snekargs-hover-")
    process: asyncio.subprocess.Process | None = None
    try:
        assert isinstance(directory.name, str)
        workspace = Path(directory.name)
        source = workspace / "example.py"
        code = "from snekargs import Parameter\nParameter(True, negatable=True)\n"
        await asyncio.to_thread(source.write_text, code)
        await asyncio.to_thread(
            (workspace / "ty.toml").write_text,
            f"[environment]\npython = {dumps(sys.executable)}\n",
        )
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "ty",
            "server",
            cwd=workspace,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        writer, reader = process.stdin, process.stdout
        assert writer is not None and reader is not None

        async def send(
            method: str, params: dict[str, Any], request_id: int | None = None
        ) -> None:
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if request_id is not None:
                message["id"] = request_id
            body = dumps(message).encode()
            writer.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            await writer.drain()

        async def receive(request_id: int) -> dict[str, Any]:
            while True:
                headers = await reader.readuntil(b"\r\n\r\n")
                length = next(
                    int(line.split(b":", 1)[1])
                    for line in headers.split(b"\r\n")
                    if line.lower().startswith(b"content-length:")
                )
                response = loads(await reader.readexactly(length))
                if response.get("id") == request_id:
                    assert "error" not in response, response
                    return response

        async with asyncio.timeout(20):
            await send(
                "initialize",
                {
                    "processId": None,
                    "rootUri": workspace.as_uri(),
                    "capabilities": {
                        "textDocument": {"hover": {"contentFormat": ["markdown"]}},
                    },
                },
                1,
            )
            await receive(1)
            await send("initialized", {})
            await send(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": source.as_uri(),
                        "languageId": "python",
                        "version": 1,
                        "text": code,
                    }
                },
            )
            await send(
                "textDocument/hover",
                {
                    "textDocument": {"uri": source.as_uri()},
                    "position": {"line": 1, "character": 18},
                },
                2,
            )
            hover = await receive(2)

        explanation = hover["result"]["contents"]["value"]
        assert "--no-punctuation" in explanation
        assert "The last spelling wins" in explanation
        assert "Requires `Opt[bool]`" in explanation
    finally:
        if process is not None and process.returncode is None:
            process.terminate()
            await process.wait()
        await asyncio.to_thread(directory.cleanup)
