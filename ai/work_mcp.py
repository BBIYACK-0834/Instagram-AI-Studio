import base64
import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import UUID

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

MAX_DOWNLOAD = 12 * 1024 * 1024
MAX_DIRECT_UPLOAD = 20 * 1024 * 1024
MAX_JPEG = 4 * 1024 * 1024
IMAGE_FIELDS = ("image", *(f"image_{page}" for page in range(2, 11)))
ATTACHMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "download_url": {"type": "string"}, "file_id": {"type": "string"},
        "mime_type": {"type": "string"}, "file_name": {"type": "string"},
    },
    "required": ["download_url", "file_id"],
    "additionalProperties": False,
}
WORK_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "AVIF", "HEIF", "GIF", "BMP", "TIFF")
APP_URI = "ui://studio/work-publish.html"
APP_MIME = "text/html;profile=mcp-app"
register_heif_opener(thumbnails=False, depth_images=False)
server = Server("삐야기 Studio 초안함")


class TransferError(Exception):
    pass


class DraftImageError(TransferError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def studio(path: str, body: dict) -> dict:
    key = os.getenv("STUDIO_WORKER_KEY", "")
    if not key:
        raise TransferError("Studio 운영자가 워커 키를 설정해야 합니다.")
    origin = os.getenv("STUDIO_BACKEND_URL", "http://backend:8080").rstrip("/")
    req = Request(origin + "/internal/work-drafts" + path, json.dumps(body).encode(), {
        "Content-Type": "application/json",
        "X-Studio-Worker": key,
    })
    reading = path in ("/media-list", "/media-insights")
    try:
        with urlopen(req, timeout=20) as response:
            return json.load(response) if response.status != 204 else {}
    except HTTPError as exc:
        try:
            error_code = json.load(exc).get("error")
        except (ValueError, OSError):
            error_code = None
        errors = {
            "work_publish_grant_invalid": "승인 권한이 있는 유효한 코드가 필요합니다. 게시가 이미 승인됐는지 확인해 주세요.",
            "publishing_disabled": "Studio의 실제 게시 기능이 꺼져 있습니다.",
            "invalid_run_state": "이미 예약됐거나 취소된 초안입니다.",
            "invalid_publish_time": "지금부터 90일 이내의 미래 시간을 지정해 주세요.",
            "invalid_work_read_code": "조회 코드가 만료됐거나 해제됐습니다. Studio의 성과·피드백에서 새 코드를 발급해 주세요.",
            "instagram_permission_missing": "Meta에서 승인한 인사이트 권한을 확인해 주세요.",
            "instagram_reconnect_required": "Studio에서 Instagram 계정을 다시 연결해 주세요.",
            "instagram_rate_limited": "Instagram API 요청 한도에 도달했습니다. 잠시 후 다시 조회해 주세요.",
            "media_not_owned": "연결된 Instagram 계정의 콘텐츠만 조회할 수 있습니다.",
            "media_type_unsupported": "이 콘텐츠 유형은 Instagram 인사이트 조회를 지원하지 않습니다.",
        }
        if error_code in errors:
            raise TransferError(errors[error_code]) from None
        if reading:
            raise TransferError("Studio에서 게시물이나 성과를 조회할 수 없습니다. 사이트에서 계정 연결 상태를 확인해 주세요.") from None
        if exc.code == 403:
            raise TransferError("코드가 만료됐거나 이미 사용됐습니다. Studio에서 새 코드를 발급해 주세요.") from None
        raise TransferError("Studio에 저장하지 못했습니다. 응답이 끊긴 경우 초안함을 확인한 뒤 다시 보내세요.") from None
    except (URLError, OSError, ValueError):
        if reading:
            raise TransferError("Studio 조회 응답을 받지 못했습니다. 잠시 후 다시 조회해 주세요.") from None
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
        with Image.open(io.BytesIO(raw), formats=WORK_IMAGE_FORMATS) as source:
            if source.width * source.height > 20_000_000:
                raise DraftImageError("work_image_too_many_pixels", "2,000만 픽셀 이하의 이미지를 선택해 주세요.")
            if getattr(source, "is_animated", False):
                raise DraftImageError("work_image_multiple_frames", "프레임이나 페이지가 하나인 정지 이미지를 선택해 주세요.")
            image = ImageOps.exif_transpose(source).convert("RGBA")
        image.thumbnail((1440, 1800), Image.Resampling.LANCZOS)
        if image.width / image.height < 4 / 5 or image.width / image.height > 1.91:
            width = max(image.width, (image.height * 4 + 4) // 5)
            height = max(image.height, (image.width * 100 + 190) // 191)
        else:
            width, height = image.size
        if width < 320 or height < 320:
            raise DraftImageError("work_image_too_small", "가로·세로 320px 이상인 이미지를 선택해 주세요.")
        canvas = Image.new("RGB", (width, height), "white")
        canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2), image.getchannel("A"))
        buf = io.BytesIO()
        canvas.save(buf, "JPEG", quality=92, optimize=True)
        output = buf.getvalue()
        if len(output) > MAX_JPEG:
            raise DraftImageError("work_image_jpeg_too_large", "변환된 이미지가 4MiB를 초과했습니다.")
        return output
    except Image.DecompressionBombError:
        raise DraftImageError("work_image_too_many_pixels", "2,000만 픽셀 이하의 이미지를 선택해 주세요.") from None
    except (OSError, ValueError, EOFError, SyntaxError):
        raise DraftImageError("invalid_work_image",
                              "이미지를 읽을 수 없습니다. JPG, PNG, WebP, AVIF, HEIC/HEIF, GIF, BMP, TIFF 파일을 확인해 주세요.") from None


@server.list_tools()
async def tools() -> list[types.Tool]:
    return [types.Tool(
        name="save_studio_image_draft",
        title="삐야기 Studio에 이미지 초안 저장",
        description=("사용자가 선택한 이미지 1~10장과 캡션을 Studio 초안함에 저장합니다. "
                     "첫 장은 image, 이후 이미지는 image_2부터 원하는 게시 순서대로 전달합니다. "
                     "여러 장은 캐러셀 초안 한 건이 되며, 저장 시에는 게시하거나 예약하지 않습니다."),
        inputSchema={
            "type": "object",
            "properties": {
                **{field: dict(ATTACHMENT_SCHEMA, description=f"게시 순서 {page}번째 사용자 첨부 이미지")
                   for page, field in enumerate(IMAGE_FIELDS, start=1)},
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
        _meta={"openai/fileParams": list(IMAGE_FIELDS), "securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="prepare_studio_image_publish",
        title="Instagram 게시 승인 카드 열기",
        description=(
            "게시 승인용 코드가 부여된 이미지 초안의 계정·이미지·캡션과 시간을 보여 줍니다. "
            "지금 게시를 사용자가 명시한 경우에만 publish_at을 생략하고, 그 외에는 타임존이 붙은 예약 시각을 지정합니다. "
            "이 도구는 게시를 예약하지 않습니다. 사용자에게 카드의 최종 승인 버튼을 안내하세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {"draft_code": {"type": "string", "pattern": "^[A-Za-z0-9_-]{32}$"},
                           "publish_at": {"type": "string", "maxLength": 45}},
            "required": ["draft_code"], "additionalProperties": False,
        },
        outputSchema=object_schema({"draftId": "string", "account": "string", "caption": "string",
                                    "publishAt": ["null", "string"], "publishingEnabled": "boolean"}),
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False),
        _meta={"ui": {"resourceUri": APP_URI}, "openai/outputTemplate": APP_URI,
               "securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="confirm_studio_image_publish",
        title="사용자가 확인한 Instagram 게시 등록",
        description="게시 승인 카드에서 사용자가 최종 승인 버튼을 눌렀을 때만 실행됩니다.",
        inputSchema={
            "type": "object", "properties": {"approval_code": {"type": "string", "pattern": "^[A-Za-z0-9_-]{32}$"}},
            "required": ["approval_code"], "additionalProperties": False,
        },
        outputSchema=object_schema({"draftId": "string", "account": "string", "publishAt": "string", "status": "string"}),
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
        _meta={"ui": {"visibility": ["app"]}, "openai/visibility": "private", "openai/widgetAccessible": True,
               "securitySchemes": [{"type": "noauth"}]},
    ), read_tool(
        "list_studio_instagram_media", "Instagram 게시물·릴스 목록 조회",
        "Studio에 연결된 계정의 기존 게시물·릴스를 조회합니다. ID, 캡션, 게시일, Instagram 원본과 "
        "이미지 미리보기 링크를 반환합니다. format은 페이지 안에서 필터링합니다. "
        "빈 페이지여도 nextCursor가 있으면 다음 페이지를 조회할 수 있습니다.",
        {"format": {"enum": ["all", "feed", "reels"]}, "cursor": {"type": "string", "maxLength": 2048}},
    ), read_tool(
        "get_studio_instagram_insights", "Instagram 게시물 성과 조회",
        "목록에서 반환된 Instagram 게시물 ID의 현재 성과와 Studio가 실제 저장한 1시간·24시간·72시간·7일 "
        "성과 기록을 조회합니다. unavailable은 값 없음, unsupported는 미지원입니다. "
        "이전 시점의 누락된 기록이나 숫자를 추정하지 마세요. 평균 시청 시간은 밀리초 단위입니다.",
        {"media_id": {"type": "string", "pattern": "^[0-9]{1,40}$"}}, required=("media_id",),
    )]


def read_tool(name: str, title: str, description: str, fields: dict, required: tuple = ()) -> types.Tool:
    return types.Tool(
        name=name, title=title, description=description,
        inputSchema={"type": "object", "properties": {
            "read_code": {"type": "string", "pattern": "^wir_[A-Za-z0-9_-]{32}$"},
            **fields,
        }, "required": ["read_code", *required], "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    )


def object_schema(fields: dict) -> dict:
    return {"type": "object", "properties": {key: {"type": value} for key, value in fields.items()},
            "required": list(fields), "additionalProperties": False}


@server.list_resources()
async def resources() -> list[types.Resource]:
    return [types.Resource(uri=APP_URI, name="게시 승인 카드", mimeType=APP_MIME)]


@server.read_resource()
async def read_resource(uri):
    if str(uri) != APP_URI:
        raise ValueError("Unknown resource")
    return [ReadResourceContents(
        content=Path(__file__).with_name("work_publish.html").read_text(encoding="utf-8"),
        mime_type=APP_MIME, meta={"ui": {"prefersBorder": True}},
    )]


def prepare_publish(arguments: dict) -> types.CallToolResult:
    data = studio("/prepare-publish", {"code": arguments["draft_code"], "publishAt": arguments.get("publish_at", "")})
    metadata = {"approvalCode": data.pop("approvalCode")}
    metadata["previews"] = []
    for jpeg in data.pop("jpegs"):
        with Image.open(io.BytesIO(base64.b64decode(jpeg))) as preview:
            preview.thumbnail((360, 360))
            buffer = io.BytesIO()
            preview.save(buffer, "JPEG", quality=84)
            metadata["previews"].append(base64.b64encode(buffer.getvalue()).decode())
    return types.CallToolResult(structuredContent=data, _meta=metadata, content=[
        types.TextContent(type="text", text="게시 내용을 보여 주는 승인 카드입니다. 최종 승인 버튼을 눌러야 등록됩니다.")
    ])


def encode_attachment(url: str) -> str:
    return base64.b64encode(as_jpeg(download(url))).decode()


def save_image(arguments: dict) -> dict:
    code = arguments["draft_code"]
    studio("/check", {"code": code})
    urls = [arguments[field]["download_url"] for field in IMAGE_FIELDS if field in arguments]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jpegs = list(pool.map(encode_attachment, urls))
    saved = studio("", {
        "code": code, "caption": arguments["caption"], "title": arguments.get("title", ""), "jpegs": jpegs,
    })
    return {"draftId": str(UUID(saved["draftId"])), "status": "WORK_DRAFT"}


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    try:
        if name == "list_studio_instagram_media":
            page = await anyio.to_thread.run_sync(studio, "/media-list", {
                "code": arguments["read_code"], "cursor": arguments.get("cursor"), "format": arguments.get("format", "all"),
            })
            return types.CallToolResult(structuredContent=page, content=[
                types.TextContent(type="text", text=f"이 페이지에서 게시물·릴스 {len(page['items'])}건을 조회했습니다.")
            ])
        if name == "get_studio_instagram_insights":
            report = await anyio.to_thread.run_sync(studio, "/media-insights", {
                "code": arguments["read_code"], "mediaId": arguments["media_id"],
            })
            return types.CallToolResult(structuredContent=report, content=[
                types.TextContent(type="text", text="현재 인사이트 응답과 Studio에 저장된 성과 기록입니다.")
            ])
        if name == "prepare_studio_image_publish":
            return await anyio.to_thread.run_sync(prepare_publish, arguments)
        if name == "confirm_studio_image_publish":
            receipt = await anyio.to_thread.run_sync(studio, "/confirm-publish",
                                                      {"approvalCode": arguments["approval_code"]})
            return types.CallToolResult(structuredContent=receipt, content=[
                types.TextContent(type="text", text="게시 대기열에 등록했습니다. Studio에서 실제 게시 결과를 확인할 수 있습니다.")
            ])
        if name != "save_studio_image_draft":
            raise ValueError("Unknown tool")
        result = await anyio.to_thread.run_sync(save_image, arguments)
    except TransferError as exc:
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=str(exc))])
    return types.CallToolResult(structuredContent=result, content=[
        types.TextContent(type="text", text=f"Studio 초안함에 저장했습니다. 초안 ID {result['draftId']}.")
    ])


manager = StreamableHTTPSessionManager(app=server, json_response=True, stateless=True,
                                      max_request_body_size=96 * 1024)
