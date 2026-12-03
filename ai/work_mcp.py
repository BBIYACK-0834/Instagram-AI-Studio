import base64
import io
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import UUID

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from PIL import Image, ImageOps

MAX_DOWNLOAD = 12 * 1024 * 1024
MAX_JPEG = 4 * 1024 * 1024
server = Server("삐야기 Studio 초안함")


class TransferError(Exception):
    pass


def studio(path: str, body: dict) -> dict:
    key = os.getenv("STUDIO_WORKER_KEY", "")
    if not key:
        raise TransferError("Studio 운영자가 워커 키를 설정해야 합니다.")
    origin = os.getenv("STUDIO_BACKEND_URL", "http://backend:8080").rstrip("/")
    req = Request(origin + "/internal/work-drafts" + path, json.dumps(body).encode(), {
        "Content-Type": "application/json",
        "X-Studio-Worker": key,
    })
    try:
        with urlopen(req, timeout=20) as response:
            return json.load(response) if response.status != 204 else {}
    except HTTPError as exc:
        if exc.code == 403:
            raise TransferError("코드가 만료됐거나 이미 사용됐습니다. Studio에서 새 코드를 발급해 주세요.") from None
        raise TransferError("Studio에 저장하지 못했습니다. 응답이 끊긴 경우 초안함을 확인한 뒤 다시 보내세요.") from None
    except (URLError, OSError, ValueError):
        raise TransferError("Studio 응답을 확인할 수 없습니다. 초안함을 확인한 뒤 다시 보내세요.") from None


def check_url(value: str) -> None:
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        extra = {item.strip().lower() for item in os.getenv("STUDIO_WORK_FILE_HOSTS", "").split(",") if item.strip()}
        official = host.endswith(".oaiusercontent.com") or bool(re.fullmatch(
            r"(?:oaisdmntpr|oaisdsorpr)[a-z0-9]*\.blob\.core\.windows\.net", host))
        if (len(value) <= 8192 and url.scheme == "https" and url.port in (443, None)
                and not url.username and not url.password and not url.fragment and (official or host in extra)):
            return
    except ValueError:
        pass
    raise TransferError("허용된 ChatGPT 첨부 주소가 필요합니다. 채팅에서 이미지 파일을 다시 선택해 주세요.")


class AttachmentRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(value: str) -> bytes:
    check_url(value)
    try:
        with build_opener(AttachmentRedirects()).open(value, timeout=20) as response:
            raw = response.read(MAX_DOWNLOAD + 1)
    except (URLError, OSError, ValueError):
        raise TransferError("첨부 파일을 불러오지 못했습니다. Work에서 파일을 다시 선택해 주세요.") from None
    if not raw or len(raw) > MAX_DOWNLOAD:
        raise TransferError("이미지는 12MiB 이하여야 합니다.")
    return raw


def as_jpeg(raw: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as source:
            if source.width * source.height > 20_000_000 or getattr(source, "n_frames", 1) != 1:
                raise TransferError("정지 이미지 한 장을 선택해 주세요.")
            image = ImageOps.exif_transpose(source).convert("RGBA")
        image.thumbnail((1440, 1800), Image.Resampling.LANCZOS)
        if image.width / image.height < 4 / 5 or image.width / image.height > 1.91:
            width = max(image.width, (image.height * 4 + 4) // 5)
            height = max(image.height, (image.width * 100 + 190) // 191)
        else:
            width, height = image.size
        if width < 320 or height < 320:
            raise TransferError("가로·세로 320px 이상인 이미지를 선택해 주세요.")
        canvas = Image.new("RGB", (width, height), "white")
        canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2), image.getchannel("A"))
        buf = io.BytesIO()
        canvas.save(buf, "JPEG", quality=92, optimize=True)
        output = buf.getvalue()
        if len(output) > MAX_JPEG:
            raise TransferError("변환된 이미지가 4MiB를 초과했습니다.")
        return output
    except (OSError, ValueError, Image.DecompressionBombError):
        raise TransferError("PNG, JPEG, WebP 이미지 한 장을 선택해 주세요.") from None


@server.list_tools()
async def tools() -> list[types.Tool]:
    return [types.Tool(
        name="save_studio_image_draft",
        title="삐야기 Studio에 이미지 초안 저장",
        description="사용자가 선택한 이미지 한 장과 캡션을 Studio의 해당 계정 초안함에 저장합니다. Instagram에 게시하거나 예약하지 않습니다.",
        inputSchema={
            "type": "object",
            "properties": {
                "image": {
                    "type": "object",
                    "properties": {
                        "download_url": {"type": "string"}, "file_id": {"type": "string"},
                        "mime_type": {"type": "string"}, "file_name": {"type": "string"},
                    },
                    "required": ["download_url", "file_id"],
                    "additionalProperties": False,
                },
                "caption": {"type": "string", "minLength": 1, "maxLength": 2200},
                "title": {"type": "string", "maxLength": 150},
                "draft_code": {"type": "string", "pattern": "^[A-Za-z0-9_-]{32}$"},
            },
            "required": ["image", "caption", "draft_code"],
            "additionalProperties": False,
        },
        outputSchema={
            "type": "object",
            "properties": {"draftId": {"type": "string"}, "status": {"const": "WORK_DRAFT"}},
            "required": ["draftId", "status"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"openai/fileParams": ["image"], "securitySchemes": [{"type": "noauth"}]},
    )]


def save_image(arguments: dict) -> dict:
    code = arguments["draft_code"]
    studio("/check", {"code": code})
    jpeg = as_jpeg(download(arguments["image"]["download_url"]))
    saved = studio("", {
        "code": code, "caption": arguments["caption"], "title": arguments.get("title", ""),
        "jpeg": base64.b64encode(jpeg).decode(),
    })
    return {"draftId": str(UUID(saved["draftId"])), "status": "WORK_DRAFT"}


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    if name != "save_studio_image_draft":
        raise ValueError("Unknown tool")
    try:
        result = await anyio.to_thread.run_sync(save_image, arguments)
    except TransferError as exc:
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=str(exc))])
    return types.CallToolResult(structuredContent=result, content=[
        types.TextContent(type="text", text=f"Studio 초안함에 저장했습니다. 초안 ID {result['draftId']}.")
    ])


manager = StreamableHTTPSessionManager(app=server, json_response=True, stateless=True,
                                      max_request_body_size=32 * 1024)
