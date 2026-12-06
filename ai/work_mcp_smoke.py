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


async def smoke(url: str, code: str, caption: str, approval: bool, carousel: bool = False) -> str:
    async with (httpx.AsyncClient(trust_env=False) as http,
                streamable_http_client(url, http_client=http) as (read, write, _)):
        async with ClientSession(read, write) as session:
            await session.initialize()
            descriptor = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert set(descriptor) >= {
                "save_studio_image_draft", "prepare_studio_image_publish", "confirm_studio_image_publish",
            }
            assert descriptor["confirm_studio_image_publish"].meta["ui"]["visibility"] == ["app"]
            assert descriptor["save_studio_image_draft"].meta["openai/fileParams"] == list(work_mcp.IMAGE_FIELDS)
            arguments = {"image": {"file_id": "work-selected-image",
                                    "download_url": "https://files.oaiusercontent.com/work-selected-image"},
                         "draft_code": code, "caption": caption}
            if carousel:
                arguments["image_2"] = {"file_id": "work-selected-image-2",
                                        "download_url": "https://files.oaiusercontent.com/work-selected-image-2"}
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
            assert len(card.meta["previews"]) == (2 if carousel else 1)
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


async def insights_smoke(url: str, code: str, old_code: str) -> str:
    async with (httpx.AsyncClient(trust_env=False) as http,
                streamable_http_client(url, http_client=http) as (read, write, _)):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listing = "list_studio_instagram_media"
            insights = "get_studio_instagram_insights"
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert tools[listing].annotations.readOnlyHint and tools[insights].annotations.readOnlyHint
            page_args = {"read_code": code, "format": "reels"}
            first = await session.call_tool(listing, page_args)
            assert not first.isError, first.content
            page = first.structuredContent
            assert page["account"] == "yagi_bbi" and page["nextCursor"] == "next-page"
            assert [item["id"] for item in page["items"]] == ["9001"]
            assert page["items"][0]["previewImageUrl"] == "https://cdn.example.com/reel.jpg"
            assert page["items"][0]["permalink"] == "https://www.instagram.com/reel/example/"
            last = await session.call_tool(listing, {**page_args, "cursor": page["nextCursor"]})
            assert not last.isError and last.structuredContent["items"][0]["id"] == "9004"
            assert last.structuredContent["nextCursor"] is None
            result = await session.call_tool(insights, {"read_code": code, "media_id": "9001"})
            assert not result.isError, result.content
            data = result.structuredContent
            assert data["fetchedAt"] and data["studioPublished"]
            assert data["currentMetrics"]["shares"] == {"value": 0, "status": "available"}
            assert data["currentMetrics"]["saved"] == {"value": None, "status": "unavailable"}
            assert data["currentMetrics"]["retention_rate"] == {"value": None, "status": "unsupported"}
            assert [snapshot["ageHours"] for snapshot in data["snapshots"]] == [24]
            assert data["snapshots"][0]["metrics"]["views"]["value"] == 17
            external = await session.call_tool(insights, {"read_code": code, "media_id": "9002"})
            assert not external.isError and not external.structuredContent["studioPublished"]
            assert external.structuredContent["snapshots"] == []
            assert (await session.call_tool(insights, {"read_code": code, "media_id": "9003"})).isError
            assert (await session.call_tool(listing, {"read_code": old_code})).isError
            assert (await session.call_tool("prepare_studio_image_publish", {"draft_code": code})).isError
            return "MCP insights and snapshots passed"


if __name__ == "__main__":
    code = sys.stdin.readline().strip()
    if "--insights" in sys.argv:
        old_code = sys.stdin.readline().strip()
    else:
        caption = sys.stdin.read()
        raw = Path(os.environ["STUDIO_WORK_TEST_IMAGE"]).read_bytes()

        def selected_download(url: str) -> bytes:
            work_mcp.check_url(url)
            assert url in ("https://files.oaiusercontent.com/work-selected-image",
                           "https://files.oaiusercontent.com/work-selected-image-2")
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
            url = f"http://{host}:{port}/mcp"
            if "--insights" in sys.argv:
                print(asyncio.run(insights_smoke(url, code, old_code)))
            else:
                carousel = "--approve-carousel" in sys.argv
                print(asyncio.run(smoke(url, code, caption, "--approve" in sys.argv or carousel, carousel)))
        finally:
            uv.should_exit = True
            thread.join(timeout=10)
