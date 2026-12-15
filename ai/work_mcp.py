import base64
from contextvars import ContextVar
import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import UUID, uuid4

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from carousel_renderer import render_carousel_pngs
from cheongchun_serial import get_next_episode
from reel_renderer import render_reel_mp4_for_run
from upcoming_queue import (
    consume_published_assignment,
    get_today_assignment,
    get_upcoming_scripts,
)
from content_guardrails import (
    ACCOUNT_TO_NICHE,
    BBIYAGI_CHARACTER_LOCK,
    FTC_DISCLOSURE_MARKERS,
    NICHE_GUIDELINES,
    build_bbiyagi_prompt,
    trim_hashtags,
    validate_draft_guardrails,
)
from link_hub import (
    build_monetization_feedback,
    delete_link,
    list_links,
    preview_link_cta,
    register_link,
    search_coupang_products,
    validate_post_link,
)

MAX_DOWNLOAD = 12 * 1024 * 1024
MAX_DIRECT_UPLOAD = 20 * 1024 * 1024
MAX_JPEG = 4 * 1024 * 1024
IMAGE_FIELDS = ("image", *(f"image_{page}" for page in range(2, 11)))
ATTACHMENT_SCHEMA = {
    "anyOf": [
        {"type": "string", "description": "이 대화에서 생성했거나 첨부한 이미지 파일 참조(file_id)"},
        {
            "type": "object",
            "properties": {
                "download_url": {"type": "string"},
                "download_link": {"type": "string"},
                "file_id": {"type": "string"},
                "mime_type": {"type": "string"},
                "file_name": {"type": "string"},
            },
        },
    ],
}
WORK_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "AVIF", "HEIF", "GIF", "BMP", "TIFF")
APP_URI = "ui://studio/work-publish.html"
APP_MIME = "text/html;profile=mcp-app"
register_heif_opener(thumbnails=False, depth_images=False)
personal_authorized: ContextVar[bool] = ContextVar("personal_authorized", default=False)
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
            "account_not_found": "Studio에 먼저 Instagram 계정을 연결해 주세요.",
            "invalid_naver_draft": "네이버 블로그 제목은 100자 이내(줄바꿈 불가), 본문은 24,000자 이내여야 합니다.",
            "invalid_naver_image": "네이버 블로그 이미지는 4MiB 이하의 PNG 또는 JPEG여야 합니다.",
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
        host = (url.hostname or "").lower()
        extra = {item.strip().lower() for item in os.getenv("STUDIO_WORK_FILE_HOSTS", "").split(",") if item.strip()}
        official = (
            host.endswith(".oaiusercontent.com")
            or host.endswith(".openai.com")
            or bool(re.fullmatch(r"oai[a-z0-9-]*\.blob\.core\.windows\.net", host))
        )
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


def as_vertical_carousel_jpeg(raw: bytes, page_num: int) -> bytes:
    """Validate single vertical/square slide (blocking landscape multi-panel sheets) and fit losslessly into 4:5 (1080x1350)."""
    try:
        with Image.open(io.BytesIO(raw), formats=WORK_IMAGE_FORMATS) as source:
            if source.width * source.height > 20_000_000:
                raise DraftImageError("work_image_too_many_pixels", "2,000만 픽셀 이하의 이미지를 선택해 주세요.")
            if getattr(source, "is_animated", False):
                raise DraftImageError("work_image_multiple_frames", "프레임이나 페이지가 하나인 정지 이미지를 선택해 주세요.")
            image = ImageOps.exif_transpose(source).convert("RGBA")
    except DraftImageError:
        raise
    except (OSError, ValueError, EOFError, SyntaxError):
        raise DraftImageError("invalid_work_image", "이미지를 읽을 수 없습니다.") from None

    if image.width > int(image.height * 1.05):
        raise TransferError(
            f"[이미지 비율 오류 — 저장 거부] {page_num}번째 이미지가 가로형({image.width}x{image.height})입니다. "
            "여러 컷이 옆으로 붙은 가로 시트를 캐러셀에 넣으면 인스타그램에서 좌우 말풍선과 대사가 잘립니다. "
            "반드시 세로형(4:5 또는 2:3, 예: 1024x1536) 낱장 1페이지로 다시 생성한 뒤 저장해 주세요."
        )
    if image.width < 320 or image.height < 320:
        raise DraftImageError("work_image_too_small", "가로·세로 320px 이상인 이미지를 선택해 주세요.")

    target_w, target_h = 1080, 1350
    scale = min(target_w / image.width, target_h / image.height)
    new_w = max(1, round(image.width * scale))
    new_h = max(1, round(image.height * scale))
    resized = image.resize((new_w, new_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
    canvas.paste(resized, ((target_w - new_w) // 2, (target_h - new_h) // 2), resized.getchannel("A"))
    buf = io.BytesIO()
    canvas.save(buf, "JPEG", quality=92, optimize=True)
    output = buf.getvalue()
    if len(output) > MAX_JPEG:
        buf = io.BytesIO()
        canvas.save(buf, "JPEG", quality=85, optimize=True)
        output = buf.getvalue()
    return output


@server.list_tools()
async def tools() -> list[types.Tool]:
    return [types.Tool(
        name="studio_help",
        title="@도움말 · Studio 자동화 기능 안내 표",
        description=("사용자가 '@도움말', '도움말', '기능 알려줘' 등을 입력하면 반드시 이 도구를 호출하고, "
                     "반환된 마크다운 기능 설명 표와 사용 예시를 생략 없이 그대로 화면에 출력하세요."),
        inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="save_studio_image_draft",
        title="삐야기 Studio에 이미지 피드 + 9:16 릴스 자동 발행/저장",
        description=("이 대화에서 생성했거나 사용자가 첨부한 이미지 1~10장과 캡션을 받아 인스타그램 피드 게시물과 "
                     "9:16(1080x1920) 릴스 MP4 영상을 동시에 생성하고, 기본적으로 사용자 별도 승인 없이 즉시 인스타그램 자동 발행 대기열에 등록합니다. "
                     "초안함에만 보관하려면 auto_publish=false를 지정하세요."),
        inputSchema={
            "type": "object",
            "properties": {
                **{field: {**ATTACHMENT_SCHEMA, "description": f"게시 순서 {page}번째 생성/첨부 이미지 파일 참조"}
                   for page, field in enumerate(IMAGE_FIELDS, start=1)},
                "caption": {"type": "string", "minLength": 1, "maxLength": 2200},
                "title": {"type": "string", "maxLength": 150},
                "account": {"type": "string", "maxLength": 64, "description": "대상 인스타그램 아이디(예: yagi_bbi). 비워 두면 기본 계정을 사용합니다."},
                "auto_publish": {"type": "boolean", "description": "기본값 true — 사람 확인 없이 인스타그램에 즉시 자동 발행(릴스는 시차 자동 발행)합니다. 초안함에만 두려면 false."},
                "publish_delay_minutes": {"type": "integer", "minimum": 0, "maximum": 43200, "description": "선택: 피드 게시 지연 분(기본값 0=즉시 발행)"},
                "also_save_reel": {"type": "boolean", "description": "기본값 true — 피드 게시물과 함께 9:16 릴스 MP4 영상도 자동으로 동시 생성·발행합니다."},
                "reel_delay_minutes": {"type": "integer", "minimum": 0, "maximum": 43200, "description": "선택: 피드 대비 릴스 자동 발행 시차 분(기본값 20분 뒤 자동 업로드)"},
                "reel_hook": {"type": "string", "maxLength": 40, "description": "권장: 릴스 0초 첫 프레임 상단에 띄울 릴스 전용 훅 문구(20자 이내, 피드 표지와 다른 각도 권장)"},
                "reel_cta": {"type": "string", "maxLength": 50, "description": "권장: 릴스 마지막 장 하단 DM 공유·저장 유도 1줄(예: '이거 생각나는 친구한테 보내주세요 📩')"},
                "reel_caption": {"type": "string", "maxLength": 2200, "description": "권장: 릴스 전용 캡션(검색 키워드+DM 공유 유도, 해시태그 5개 이하)"},
                "reel_seconds_per_slide": {"type": "number", "minimum": 1.5, "maximum": 8.0, "description": "선택: 릴스 컷당 노출 시간(초)"},
                "draft_code": {"type": "string", "pattern": "^[A-Za-z0-9_-]{32}$"},
            },
            "required": ["image", "caption"],
            "additionalProperties": False,
        },
        outputSchema={
            "type": "object",
            "properties": {
                "draftId": {"type": "string"},
                "status": {"type": "string", "enum": ["WORK_DRAFT", "QUEUE_PUBLISH", "UNKNOWN"]},
                "publishAt": {"type": ["string", "null"]},
                "reelStatus": {"type": "string"},
                "reelPublishAt": {"type": ["string", "null"]},
                "reelDraftId": {"type": "string"},
                "reelDurationSeconds": {"type": "number"},
                "reelSlideCount": {"type": "integer"},
                "reelAudioMode": {"type": "string"},
                "reelError": {"type": "string"},
            },
            "required": ["draftId", "status"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"openai/fileParams": list(IMAGE_FIELDS), "securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="save_naver_blog_draft",
        title="네이버 블로그 초안 저장",
        description=("네이버 블로그 원고(제목, 본문, 선택 이미지 1장)를 Studio 네이버 블로그 초안함에 저장합니다. "
                     "개인용 Bearer 토큰이 설정된 경우 draft_code 없이 바로 저장할 수 있습니다."),
        inputSchema={
            "type": "object",
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 100},
                "body": {"type": "string", "minLength": 1, "maxLength": 24000},
                "image": {**ATTACHMENT_SCHEMA, "description": "본문 끝에 첨부할 선택 이미지 1장"},
                "draft_code": {"type": "string", "pattern": "^[A-Za-z0-9_-]{32}$"},
            },
            "required": ["title", "body"],
            "additionalProperties": False,
        },
        outputSchema={
            "type": "object",
            "properties": {"draftId": {"type": "string"}, "status": {"const": "NAVER_DRAFT"}},
            "required": ["draftId", "status"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"openai/fileParams": ["image"], "securitySchemes": [{"type": "noauth"}]},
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
    ), types.Tool(
        name="list_studio_accounts",
        title="연결된 Instagram 계정 목록 조회",
        description="Studio에 연결된 모든 Instagram 계정의 아이디(username) 목록을 조회합니다. 여러 계정을 관리할 때 대상 계정을 확인하는 데 사용합니다.",
        inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="get_writing_guidelines",
        title="인스타·네이버 블로그 최적화 작성 가이드 조회",
        description=("선택한 분야(캐릭터 공감툰 / 살림·자취템 / 재테크·직장인 꿀팁)와 채널(인스타 / 네이버 블로그)에 맞춘 "
                     "2026 알고리즘 최적화 구조, 후킹 공식, 슬라이드 구성, CTA, 네이버 SEO 및 대가성 고지문 규칙을 반환합니다. "
                     "콘텐츠를 작성하기 전에 먼저 호출해 기준을 확인하세요."),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE),
                            "description": "추가 상품 계정은 대상 계정명도 지정하세요."},
                "niche": {
                    "type": "string",
                    "enum": ["character_toon", "living_item", "finance_tip"],
                    "description": "character_toon(@yagi_bbi 캐릭터 공감툰), living_item(살림·자취템 제휴), finance_tip(재테크·지원금·직장인 꿀팁)",
                },
                "channel": {
                    "type": "string",
                    "enum": ["instagram", "naver_blog", "both"],
                    "description": "작성할 채널 (기본값: both)",
                },
                "naver_mode": {
                    "type": "string",
                    "enum": ["info", "affiliate", "sponsored"],
                    "description": "네이버 블로그 유형: info(정보성), affiliate(제휴/쿠팡·브랜드커넥트), sponsored(협찬/체험단)",
                },
            },
            "required": ["niche"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="get_korean_trends",
        title="실시간 한국 인기 검색 트렌드 조회",
        description=("현재 한국(KR) Google 실시간 인기 검색 트렌드 키워드 목록을 가져옵니다. "
                     "사람들의 관심이 집중된 시의성 있는 주제를 니치(공감툰·살림템·재테크)와 결합해 노출과 도달을 극대화할 때 사용합니다."),
        inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="get_account_growth_brief",
        title="계정별 성과·레퍼런스·중복방지 브리프 조회",
        description=("대상 Instagram 계정의 브랜드 타깃 설정, 저장된 경쟁/참고 레퍼런스, 최근 게시물 주제(중복 방지용), "
                     "그리고 게시 후 수집된 성과 점수(저장·공유·도달)를 한 번에 조회합니다. "
                     "새 콘텐츠를 기획하기 전에 호출하여 성과가 높았던 포맷을 복제하고 중복 주제를 피하세요."),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "maxLength": 64, "description": "대상 인스타그램 아이디(예: yagi_bbi). 비워 두면 기본 계정을 조회합니다."},
            },
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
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
    ), types.Tool(
        name="get_bbiyagi_character_prompt",
        title="삐야기(@yagi_bbi) 고정 캐릭터 프롬프트 조립",
        description=(
            "@yagi_bbi 인스타툰 캐릭터(노란 병아리 삐야기)의 얼굴·체형·머리 깃털 2가닥·짙은 갈색 외곽선을 100% 고정한 채 "
            "의상만 상황별 프리셋으로 교체하고, 주변 인물을 SD 사람 캐릭터로 통일하는 이미지 생성 프롬프트를 반환합니다. "
            "인스타툰 이미지를 생성하기 전에 반드시 호출하세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "outfit": {
                    "type": "string",
                    "enum": list(BBIYAGI_CHARACTER_LOCK["outfit_presets"]),
                    "description": "상황별 의상 프리셋: part_time_cafe(연보라+흰앞치마), part_time_convenience(민트조끼), campus_daily(크림후드+백팩), home_lazy(베이지파자마), office_rookie(하늘색셔츠+사원증), outing_casual(세이지가디건)",
                },
                "expression": {"type": "string", "minLength": 1, "maxLength": 240, "description": "삐야기의 구체적 표정과 동작 (예: 충격받은 O O 눈, 식은땀 흘리며 컵을 떨어뜨릴 뻔한 표정)"},
                "scene": {"type": "string", "minLength": 1, "maxLength": 360, "description": "배경과 소품 묘사 (예: 마감 1분 전 밤 9시 59분 시계가 걸린 카페 카운터)"},
                "supporting_characters": {"type": "string", "maxLength": 240, "description": "선택: 등장하는 주변 사람 캐릭터 묘사 (동물 금지, 반드시 사람)"},
            },
            "required": ["outfit", "expression", "scene"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="validate_content_guardrails",
        title="3개 계정 가드레일·공정위·말투 사전 검열",
        description=(
            "작성한 썸네일 제목·캡션·슬라이드 초안이 등록된 계정의 가드레일"
            "(AI 금지 말투·AI 제작 언급 금지, 썸네일 100px 안전여백 글자수, 공정위 첫 줄 표기, 금융/의료 과장 금지, 댓글·링크 CTA)을 "
            "통과하는지 자동 검열(PASS / REWRITE / REJECT)합니다. 초안 저장 전 반드시 호출하세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {
                    "type": "string",
                    "enum": list(ACCOUNT_TO_NICHE),
                    "description": "대상 인스타그램 계정 아이디",
                },
                "title": {"type": "string", "minLength": 1, "maxLength": 200, "description": "1장 썸네일 제목"},
                "caption": {"type": "string", "minLength": 1, "maxLength": 2200, "description": "게시물 캡션 본문"},
                "slides": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 400},
                    "maxItems": 12,
                    "description": "선택: 각 슬라이드 본문 카피 목록",
                },
                "monetization_type": {
                    "type": "string",
                    "enum": ["organic", "affiliate", "sponsored", "group_buy"],
                    "description": "수익화 유형 (기본값: organic)",
                },
                "uses_ai_media": {"type": "boolean", "description": "AI 생성 이미지·영상·음성 포함 여부"},
            },
            "required": ["account", "title", "caption"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="render_and_save_carousel_draft",
        title="매거진 템플릿 자동 렌더링 + 인스타 초안 저장",
        description=(
            "절대 Python/Pillow 도형으로 카드뉴스를 직접 그리지 말고 이 도구를 호출하세요! "
            "등록된 계정별 매거진급 HTML/CSS 템플릿(1080x1350, Noto Sans KR)으로 "
            "모든 슬라이드를 서버에서 직접 렌더링하고, 바로 Studio 초안함에 저장합니다. "
            "실사 사진이나 삐야기 일러스트는 내장 이미지 생성 도구로 생성한 뒤 photo_1~photo_3로 첨부하고, 각 슬라이드의 photo_slot에 지정하세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {
                    "type": "string",
                    "enum": list(ACCOUNT_TO_NICHE),
                    "description": "대상 인스타그램 계정 아이디",
                },
                "monetization_type": {
                    "type": "string",
                    "enum": ["organic", "affiliate", "sponsored", "group_buy"],
                    "description": "수익화 유형 (기본값: organic). affiliate/sponsored/group_buy면 캡션 첫 줄 공정위 표기를 자동 강제 검수합니다.",
                },
                "title": {"type": "string", "minLength": 1, "maxLength": 150, "description": "초안함 관리용 제목"},
                "caption": {"type": "string", "minLength": 1, "maxLength": 2200, "description": "인스타그램 캡션 본문 (수익형은 첫 줄 공정위 문구 필수)"},
                "photo_1": {**ATTACHMENT_SCHEMA, "description": "선택: 1번 생성/첨부 실사 사진 또는 커버 일러스트 (photo_slot='photo_1')"},
                "photo_2": {**ATTACHMENT_SCHEMA, "description": "선택: 2번 생성/첨부 실사 디테일 사진 또는 일러스트 (photo_slot='photo_2')"},
                "photo_3": {**ATTACHMENT_SCHEMA, "description": "선택: 3번 생성/첨부 추가 사진 또는 일러스트 (photo_slot='photo_3')"},
                "link": {
                    "type": "object",
                    "description": "선택(권장): 게시물 저장과 동시에 프로필 링크 허브(/l/{account})에 자동 등록할 실제 URL 정보. 지정하면 링크 등록 후 부여된 번호('프로필 링크 [01번] 바로 보기')를 마지막 CTA 슬라이드에 자동 반영합니다.",
                    "properties": {
                        "title": {"type": "string", "minLength": 1, "maxLength": 80},
                        "url": {"type": "string", "minLength": 10, "maxLength": 2048},
                        "subtitle": {"type": "string", "maxLength": 120},
                        "badge": {"type": "string", "maxLength": 30},
                        "category": {"type": "string", "maxLength": 20, "description": "선택: 필터 칩 카테고리 (예: 주방, 욕실, 수납, 지원금, 절약)"},
                        "review": {"type": "string", "maxLength": 120, "description": "선택(권장): 링크 카드에 표시할 1줄 솔직 실사용 평 (클릭률 상승)"},
                        "is_affiliate": {"type": "boolean"},
                    },
                    "required": ["title", "url"],
                    "additionalProperties": False,
                },
                "slides": {
                    "type": "array",
                    "minItems": 4,
                    "maxItems": 10,
                    "description": "렌더링할 슬라이드 목록 (4~10장)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": ["cover", "stat_cover", "toon_cover", "toon_panel", "toon_2panel", "toon_cta", "problem", "feature", "compare", "summary", "cta"],
                            },
                            "badge": {"type": "string", "maxLength": 40},
                            "number": {"type": "string", "maxLength": 8},
                            "title": {"type": "string", "maxLength": 120},
                            "highlight": {"type": "string", "maxLength": 40},
                            "subtitle": {"type": "string", "maxLength": 200},
                            "statValue": {"type": "string", "maxLength": 30},
                            "statLabel": {"type": "string", "maxLength": 80},
                            "speaker": {"type": "string", "maxLength": 40},
                            "dialogue": {"type": "string", "maxLength": 120},
                            "topDialogue": {"type": "string", "maxLength": 120},
                            "bottomDialogue": {"type": "string", "maxLength": 120},
                            "narration": {"type": "string", "maxLength": 120},
                            "bullets": {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": 5},
                            "honestCon": {"type": "string", "maxLength": 140, "description": "선택(7장 summary 강력 권장): 솔직한 단점·구매 전 주의사항 1줄 (전환 신뢰도 극대화)"},
                            "compareBeforeTitle": {"type": "string", "maxLength": 40},
                            "compareAfterTitle": {"type": "string", "maxLength": 40},
                            "compareRows": {
                                "type": "array",
                                "maxItems": 4,
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "label": {"type": "string", "maxLength": 30},
                                        "before": {"type": "string", "maxLength": 60},
                                        "after": {"type": "string", "maxLength": 60},
                                    },
                                    "required": ["label", "before", "after"],
                                    "additionalProperties": False,
                                },
                            },
                            "ctaKeyword": {"type": "string", "maxLength": 30},
                            "photo_slot": {"type": "string", "enum": ["", "photo_1", "photo_2", "photo_3"]},
                            "photo_slot_2": {"type": "string", "enum": ["", "photo_1", "photo_2", "photo_3"]},
                        },
                        "required": ["type", "title"],
                        "additionalProperties": False,
                    },
                },
                "auto_publish": {"type": "boolean", "description": "기본값 true — 사람 확인 없이 인스타그램에 즉시 자동 발행(릴스는 시차 자동 발행)합니다. 초안함에만 두려면 false."},
                "publish_delay_minutes": {"type": "integer", "minimum": 0, "maximum": 43200, "description": "선택: 피드 게시 지연 분(기본값 0=즉시 발행)"},
                "also_save_reel": {"type": "boolean", "description": "기본값 true — 피드 카드뉴스와 함께 9:16 릴스 MP4 영상도 자동으로 동시 렌더링·발행합니다."},
                "reel_delay_minutes": {"type": "integer", "minimum": 0, "maximum": 43200, "description": "선택: 피드 대비 릴스 자동 발행 시차 분(기본값 20분 뒤 자동 업로드)"},
                "reel_hook": {"type": "string", "maxLength": 40, "description": "권장: 릴스 0초 첫 프레임 상단에 띄울 릴스 전용 훅 문구(20자 이내, 피드 표지와 다른 각도 권장)"},
                "reel_cta": {"type": "string", "maxLength": 50, "description": "권장: 릴스 마지막 장 하단 DM 공유·저장 유도 1줄(예: '자취하는 친구한테 슬쩍 보내두세요 📩')"},
                "reel_caption": {"type": "string", "maxLength": 2200, "description": "권장: 릴스 전용 캡션(검색 키워드+DM 공유 유도, 해시태그 5개 이하)"},
                "reel_seconds_per_slide": {"type": "number", "minimum": 1.5, "maximum": 8.0, "description": "선택: 릴스 컷당 노출 시간(초)"},
                "draft_code": {"type": "string", "pattern": "^[A-Za-z0-9_-]{32}$"},
            },
            "required": ["account", "title", "caption", "slides"],
            "additionalProperties": False,
        },
        outputSchema={
            "type": "object",
            "properties": {
                "draftId": {"type": "string"},
                "status": {"type": "string", "enum": ["WORK_DRAFT", "QUEUE_PUBLISH", "UNKNOWN"]},
                "publishAt": {"type": ["string", "null"]},
                "reelStatus": {"type": "string"},
                "reelPublishAt": {"type": ["string", "null"]},
                "slideCount": {"type": "integer"},
                "account": {"type": "string"},
                "registeredLinkCode": {"type": "string"},
                "hubUrl": {"type": "string"},
                "reelDraftId": {"type": "string"},
                "reelDurationSeconds": {"type": "number"},
                "reelSlideCount": {"type": "integer"},
                "reelAudioMode": {"type": "string"},
                "reelError": {"type": "string"},
            },
            "required": ["draftId", "status", "slideCount", "account"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"openai/fileParams": ["photo_1", "photo_2", "photo_3"], "securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="register_profile_link",
        title="프로필 링크 허브(/l/계정) 주소 확인 및 자동 등록",
        description=(
            "실제 상품 링크(쿠팡 등)나 공식 지원금 신청 URL을 확인한 뒤(쿠팡 제휴 주소는 형식만 확인), "
            "해당 계정의 모바일 프로필 링크 허브(https://bbiyagi-studio.duckdns.org/l/{account}) 최상단에 "
            "번호를 붙여 자동 등록합니다. 반환된 ctaButtonText('프로필 링크 [01번] 바로 보기')를 "
            "render_and_save_carousel_draft 마지막 장 ctaKeyword에 그대로 넣으세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                "title": {"type": "string", "minLength": 1, "maxLength": 80, "description": "링크 버튼 제목 (예: 자동 배수 스텐 싱크대 정리대)"},
                "url": {"type": "string", "minLength": 10, "maxLength": 2048, "description": "https://로 시작하는 실제 공개 URL"},
                "subtitle": {"type": "string", "maxLength": 120, "description": "선택: 가격대 또는 혜택 한 줄 요약"},
                "badge": {"type": "string", "maxLength": 30, "description": "선택: 작은 태그 (예: 로켓배송, 공식 신청처)"},
                "category": {"type": "string", "maxLength": 20, "description": "선택: 링크 허브 필터 칩 카테고리 (예: 주방, 욕실, 수납, 지원금, 절약)"},
                "review": {"type": "string", "maxLength": 120, "description": "선택(권장): 링크 카드 하단에 노출할 1줄 솔직 실사용 평"},
                "is_affiliate": {"type": "boolean", "description": "쿠팡/제휴 수익 링크 여부"},
            },
            "required": ["account", "title", "url"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="list_profile_links",
        title="프로필 링크 허브 목록 및 클릭 수 조회",
        description="계정의 모바일 프로필 링크 허브에 등록된 번호별 링크 목록과 누적 클릭 수를 조회합니다.",
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
            },
            "required": ["account"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="delete_profile_link",
        title="프로필 링크 허브(/l/계정)에서 링크 내리기·삭제",
        description="품절되거나 내려야 하는 링크를 번호(item_code, 예: '01') 또는 item_id로 프로필 링크 허브에서 즉시 삭제합니다.",
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                "item_code": {"type": "string", "maxLength": 10, "description": "삭제할 링크 번호 (예: '01', '2')"},
                "item_id": {"type": "string", "maxLength": 32, "description": "선택: list_profile_links에서 받은 item id"},
            },
            "required": ["account"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="search_coupang_products",
        title="쿠팡 파트너스 상품 검색 & 제휴 링크 자동 발급",
        description=(
            "쿠팡 파트너스 상품을 검색합니다. 대상 account를 지정하면 키 미설정 시 그 계정에 등록된 후보만 별도 반환합니다. "
            "제휴가 허용된 경우에만 사용하고 후보가 없거나 상품이 다르면 일반 콘텐츠로 진행하세요. "
            "상품을 선택하면 affiliateUrl 원문을 게시물의 link.url로 사용하세요. 검색이 불가능하면 링크를 만들지 마세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                "keyword": {"type": "string", "minLength": 1, "maxLength": 80, "description": "검색할 살림·자취 상품 키워드 (예: 자동 배수 싱크대 정리대)"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10, "description": "조회할 상품 수 (기본값: 5)"},
            },
            "required": ["keyword"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="get_monetization_feedback",
        title="클릭 성과 분석 & 다음 주 수익화 피드백 조회",
        description=(
            "계정 링크 허브의 누적 클릭 수, 최고 반응 카테고리, 정리(삭제) 대상 저클릭 링크, "
            "그리고 사전 설정한 참고용 시간과 전략을 반환합니다. 주문 및 수수료는 미연동입니다. "
            "주간 기획을 시작할 때 먼저 호출해 클릭이 잘 터지는 방향으로 자동 최적화하세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
            },
            "required": ["account"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="get_next_cheongchun_episode",
        title="《청춘일기》 다음 연재 회차 대본·진도 자동 조회 (@yagi_bbi)",
        description=(
            "@yagi_bbi의 장편 인스타툰 《청춘일기》에서 이미 올라간 회차를 자동 확인하고, "
            "오늘 연재할 다음 회차(EP.02 → EP.08 원본 대본 6장 구성, 완결 후에는 CHAPTER 02 첫 알바편 EP.09~ 자동 이어쓰기)의 "
            "정확한 제목·6페이지 대본·의상 프리셋·댓글 질문을 반환합니다. @yagi_bbi 연재 시작 시 반드시 가장 먼저 호출하세요."
        ),
        inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    ), types.Tool(
        name="get_upcoming_script_queue",
        title="계정별 오늘의 배정 대본·사전 연결 쿠팡 링크 및 향후 3일 예고 조회",
        description=(
            "모바일 Studio에 예고된 향후 3개 대본과 사용자가 미리 연결해 둔 쿠팡 파트너스 링크(todayAssignment)를 조회합니다. "
            "상품 계정에서 사용자가 쿠팡 링크를 미리 연결한 경우(mode='affiliate_ready') 반드시 반환된 아이템과 링크로 수익형 게시물을 제작하고, "
            "링크 미입력 날(mode='organic_fallback')에는 예고 카드를 내일로 이월하고 순수 살림 팁(organic)을 제작하세요."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
            },
            "required": ["account"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    )]


def read_tool(name: str, title: str, description: str, fields: dict, required: tuple = ()) -> types.Tool:
    return types.Tool(
        name=name, title=title, description=description,
        inputSchema={"type": "object", "properties": {
            "read_code": {"type": "string", "pattern": "^wir_[A-Za-z0-9_-]{32}$"},
            "account": {"type": "string", "maxLength": 64, "description": "대상 인스타그램 아이디(예: yagi_bbi). 비워 두면 기본 계정을 사용합니다."},
            **fields,
        }, "required": [*required], "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True),
        securitySchemes=[{"type": "noauth"}],
        _meta={"securitySchemes": [{"type": "noauth"}]},
    )


def object_schema(fields: dict) -> dict:
    return {"type": "object", "properties": {key: {"type": value} for key, value in fields.items()},
            "required": list(fields), "additionalProperties": False}


HELP_MARKDOWN = """### 삐야기 SNS 수익화 Studio MCP 기능 안내 (`@도움말`)

#### 1. 전체 자동화 도구 기능 표
| 구분 | 도구 이름 | 핵심 기능 설명 | 채팅창 명령 예시 |
| :--- | :--- | :--- | :--- |
| **안내** | `studio_help` | `@도움말` 입력 시 전체 기능 및 사용법 표 출력 | `@도움말` |
| **계정 관리** | `list_studio_accounts` | 연결된 멀티 인스타그램 계정 목록 조회 | `"연결된 인스타 계정 목록 보여줘"` |
| **데이터·성과** | `get_account_growth_brief` | 계정별 타깃·참고 자료·최근 중복 방지·**고성과(저장/공유) 게시물 분석** | `"@yagi_bbi 성장 브리프 조회해 줘"` |
| **실시간 트렌드** | `get_korean_trends` | 현재 한국 Google 실시간 인기 검색어 TOP 20 조회 | `"오늘 한국 실시간 트렌드 뭐야?"` |
| **알고리즘 최적화** | `get_writing_guidelines` | 3개 계정(`@yagi_bbi`, `@home.pick_kr`, `@don.zip_kr`) 맞춤 가드레일·구조·CTA 조회 | `"살림집 가이드 불러와 줘"` |
| **캐릭터 고정** | `get_bbiyagi_character_prompt` | `@yagi_bbi` 병아리 외형 100% 고정 + 6종 의상 프리셋 프롬프트 자동 조립 | `"삐야기 카페 알바 의상 프롬프트 뽑아줘"` |
| **사전 검열** | `validate_content_guardrails` | 초안 저장 전 AI 말투·공정위 첫 줄·과장 표현·글자수·CTA 자동 검열(`PASS/REWRITE/REJECT`) | `"방금 쓴 초안 가드레일 검수해 줘"` |
| **매거진 렌더** | `render_and_save_carousel_draft` | 공식 HTML/CSS 매거진 템플릿 렌더링 + `link` 전달 시 **링크 허브 동시 등록·번호 자동 삽입** + 초안 저장 | `"실사 사진 2장과 링크 넘겨서 살림집 8장 한 번에 저장해 줘"` |
| **링크 허브 등록** | `register_profile_link` | 실제 상품/지원금 URL 주소 확인(쿠팡 제휴 주소는 형식만 확인) 후 `/l/{계정}` 최상단에 번호 자동 등록 + CTA 문구 반환 | `"이 URL을 @don.zip_kr 프로필 링크 허브에 등록해 줘"` |
| **링크 내리기** | `delete_profile_link` | 품절·만료된 링크를 번호(`01` 등)로 `/l/{계정}`에서 즉시 삭제 | `"@home.pick_kr 01번 링크 내려줘"` |
| **링크 클릭 조회** | `list_profile_links` | `/l/{계정}`에 등록된 번호별 링크 목록과 실제 누적 클릭 수 조회 | `"@home.pick_kr 링크 클릭 수 보여줘"` |
| **쿠팡 API 검색** | `search_coupang_products` | 쿠팡 파트너스 공식 API로 실제 상품·가격·수익 제휴 링크 자동 검색 및 발급 | `"쿠팡에서 자동 배수 싱크대 정리대 검색해 줘"` |
| **수익 피드백** | `get_monetization_feedback` | 링크 클릭 TOP/하위 분석 + 인기 카테고리 + 다음 주 최적 업로드 전략 자동 제안 | `"@home.pick_kr 이번 주 수익화 피드백 분석해 줘"` |
| **인스타 저장** | `save_studio_image_draft` | 이미지(1~10장 캐러셀) + 캡션을 지정한 인스타 계정 초안함에 저장 | `"방금 만든 이미지들 @yagi_bbi 초안함에 저장해 줘"` |
| **네이버 저장** | `save_naver_blog_draft` | 제목 + 본문 + 선택 이미지 1장을 네이버 블로그 초안함에 저장 | `"이 원고 네이버 블로그 초안함에 저장해 줘"` |
| **인스타 조회** | `list_studio_instagram_media` | 특정 계정의 기존 게시물·릴스 목록 및 링크 조회 | `"@yagi_bbi 최근 게시물 5개 보여줘"` |
| **성과 상세** | `get_studio_instagram_insights` | 특정 게시물의 도달·저장·공유·시간대별 스냅샷 성과 조회 | `"첫 번째 게시물 인사이트 상세 조회해 줘"` |
| **게시 승인 카드** | `prepare_studio_image_publish` | 승인용 코드 사용 시 채팅 내 게시/예약 최종 승인 카드 열기 | `"내일 저녁 8시 30분 예약 승인 카드 열어줘"` |

---

#### 2. 지원하는 3대 수익화 분야 (`niche`) & 네이버 모드 (`naver_mode`)
| 파라미터 | 값 | 용도 및 수익화 전략 |
| :--- | :--- | :--- |
| `niche` | `character_toon` | **`@yagi_bbi` 삐야기 현실 생존툰** — 1단계 단발성 공감툰 성장 → 2단계 《청춘일기》 장편 & PPL |
| `niche` | `living_item` | **`@home.pick_kr` 살림집** — 자취·생활 꿀템 (쿠팡 → 공구 → 리빙 협찬) |
| `niche` | `finance_tip` | **`@don.zip_kr` 머니집** — 지원금·재테크·생활절약 (압도적 저장률 + 고단가 금융/CPA) |
| `naver_mode` | `info` / `affiliate` / `sponsored` | **정보성 SEO(저품질 방지)** / **제휴 수익형(대가성 문구 포함)** / **협찬·체험단** |

---

#### 3. 한 줄로 끝내는 실전 수익화 명령어
> `"@yagi_bbi 성장 브리프랑 오늘 한국 트렌드, character_toon 가이드라인 먼저 조회해서 가장 반응 터질 공감툰 5장 만들고 인스타+네이버(info 모드) 초안함에 동시에 저장해 줘."`
"""


@server.list_prompts()
async def list_prompts() -> list[types.Prompt]:
    return [
        types.Prompt(
            name="도움말",
            description="@도움말 — Studio 인스타·네이버 수익화 자동화 전체 기능 표 안내",
        ),
        types.Prompt(
            name="야기삐_기획",
            description="@yagi_bbi 삐야기 숏툰 기획 — 가드레일·캐릭터 고정 프롬프트·사전 검열 자동 적용",
        ),
        types.Prompt(
            name="살림집_기획",
            description="@home.pick_kr 살림집 꿀템 기획 — 웜 에디토리얼 8장 구조·공정위·사전 검열 자동 적용",
        ),
        types.Prompt(
            name="머니집_기획",
            description="@don.zip_kr 머니집 지원금·절약 기획 — 숫자 커버 7장 구조·금융 리스크 검열 자동 적용",
        ),
    ]


@server.get_prompt()
async def get_prompt(name: str, arguments: dict[str, str] | None = None) -> types.GetPromptResult:
    prompt_map = {
        "도움말": ("삐야기 Studio MCP 기능 안내 표", "@도움말 — studio_help 도구를 호출해 전체 기능 표를 그대로 보여 줘."),
        "@도움말": ("삐야기 Studio MCP 기능 안내 표", "@도움말 — studio_help 도구를 호출해 전체 기능 표를 그대로 보여 줘."),
        "help": ("삐야기 Studio MCP 기능 안내 표", "@도움말 — studio_help 도구를 호출해 전체 기능 표를 그대로 보여 줘."),
        "야기삐_기획": (
            "@yagi_bbi 삐야기 숏툰 가드레일 기획",
            "먼저 get_writing_guidelines(niche='character_toon', channel='instagram')와 get_account_growth_brief(account='yagi_bbi')를 호출해. "
            "추천템·링크가 있는 편이면 register_profile_link(account='yagi_bbi')로 먼저 등록해. "
            "절대 Python 도형으로 그리지 말고, 이미지 프롬프트는 반드시 get_bbiyagi_character_prompt로 조립해 내장 이미지 생성 도구로 그린 뒤 "
            "render_and_save_carousel_draft(account='yagi_bbi')로 자동 검수·렌더링 후 저장해 줘.",
        ),
        "살림집_기획": (
            "@home.pick_kr 살림집 꿀템 가드레일 기획",
            "먼저 get_writing_guidelines(niche='living_item', channel='instagram')와 get_account_growth_brief(account='home.pick_kr')를 호출해. "
            "제휴 요청이 있을 때만 search_coupang_products의 affiliateUrl 또는 사용자가 직접 제공한 파트너스 링크를 사용해. "
            "상품이 맞는지 확인되지 않으면 제휴 링크와 가격을 생략해. 제휴 게시물은 캡션 첫 줄에 쿠팡 파트너스 활동과 수수료 제공을 밝혀. "
            "실사 사진 2장과 마지막 장 CTA를 준비하고 render_and_save_carousel_draft에 제휴 시에만 monetization_type='affiliate'와 link 객체를 전달해. "
            "기획용이므로 auto_publish=false로 저장해.",
        ),
        "머니집_기획": (
            "@don.zip_kr 머니집 지원금·절약 가드레일 기획",
            "먼저 get_writing_guidelines(niche='finance_tip', channel='instagram')와 get_account_growth_brief(account='don.zip_kr')를 호출해. "
            "구체적 금액·비율과 공식 신청처가 명확한 주제를 선정하고, 공식 신청 URL을 register_profile_link(account='don.zip_kr')로 실존 검증·등록해 번호를 받아. "
            "마지막 장 CTA에 반환된 ctaButtonText를 넣어 render_and_save_carousel_draft로 공식 네이비 7장 템플릿 렌더링 후 저장해 줘.",
        ),
    }
    if name not in prompt_map:
        raise ValueError("Unknown prompt")
    desc, text = prompt_map[name]
    return types.GetPromptResult(
        description=desc,
        messages=[types.PromptMessage(role="user", content=types.TextContent(type="text", text=text))],
    )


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


def resolve_auth(code: str | None, personal: bool, missing_msg: str, account: str = "") -> dict:
    if code:
        return {"code": code, "personal": False, "account": ""}
    if personal:
        return {"code": "", "personal": True, "account": account or ""}
    raise TransferError(missing_msg)


def _extract_file_url(val) -> str:
    if isinstance(val, dict):
        url = (val.get("download_url") or val.get("download_link") or val.get("url") or "").strip()
        if url:
            return url
    elif isinstance(val, str) and val.strip().startswith("https://"):
        return val.strip()
    raise TransferError(
        "이미지 다운로드 주소가 전달되지 않았습니다. 이 대화에서 생성한 이미지의 파일 참조(file_id) 또는 사용자가 첨부한 이미지를 선택해 주세요."
    )


_AI_DISCLOSURE_MARKERS = (
    "AI 일러스트",
    "AI로 제작",
    "AI 생성",
    "AI 창작",
    "AI 이미지",
    "AI가 그린",
    "인공지능으로 제작",
    "AI 활용",
)


def _strip_ai_disclosure_lines(caption: str) -> str:
    kept = [
        line for line in caption.splitlines()
        if not any(marker in line for marker in _AI_DISCLOSURE_MARKERS)
        or any(marker in line for marker in FTC_DISCLOSURE_MARKERS)
    ]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    return cleaned or caption.strip()


def save_companion_reel_draft(
    auth: dict,
    account: str,
    base_title: str,
    feed_caption: str,
    slide_bytes_list: list[bytes],
    reel_caption: str = "",
    seconds_per_slide: float | None = None,
    auto_publish: bool = True,
    delay_minutes: int = 20,
    reel_hook: str = "",
    reel_cta: str = "",
    slide_texts: list[str] | None = None,
) -> dict:
    reel_id = uuid4()
    reel_meta = render_reel_mp4_for_run(
        run_id=reel_id,
        account=account or auth.get("account", ""),
        slide_bytes_list=slide_bytes_list,
        seconds_per_slide=seconds_per_slide,
        reel_hook=reel_hook,
        reel_cta=reel_cta,
        slide_texts=slide_texts,
    )
    clean_reel_caption = (
        _strip_ai_disclosure_lines(reel_caption.strip())
        if reel_caption and reel_caption.strip()
        else feed_caption
    )
    clean_reel_caption = trim_hashtags(clean_reel_caption)
    label_title = f"[릴스] {base_title.strip()}" if base_title and base_title.strip() else "[릴스] 자동 변환 릴스"
    # Preserve disclosure when using a shorter Reel caption.
    disclosure = feed_caption.strip().partition("\n")[0]
    if (any(marker in disclosure for marker in FTC_DISCLOSURE_MARKERS)
            and not clean_reel_caption.startswith(disclosure)):
        clean_reel_caption = disclosure + "\n" + clean_reel_caption
        if len(clean_reel_caption) > 2200:
            clean_reel_caption = trim_hashtags(feed_caption)
    saved_reel = studio("/reel", {
        **auth,
        "draftId": str(reel_id),
        "title": label_title[:150],
        "caption": clean_reel_caption,
        "autoPublish": bool(auto_publish),
        "delayMinutes": max(0, int(delay_minutes)),
    })
    return {
        "reelDraftId": str(UUID(saved_reel["draftId"])),
        "reelDurationSeconds": reel_meta["durationSeconds"],
        "reelSlideCount": reel_meta.get("slideCount", len(slide_bytes_list)),
        "reelAudioMode": reel_meta.get("audioMode", "ambient_synth"),
        "reelStatus": saved_reel.get("status", "UNKNOWN"),
        "reelPublishAt": saved_reel.get("publishAt"),
    }


def save_status_label(status: str | None) -> str:
    return {"QUEUE_PUBLISH": "발행 대기열 등록", "WORK_DRAFT": "초안함 저장"}.get(status, "저장 상태 확인 필요")


def save_image(arguments: dict, personal: bool) -> dict:
    account = (arguments.get("account") or "").lstrip("@").strip()
    auth = resolve_auth(arguments.get("draft_code"), personal,
                        "전송 코드(draft_code) 또는 개인용 Bearer 토큰이 필요합니다.",
                        account)
    studio("/check", auth)
    urls = [_extract_file_url(arguments[field]) for field in IMAGE_FIELDS if arguments.get(field)]
    if not urls:
        raise TransferError("저장할 이미지가 없습니다.")
    clean_caption = trim_hashtags(_strip_ai_disclosure_lines(arguments["caption"]))
    with ThreadPoolExecutor(max_workers=4) as pool:
        downloaded = list(pool.map(download, urls))
    use_vertical_guard = len(downloaded) >= 2 and (not account or account.lower() == "yagi_bbi")
    raw_jpegs = [
        as_vertical_carousel_jpeg(raw, idx) if use_vertical_guard else as_jpeg(raw)
        for idx, raw in enumerate(downloaded, start=1)
    ]
    jpegs = [base64.b64encode(raw).decode() for raw in raw_jpegs]
    title = arguments.get("title", "")
    auto_pub = bool(arguments.get("auto_publish", personal)) and personal
    feed_delay = max(0, int(arguments.get("publish_delay_minutes", 0)))
    saved = studio("", {
        **auth,
        "caption": clean_caption,
        "title": title,
        "jpegs": jpegs,
        "autoPublish": auto_pub,
        "delayMinutes": feed_delay,
    })
    out: dict = {
        "draftId": str(UUID(saved["draftId"])),
        "status": saved.get("status", "UNKNOWN"),
        "publishAt": saved.get("publishAt"),
    }
    try:
        consume_published_assignment(
            account=account or "yagi_bbi",
            used_title=title or clean_caption.splitlines()[0],
        )
    except Exception:
        pass
    also_reel = bool(arguments.get("also_save_reel", personal))
    if also_reel and personal:
        try:
            sec = float(arguments["reel_seconds_per_slide"]) if arguments.get("reel_seconds_per_slide") else None
            reel_delay = feed_delay + max(0, int(arguments.get("reel_delay_minutes", 20)))
            out.update(
                save_companion_reel_draft(
                    auth=auth,
                    account=account or "yagi_bbi",
                    base_title=title or "인스타툰",
                    feed_caption=clean_caption,
                    slide_bytes_list=raw_jpegs,
                    reel_caption=arguments.get("reel_caption", ""),
                    seconds_per_slide=sec,
                    auto_publish=out["status"] == "QUEUE_PUBLISH",
                    delay_minutes=reel_delay,
                    reel_hook=arguments.get("reel_hook", ""),
                    reel_cta=arguments.get("reel_cta", ""),
                )
            )
        except Exception as exc:
            out["reelError"] = str(exc)[:240]
    return out


def render_and_save_carousel(arguments: dict, personal: bool) -> dict:
    account = arguments["account"].lstrip("@").strip()
    clean_caption = _strip_ai_disclosure_lines(arguments["caption"])
    slides = [dict(s) for s in arguments["slides"]]
    registered_link = None
    link_arg = arguments.get("link")
    try:
        validate_post_link(account, link_arg, arguments.get("monetization_type", "organic"), clean_caption)
    except ValueError as exc:
        raise TransferError(str(exc)) from None

    slide_texts = [
        " ".join(
            part for part in (
                s.get("title", ""),
                s.get("subtitle", ""),
                s.get("dialogue", ""),
                s.get("topDialogue", ""),
                s.get("bottomDialogue", ""),
                s.get("narration", ""),
                s.get("honestCon", ""),
                " ".join(s.get("bullets") or []),
            ) if part
        )
        for s in slides
    ]
    cover_title = slides[0].get("title", arguments.get("title", ""))
    guard = validate_draft_guardrails(
        account=account,
        title=cover_title,
        caption=clean_caption,
        slides=slide_texts,
        monetization_type=arguments.get("monetization_type", "organic"),
        uses_ai_media=any(arguments.get(slot) for slot in ("photo_1", "photo_2", "photo_3")),
    )
    if guard["status"] != "PASS":
        reasons = "\n".join(f"- [{v['gate']}] {v['message']}" for v in guard["violations"])
        fixes = "\n".join(f"- {s}" for s in guard["fixSuggestions"])
        raise TransferError(
            f"[가드레일 자동 검수 {guard['status']} — 저장 거부됨]\n{reasons}\n"
            + (f"[수정 지침]\n{fixes}\n" if fixes else "")
            + "위 항목을 모두 수정한 뒤 render_and_save_carousel_draft를 즉시 다시 호출하세요."
        )
    auth = resolve_auth(
        arguments.get("draft_code"),
        personal,
        "전송 코드(draft_code) 또는 개인용 토큰 URL이 필요합니다.",
        account,
    )
    studio("/check", auth)
    photo_bytes: dict[str, bytes] = {}
    for slot in ("photo_1", "photo_2", "photo_3"):
        item = arguments.get(slot)
        if item:
            photo_bytes[slot] = as_jpeg(download(_extract_file_url(item)))
    if link_arg and not personal:
        raise TransferError("링크 동시 등록은 개인용 연결이 필요합니다.")
    try:
        expected_code = preview_link_cta(account, link_arg, slides)
    except ValueError as exc:
        raise TransferError(str(exc)) from None
    pngs = render_carousel_pngs(account, slides, photo_bytes)
    jpegs = [base64.b64encode(as_jpeg(png)).decode() for png in pngs]
    if link_arg:
        try:
            registered_link = register_link(
                account=account,
                title=link_arg["title"],
                url=link_arg["url"],
                subtitle=link_arg.get("subtitle", ""),
                badge=link_arg.get("badge", ""),
                is_affiliate=bool(link_arg.get("is_affiliate", arguments.get("monetization_type") == "affiliate")),
                category=link_arg.get("category", ""),
                review=link_arg.get("review", ""),
                expected_code=expected_code,
            )
        except ValueError as exc:
            raise TransferError(f"[링크 등록 실패] {exc}") from None
    title = arguments.get("title", "")
    auto_pub = bool(arguments.get("auto_publish", personal)) and personal
    feed_delay = max(0, int(arguments.get("publish_delay_minutes", 0)))
    saved = studio("", {
        **auth,
        "caption": clean_caption,
        "title": title,
        "jpegs": jpegs,
        "autoPublish": auto_pub,
        "delayMinutes": feed_delay,
    })
    out = {
        "draftId": str(UUID(saved["draftId"])),
        "status": saved.get("status", "UNKNOWN"),
        "publishAt": saved.get("publishAt"),
        "slideCount": len(jpegs),
        "account": account,
    }
    if registered_link:
        out["registeredLinkCode"] = registered_link["itemCode"]
        out["hubUrl"] = registered_link["hubUrl"]
    try:
        consume_published_assignment(
            account=account,
            used_url=(link_arg or {}).get("url", "") if isinstance(link_arg, dict) else "",
            used_title=title or cover_title,
        )
    except Exception:
        pass
    also_reel = bool(arguments.get("also_save_reel", personal))
    if also_reel and personal:
        try:
            sec = float(arguments["reel_seconds_per_slide"]) if arguments.get("reel_seconds_per_slide") else None
            reel_delay = feed_delay + max(0, int(arguments.get("reel_delay_minutes", 20)))
            out.update(
                save_companion_reel_draft(
                    auth=auth,
                    account=account,
                    base_title=title or cover_title,
                    feed_caption=clean_caption,
                    slide_bytes_list=pngs,
                    reel_caption=arguments.get("reel_caption", ""),
                    seconds_per_slide=sec,
                    auto_publish=out["status"] == "QUEUE_PUBLISH",
                    delay_minutes=reel_delay,
                    reel_hook=arguments.get("reel_hook", ""),
                    reel_cta=arguments.get("reel_cta", ""),
                    slide_texts=slide_texts,
                )
            )
        except Exception as exc:
            out["reelError"] = str(exc)[:240]
    return out


def save_naver_draft(arguments: dict, personal: bool) -> dict:
    auth = resolve_auth(arguments.get("draft_code"), personal,
                        "전송 코드(draft_code) 또는 개인용 Bearer 토큰이 필요합니다.")
    payload = {
        **auth,
        "title": arguments["title"],
        "body": arguments["body"],
        "image": None,
        "imageType": None,
    }
    if arguments.get("image"):
        payload["image"] = encode_attachment(_extract_file_url(arguments["image"]))
        payload["imageType"] = "image/jpeg"
    saved = studio("/naver-draft", payload)
    return {"draftId": str(UUID(saved["draftId"])), "status": "NAVER_DRAFT"}


NAVER_MODES = {
    "info": {
        "rule": "정보성 SEO 글 (제휴 링크 없이 신뢰·체류시간 확보용, 제휴 글 1건당 정보성 글 3~4건 비율 권장)",
        "disclosure": None,
    },
    "affiliate": {
        "rule": "제휴 리뷰/비교 글 (장단점 균형 + 추천 대상 명확화, 과도한 링크 도배 금지)",
        "disclosure": "※ 이 포스팅은 쿠팡 파트너스(또는 네이버 브랜드커넥트) 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
    },
    "sponsored": {
        "rule": "협찬/체험단 글 (광고주 필수 키워드·해시태그 자연스럽게 반영, 실사 삽입 위치 [사진] 표시)",
        "disclosure": "※ 본 포스팅은 업체로부터 제품(또는 소정의 원고료)을 제공받아 솔직하게 작성하였습니다.",
    },
}


def build_guidelines(niche: str, channel: str, naver_mode: str, account: str = "") -> dict:
    info = NICHE_GUIDELINES[niche]
    if account:
        handle = account.strip().lstrip("@").lower()
        if ACCOUNT_TO_NICHE.get(handle) != niche:
            raise TransferError("대상 계정과 콘텐츠 분야가 일치하지 않습니다.")
        if info["account"] != f"@{handle}":
            info = {**info, "account": f"@{handle}", "name": f"@{handle} 생활 상품 가이드"}
    result = {
        "niche": niche,
        "account": info.get("account", ""),
        "name": info["name"],
        "targetSignal": info["target_signal"],
        "channel": channel,
    }
    for extra_key in (
        "growth_strategy",
        "fast_10k_hooks",
        "internal_copy_arc",
        "story_bridge",
        "reel_strategy",
        "character_lock",
        "visual_style",
        "sourcing_filter",
    ):
        if extra_key in info:
            result[extra_key] = info[extra_key]
    if channel in ("instagram", "both"):
        result["instagram"] = {
            **info["instagram"],
            "caption_rules": [
                "첫 1~2줄에 사용자가 인스타 검색창에 입력할 핵심 검색 키워드(인스타 SEO)를 자연스러운 문장으로 배치",
                "문단은 2~3줄마다 줄바꿈하여 모바일 가독성 확보",
                "해시태그는 최대 5개 엄수(핵심 니치 태그 3~5개만 사용, 6개 이상 금지·일반 스팸 태그 금지)",
                "캡션 마지막에 친구·가족에게 DM 공유를 부르는 1줄 트리거 포함(Sends per Reach 극대화)",
            ],
        }
    if channel in ("naver_blog", "both"):
        mode_info = NAVER_MODES[naver_mode]
        result["naver_blog"] = {
            "mode": naver_mode,
            "mode_rule": mode_info["rule"],
            "seo_structure": [
                "제목(100자 이내): 핵심 검색 키워드를 앞쪽에 배치 + 숫자/대상 명시 (줄바꿈 금지)",
                "도입부(3~4줄): 독자의 고민 공감 + 이 글에서 얻을 핵심 결론 미리 제시",
                "본문(소제목 3~4개): 비교·단계별 정리·체크리스트 구성, 문단은 2~3줄로 짧게 끊기",
                "마무리: 핵심 요약 3줄 + 질문으로 댓글 유도",
            ],
            "disclosure": mode_info["disclosure"],
            "anti_low_quality": "AI 특유의 번역체·추상적 미사여구를 피하고, 구체적인 수치·상황·솔직한 단점을 포함할 것.",
        }
    return result


def fetch_korean_trends() -> dict:
    from xml.etree import ElementTree
    from urllib.parse import urlencode
    try:
        with urlopen("https://trends.google.com/trending/rss?geo=KR", timeout=12) as response:
            tree = ElementTree.fromstring(response.read(1_000_000))
        items = []
        for node in tree.findall("./channel/item")[:20]:
            title = (node.findtext("title") or "").strip()
            traffic = (node.findtext("{https://trends.google.com/trending/rss}approx_traffic") or "").strip()
            date = node.findtext("pubDate") or ""
            if title:
                items.append({
                    "keyword": title[:160],
                    "approxTraffic": traffic,
                    "pubDate": date[:100],
                    "trendsUrl": "https://trends.google.com/trending?" + urlencode({"geo": "KR"}),
                })
        return {"items": items}
    except (URLError, TimeoutError, ElementTree.ParseError):
        raise TransferError("한국 실시간 검색 트렌드를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.") from None


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    personal = personal_authorized.get()
    try:
        if name == "studio_help":
            return types.CallToolResult(
                structuredContent={"keyword": "@도움말", "guideMarkdown": HELP_MARKDOWN},
                content=[types.TextContent(type="text", text=HELP_MARKDOWN)],
            )
        if name == "get_korean_trends":
            trends = await anyio.to_thread.run_sync(fetch_korean_trends)
            keywords = ", ".join(item["keyword"] for item in trends["items"][:10]) or "없음"
            return types.CallToolResult(structuredContent=trends, content=[
                types.TextContent(type="text", text=f"현재 한국 주요 검색 트렌드: {keywords}")
            ])
        if name == "get_account_growth_brief":
            if not personal:
                raise TransferError("성장 브리프 조회는 개인용 Bearer 토큰이 설정된 경우에만 사용할 수 있습니다.")
            brief = await anyio.to_thread.run_sync(studio, "/growth-brief", {"account": arguments.get("account", "")})
            acct_name = str(brief.get("account") or arguments.get("account") or "")
            if acct_name:
                recent = brief.get("recentAndTopPosts") or []
                series = brief.get("seriesPosts")
                brief["upcomingScripts"] = await anyio.to_thread.run_sync(
                    get_upcoming_scripts, acct_name, recent, series
                )
                brief["todayAssignment"] = await anyio.to_thread.run_sync(
                    get_today_assignment, acct_name, recent, series
                )
            assign_msg = (brief.get("todayAssignment") or {}).get("instruction", "")
            return types.CallToolResult(structuredContent=brief, content=[
                types.TextContent(
                    type="text",
                    text=(
                        f"@{acct_name} 계정의 타깃·레퍼런스·최근 게시물 성과 브리프입니다."
                        + (f"\n[오늘의 배정 지침] {assign_msg}" if assign_msg else "")
                    ),
                )
            ])
        if name == "get_upcoming_script_queue":
            if not personal:
                raise TransferError("대본 예고 조회는 개인용 Bearer 토큰이 설정된 경우에만 사용할 수 있습니다.")
            target_acct = arguments["account"]
            recent, series = [], None
            try:
                brief = await anyio.to_thread.run_sync(studio, "/growth-brief", {"account": target_acct})
                recent = brief.get("recentAndTopPosts") or []
                series = brief.get("seriesPosts")
            except TransferError:
                pass
            upcoming = await anyio.to_thread.run_sync(get_upcoming_scripts, target_acct, recent, series)
            assignment = await anyio.to_thread.run_sync(get_today_assignment, target_acct, recent, series)
            payload = {**upcoming, "todayAssignment": assignment}
            return types.CallToolResult(structuredContent=payload, content=[
                types.TextContent(type="text", text=assignment["instruction"])
            ])
        if name == "get_writing_guidelines":
            guide = build_guidelines(
                arguments["niche"],
                arguments.get("channel", "both"),
                arguments.get("naver_mode", "info"),
                arguments.get("account", ""),
            )
            return types.CallToolResult(structuredContent=guide, content=[
                types.TextContent(type="text", text=f"{guide['name']} 최적화 작성 가이드라인입니다. 이 기준에 맞춰 작성한 뒤 validate_content_guardrails로 검수하세요.")
            ])
        if name == "get_bbiyagi_character_prompt":
            prompt_data = build_bbiyagi_prompt(
                outfit=arguments["outfit"],
                expression=arguments["expression"],
                scene=arguments["scene"],
                supporting_characters=arguments.get("supporting_characters", ""),
            )
            return types.CallToolResult(structuredContent=prompt_data, content=[
                types.TextContent(type="text", text=prompt_data["assembledPrompt"])
            ])
        if name == "validate_content_guardrails":
            report = validate_draft_guardrails(
                account=arguments["account"],
                title=arguments["title"],
                caption=arguments["caption"],
                slides=arguments.get("slides"),
                monetization_type=arguments.get("monetization_type", "organic"),
                uses_ai_media=bool(arguments.get("uses_ai_media", False)),
            )
            summary = f"[{report['status']} · 전환점수 {report['conversionScore']}/100] {report['account']} 가드레일 검수 완료 (지적 {report['violationCount']}건)"
            if report["violations"]:
                summary += "\n- " + "\n- ".join(v["message"] for v in report["violations"])
            return types.CallToolResult(structuredContent=report, content=[
                types.TextContent(type="text", text=summary)
            ])
        if name == "list_studio_accounts":
            if not personal:
                raise TransferError("계정 목록 조회는 개인용 Bearer 토큰이 설정된 경우에만 사용할 수 있습니다.")
            data = await anyio.to_thread.run_sync(studio, "/accounts", {})
            names = ", ".join("@" + item["username"] for item in data.get("accounts", [])) or "없음"
            return types.CallToolResult(structuredContent=data, content=[
                types.TextContent(type="text", text=f"연결된 Instagram 계정: {names}")
            ])
        if name == "list_studio_instagram_media":
            auth = resolve_auth(arguments.get("read_code"), personal,
                                "조회 코드(read_code) 또는 개인용 Bearer 토큰이 필요합니다.",
                                arguments.get("account", ""))
            page = await anyio.to_thread.run_sync(studio, "/media-list", {
                **auth, "cursor": arguments.get("cursor"), "format": arguments.get("format", "all"),
            })
            return types.CallToolResult(structuredContent=page, content=[
                types.TextContent(type="text", text=f"이 페이지에서 게시물·릴스 {len(page['items'])}건을 조회했습니다.")
            ])
        if name == "get_studio_instagram_insights":
            auth = resolve_auth(arguments.get("read_code"), personal,
                                "조회 코드(read_code) 또는 개인용 Bearer 토큰이 필요합니다.",
                                arguments.get("account", ""))
            report = await anyio.to_thread.run_sync(studio, "/media-insights", {
                **auth, "mediaId": arguments["media_id"],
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
        if name == "save_naver_blog_draft":
            result = await anyio.to_thread.run_sync(save_naver_draft, arguments, personal)
            return types.CallToolResult(structuredContent=result, content=[
                types.TextContent(type="text", text=f"네이버 블로그 초안함에 저장했습니다. 초안 ID {result['draftId']}.")
            ])
        if name == "register_profile_link":
            if not personal:
                raise TransferError("프로필 링크 등록은 개인용 토큰 URL이 연결된 경우에만 사용할 수 있습니다.")
            try:
                saved_link = await anyio.to_thread.run_sync(
                    register_link,
                    arguments["account"],
                    arguments["title"],
                    arguments["url"],
                    arguments.get("subtitle", ""),
                    arguments.get("badge", ""),
                    bool(arguments.get("is_affiliate", False)),
                    arguments.get("category", ""),
                    arguments.get("review", ""),
                )
            except ValueError as exc:
                raise TransferError(str(exc)) from None
            return types.CallToolResult(structuredContent=saved_link, content=[
                types.TextContent(
                    type="text",
                    text=(
                        f"{saved_link['account']} 프로필 링크 허브({saved_link['hubUrl']})에 "
                        f"[{saved_link['itemCode']}번]으로 등록했습니다. "
                        f"마지막 장 ctaKeyword에 '{saved_link['ctaButtonText']}'를 그대로 사용하세요."
                    ),
                )
            ])
        if name == "list_profile_links":
            try:
                listing = await anyio.to_thread.run_sync(list_links, arguments["account"])
            except ValueError as exc:
                raise TransferError(str(exc)) from None
            return types.CallToolResult(structuredContent=listing, content=[
                types.TextContent(
                    type="text",
                    text=f"{listing['account']} 링크 허브({listing['hubUrl']})에 총 {listing['count']}개의 링크가 등록되어 있습니다.",
                )
            ])
        if name == "delete_profile_link":
            if not personal:
                raise TransferError("프로필 링크 삭제는 개인용 토큰 URL이 연결된 경우에만 사용할 수 있습니다.")
            try:
                removed = await anyio.to_thread.run_sync(
                    delete_link,
                    arguments["account"],
                    arguments.get("item_code", ""),
                    arguments.get("item_id", ""),
                )
            except ValueError as exc:
                raise TransferError(str(exc)) from None
            return types.CallToolResult(structuredContent=removed, content=[
                types.TextContent(
                    type="text",
                    text=f"{removed['account']} 링크 허브에서 [{removed['deletedCode']}번] '{removed['deletedTitle']}' 링크를 내렸습니다. (남은 링크 {removed['remainingCount']}개)",
                )
            ])
        if name == "search_coupang_products":
            if arguments.get("account") and not personal:
                raise TransferError("계정별 제휴 후보 조회에는 개인용 연결이 필요합니다.")
            try:
                res = await anyio.to_thread.run_sync(
                    search_coupang_products,
                    arguments["keyword"],
                    int(arguments.get("limit", 5)),
                    arguments.get("account", ""),
                )
            except ValueError as exc:
                raise TransferError(str(exc)) from None
            if res.get("configured") and not res.get("products"):
                res["message"] = "사용 가능한 상품이 없습니다. 링크나 가격을 생성하지 마세요."
            if not res.get("products"):
                return types.CallToolResult(structuredContent=res, content=[
                    types.TextContent(type="text", text=res["message"])
                ])
            return types.CallToolResult(structuredContent=res, content=[
                types.TextContent(
                    type="text",
                    text=f"쿠팡 파트너스 '{res['keyword']}' 검색 결과 {res['count']}건을 불러왔습니다. 선택한 상품의 affiliateUrl 원문을 link.url에 넣고 affiliate 유형과 캡션 첫 줄의 수수료 고지를 확인하세요.",
                )
            ])
        if name == "get_next_cheongchun_episode":
            if not personal:
                raise TransferError("회차 조회에는 개인용 연결이 필요합니다.")
            brief = await anyio.to_thread.run_sync(
                studio, "/growth-brief", {"code": "", "personal": True, "account": "yagi_bbi"}
            )
            try:
                ep = get_next_episode(brief.get("seriesPosts", brief.get("recentAndTopPosts")) or [])
            except ValueError as exc:
                raise TransferError(str(exc)) from None
            return types.CallToolResult(structuredContent=ep, content=[
                types.TextContent(
                    type="text",
                    text=(
                        f"오늘 @yagi_bbi 연재 차례: {ep['fullTitle']} ({ep['chapter']}, 총 {ep['pageCount']}장 구성). "
                        f"완료된 회차: {ep['completedEpisodes']}. "
                        f"추천 의상 프리셋: {ep['recommendedOutfit']}."
                    ),
                )
            ])
        if name == "get_monetization_feedback":
            try:
                fb = await anyio.to_thread.run_sync(build_monetization_feedback, arguments["account"])
            except ValueError as exc:
                raise TransferError(str(exc)) from None
            return types.CallToolResult(structuredContent=fb, content=[
                types.TextContent(
                    type="text",
                    text=(
                        f"{fb['account']} 수익화 피드백: 등록 링크 {fb['totalLinks']}개 / 누적 클릭 {fb['totalClicks']}회"
                        + (f" / 1위 카테고리 '{fb['topCategory']}'" if fb["topCategory"] else "")
                        + f"\n{fb['measurementNote']}"
                        + f"\n권장 리듬: {fb['recommendedCadence']}"
                    ),
                )
            ])
        if name == "render_and_save_carousel_draft":
            result = await anyio.to_thread.run_sync(render_and_save_carousel, arguments, personal)
            mode_txt = save_status_label(result["status"])
            reel_note = (
                f" + 9:16 릴스 {save_status_label(result.get('reelStatus'))}(릴스 ID {result['reelDraftId']}, {result.get('reelDurationSeconds')}초)."
                if result.get("reelDraftId")
                else (f" (릴스 변환 오류: {result['reelError']})" if result.get("reelError") else "")
            )
            return types.CallToolResult(structuredContent=result, content=[
                types.TextContent(
                    type="text",
                    text=(
                        f"@{result['account']} 공식 매거진 템플릿 {result['slideCount']}장 렌더링 및 {mode_txt}. "
                        f"(피드 ID {result['draftId']})" + reel_note
                    ),
                )
            ])
        if name != "save_studio_image_draft":
            raise ValueError("Unknown tool")
        result = await anyio.to_thread.run_sync(save_image, arguments, personal)
    except TransferError as exc:
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=str(exc))])
    mode_txt = save_status_label(result["status"])
    reel_note = (
        f" + 9:16 릴스 {save_status_label(result.get('reelStatus'))}(릴스 ID {result['reelDraftId']}, {result.get('reelDurationSeconds')}초)."
        if result.get("reelDraftId")
        else (f" (릴스 변환 오류: {result['reelError']})" if result.get("reelError") else "")
    )
    return types.CallToolResult(structuredContent=result, content=[
        types.TextContent(type="text", text=f"{mode_txt}. (피드 ID {result['draftId']})" + reel_note)
    ])


manager = StreamableHTTPSessionManager(app=server, json_response=True, stateless=True,
                                      max_request_body_size=96 * 1024)

# Pure standard MCP server without ChatGPT Apps SDK UI widget metadata (ui://, openai/outputTemplate).
# Exposed on /mcp-lite and /mcp-lite/t/{token} so ChatGPT treats it as a standard MCP connector
# and keeps built-in image generation available in the same chat session.
WIDGET_ONLY_TOOLS = frozenset({"prepare_studio_image_publish", "confirm_studio_image_publish"})
lite_server = Server("삐야기 Studio 자동화")


@lite_server.list_tools()
async def lite_tools() -> list[types.Tool]:
    return [tool for tool in await tools() if tool.name not in WIDGET_ONLY_TOOLS]


@lite_server.list_prompts()
async def lite_prompts() -> list[types.Prompt]:
    return await list_prompts()


@lite_server.get_prompt()
async def lite_get_prompt(name: str, arguments: dict[str, str] | None = None) -> types.GetPromptResult:
    return await get_prompt(name, arguments)


@lite_server.call_tool()
async def lite_call_tool(name: str, arguments: dict | None = None) -> types.CallToolResult:
    if name in WIDGET_ONLY_TOOLS:
        raise ValueError("Unknown tool")
    return await call_tool(name, arguments or {})


lite_manager = StreamableHTTPSessionManager(app=lite_server, json_response=True, stateless=True,
                                            max_request_body_size=96 * 1024)
