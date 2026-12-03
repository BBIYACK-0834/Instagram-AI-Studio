"""MCP client smoke test for a local Studio backend and an actual selected file.

Only the Work attachment CDN response is substituted by the selected local image.
The MCP transport, Studio authentication, draft write, and preview are real.
"""
import asyncio
import os
import socket
import sys
import threading
from pathlib import Path
from uuid import UUID

import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import main
import work_mcp


async def smoke(url: str, code: str, caption: str) -> str:
    async with (httpx.AsyncClient(trust_env=False) as http,
                streamable_http_client(url, http_client=http) as (read, write, _)):
        async with ClientSession(read, write) as session:
            await session.initialize()
            descriptor = (await session.list_tools()).tools
            assert [tool.name for tool in descriptor] == ["save_studio_image_draft"]
            assert descriptor[0].meta["openai/fileParams"] == ["image"]
            arguments = {"image": {"file_id": "work-selected-image",
                                    "download_url": "https://files.oaiusercontent.com/work-selected-image"},
                         "draft_code": code, "caption": caption}
            saved = await session.call_tool("save_studio_image_draft", arguments)
            assert not saved.isError, saved.content
            assert saved.structuredContent["status"] == "WORK_DRAFT"
            draft = str(UUID(saved.structuredContent["draftId"]))
            reused = await session.call_tool("save_studio_image_draft", arguments)
            assert reused.isError, "The code must not create a second draft"
            return draft


if __name__ == "__main__":
    file = Path(os.environ["STUDIO_WORK_TEST_IMAGE"])
    code = sys.stdin.readline().strip()
    caption = sys.stdin.read()
    raw = file.read_bytes()
    real_validate = work_mcp.check_url

    def selected_download(url: str) -> bytes:
        real_validate(url)
        assert url == "https://files.oaiusercontent.com/work-selected-image"
        return raw

    work_mcp.download = selected_download
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        uv = uvicorn.Server(uvicorn.Config(main.app, log_level="error", access_log=False))
        thread = threading.Thread(target=uv.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        import time
        for _ in range(100):
            if uv.started:
                break
            time.sleep(.05)
        try:
            print(asyncio.run(smoke(f"http://{host}:{port}/mcp", code, caption)))
        finally:
            uv.should_exit = True
            thread.join(timeout=10)
