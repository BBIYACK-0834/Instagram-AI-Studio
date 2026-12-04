"""MCP client smoke test for a local Studio backend and an actual selected file.

Only the Work attachment CDN response is substituted by the selected local image.
The MCP transport, Studio authentication, draft write, and preview are real.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import subprocess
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


async def smoke(url: str, code: str, caption: str, approval: bool) -> str:
    async with (httpx.AsyncClient(trust_env=False) as http,
                streamable_http_client(url, http_client=http) as (read, write, _)):
        async with ClientSession(read, write) as session:
            await session.initialize()
            descriptor = (await session.list_tools()).tools
            assert {tool.name for tool in descriptor} == {
                "save_studio_image_draft", "prepare_studio_image_publish", "confirm_studio_image_publish",
            }
            assert descriptor[2].meta["ui"]["visibility"] == ["app"]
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
            scheduled = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            params = {"draft_code": code, "publish_at": scheduled}
            card = await session.call_tool("prepare_studio_image_publish", params)
            if not approval:
                assert card.isError, "An upload-only code must not authorize publishing"
                return draft
            assert not card.isError, card.content
            assert card.structuredContent["caption"] == caption
            assert card.structuredContent["account"] == "yagi_bbi"
            assert card.structuredContent["draftId"] == draft
            assert "approvalCode" not in card.structuredContent
            assert not any(card.meta["approvalCode"] in item.text for item in card.content)
            resource = await session.read_resource(work_mcp.APP_URI)
            widget = resource.contents[0].text
            assert resource.contents[0].mimeType == work_mcp.APP_MIME
            assert "최종 승인" in widget
            overwritten = await session.call_tool("prepare_studio_image_publish", params)
            assert (await session.call_tool("confirm_studio_image_publish", {
                "approval_code": card.meta["approvalCode"],
            })).isError, "A superseded preview must not approve a draft"
            args = {"approval_code": overwritten.meta["approvalCode"]}
            browser_test = os.getenv("STUDIO_MCP_WIDGET_TEST")
            if browser_test:
                result = await asyncio.to_thread(subprocess.run, ["node", browser_test],
                    input=json.dumps({"html": widget, "card": overwritten.model_dump(by_alias=True),
                                      "receipt": {"draftId": draft, "account": "yagi_bbi",
                                                  "publishAt": scheduled, "status": "QUEUE_PUBLISH"}}),
                    capture_output=True, text=True, check=True, timeout=25)
                widget_action = json.loads(result.stdout)
                assert widget_action["name"] == "confirm_studio_image_publish"
                assert widget_action["arguments"] == args
            receipt = await session.call_tool("confirm_studio_image_publish", args)
            assert not receipt.isError, receipt.content
            assert receipt.structuredContent["status"] == "QUEUE_PUBLISH"
            assert receipt.structuredContent["draftId"] == draft
            assert datetime.fromisoformat(receipt.structuredContent["publishAt"]) == datetime.fromisoformat(scheduled)
            assert (await session.call_tool("confirm_studio_image_publish", args)).isError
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
            print(asyncio.run(smoke(f"http://{host}:{port}/mcp", code, caption, "--approve" in sys.argv)))
        finally:
            uv.should_exit = True
            thread.join(timeout=10)
