"""OpenAPI 3.1 Actions endpoints for ChatGPT Custom GPTs (with native Image Generation + openaiFileIdRefs)."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import hmac
import io
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

import anyio
from fastapi import APIRouter, HTTPException, Query, Request as FastAPIRequest
from fastapi.responses import HTMLResponse
from PIL import Image, ImageFilter, ImageOps

from carousel_renderer import render_carousel_pngs
from content_guardrails import (
    ACCOUNT_TO_NICHE,
    BBIYAGI_CHARACTER_LOCK,
    build_bbiyagi_prompt,
    validate_draft_guardrails,
)
from link_hub import (
    _assert_public_https_url,
    build_monetization_feedback,
    delete_link,
    list_links,
    preview_link_cta,
    register_link,
    search_coupang_products,
    validate_post_link,
)
from upcoming_queue import (
    consume_published_assignment,
    get_today_assignment,
    get_upcoming_scripts,
)
from work_mcp import (
    MAX_DOWNLOAD,
    MAX_JPEG,
    WORK_IMAGE_FORMATS,
    DraftImageError,
    TransferError,
    _strip_ai_disclosure_lines,
    as_jpeg,
    as_vertical_carousel_jpeg,
    build_guidelines,
    download as download_oai_attachment,
    fetch_korean_trends,
    save_companion_reel_draft,
    studio,
)

router = APIRouter()


def _public_origin(request: FastAPIRequest) -> str:
    configured = os.getenv("STUDIO_PUBLIC_ORIGIN", "").rstrip("/")
    if configured:
        return configured
    domain = os.getenv("STUDIO_DOMAIN", "").strip()
    if domain:
        return f"https://{domain}"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "bbiyagi-studio.duckdns.org"
    proto = request.headers.get("x-forwarded-proto") or "https"
    return f"{proto}://{host}".rstrip("/")


def _verify_personal_auth(request: FastAPIRequest, path_token: str = "") -> None:
    personal_key = os.getenv("STUDIO_MCP_PERSONAL_TOKEN", "")
    if not personal_key:
        raise HTTPException(status_code=503, detail="서버에 STUDIO_MCP_PERSONAL_TOKEN이 설정되어 있지 않습니다.")
    candidate = ""
    auth_header = (request.headers.get("authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
    elif path_token:
        candidate = path_token.strip()
    if not candidate or not hmac.compare_digest(personal_key, candidate):
        raise HTTPException(
            status_code=401,
            detail="개인용 Bearer 토큰 인증에 실패했습니다. Custom GPT 인증(Bearer) 또는 /gpt-actions/t/<토큰>/openapi.json 주소를 확인해 주세요.",
        )


class _PublicImageRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _assert_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_public_image_bytes(url: str) -> bytes:
    clean = _assert_public_https_url(url)
    req = Request(
        clean,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        },
    )
    try:
        with build_opener(_PublicImageRedirects()).open(req, timeout=15) as resp:
            raw = resp.read(MAX_DOWNLOAD + 1)
    except (HTTPError, URLError, OSError, ValueError) as exc:
        raise TransferError(f"공개 상품 이미지를 불러오지 못했습니다: {clean}") from exc
    if not raw or len(raw) > MAX_DOWNLOAD:
        raise TransferError("이미지는 12MiB 이하여야 합니다.")
    return raw


def extract_oai_download_urls(refs: Any) -> list[str]:
    """Extract temporary download URLs injected by OpenAI into openaiFileIdRefs."""
    if not refs:
        return []
    if not isinstance(refs, list):
        raise TransferError("openaiFileIdRefs는 배열 형식이어야 합니다.")
    urls: list[str] = []
    unresolved_ids: list[str] = []
    for item in refs:
        if isinstance(item, dict):
            link = (
                item.get("download_link")
                or item.get("download_url")
                or item.get("url")
                or ""
            ).strip()
            if link:
                urls.append(link)
            elif item.get("id"):
                unresolved_ids.append(str(item["id"]))
        elif isinstance(item, str):
            val = item.strip()
            if val.startswith("https://"):
                urls.append(val)
            elif val:
                unresolved_ids.append(val)
    if not urls and unresolved_ids:
        raise TransferError(
            f"파일 ID({', '.join(unresolved_ids[:3])})의 다운로드 링크가 주입되지 않았습니다. "
            "이미지를 먼저 생성해 채팅 화면에 출력한 뒤, 해당 파일 ID를 openaiFileIdRefs 배열에 그대로 전달해 주세요."
        )
    return urls


def _find_gutter_midpoint(profile: list[int], start_bound: int, end_bound: int, approx: int, radius: int) -> int:
    lo = max(start_bound + 4, approx - radius)
    hi = min(end_bound - 4, approx + radius)
    if lo >= hi:
        return approx
    n = len(profile)

    def smooth(idx: int) -> int:
        left = profile[max(0, idx - 1)]
        mid = profile[idx]
        right = profile[min(n - 1, idx + 1)]
        return left + mid + right

    scores = {idx: smooth(idx) for idx in range(lo, hi + 1)}
    min_score = min(scores.values())
    threshold = min_score + 3

    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for idx in range(lo, hi + 1):
        if scores[idx] <= threshold:
            if run_start is None:
                run_start = idx
        else:
            if run_start is not None:
                runs.append((run_start, idx - 1))
                run_start = None
    if run_start is not None:
        runs.append((run_start, hi))

    if not runs:
        return min(scores, key=lambda i: (scores[i], abs(i - approx)))

    best_run = max(runs, key=lambda r: ((r[1] - r[0] + 1) * 4 - abs(((r[0] + r[1]) // 2) - approx)))
    return (best_run[0] + best_run[1]) // 2


def split_instatoon_sheet_jpegs(
    sheet_raws: list[bytes],
    cols: int = 5,
    rows: int = 2,
    max_panels: int = 10,
) -> list[str]:
    """Smart-split 1~3 multi-panel pure-white Instatoon grid sheets into 1080x1350 Instagram slides."""
    if not 1 <= cols <= 6 or not 1 <= rows <= 5:
        raise TransferError("분할 격자는 가로(cols) 1~6칸, 세로(rows) 1~5칸 사이여야 합니다.")
    if not 1 <= max_panels <= 10:
        raise TransferError("인스타그램 캐러셀은 최대 10장(max_panels 1~10)까지 저장할 수 있습니다.")

    output_jpegs: list[str] = []
    for raw in sheet_raws:
        if len(output_jpegs) >= max_panels:
            break
        try:
            with Image.open(io.BytesIO(raw), formats=WORK_IMAGE_FORMATS) as src:
                if src.width * src.height > 25_000_000:
                    raise DraftImageError("work_image_too_many_pixels", "2,500만 픽셀 이하의 시트 이미지를 사용해 주세요.")
                sheet = ImageOps.exif_transpose(src).convert("RGB")
        except DraftImageError:
            raise
        except (OSError, ValueError, EOFError, SyntaxError) as exc:
            raise DraftImageError("invalid_work_image", "시트 이미지를 읽을 수 없습니다.") from exc

        w, h = sheet.size
        if w < 320 or h < 320:
            raise DraftImageError("work_image_too_small", "가로·세로 320px 이상인 시트 이미지를 사용해 주세요.")

        gray = sheet.convert("L")
        ink_mask = gray.point(lambda v: 255 if v < 244 else 0)
        outer_bbox = ink_mask.getbbox() or (0, 0, w, h)
        x0 = max(0, outer_bbox[0] - 2)
        y0 = max(0, outer_bbox[1] - 2)
        x1 = min(w, outer_bbox[2] + 2)
        y1 = min(h, outer_bbox[3] + 2)

        px = gray.load()
        col_ink = [0] * w
        for x in range(x0, x1):
            cnt = 0
            for y in range(y0, y1):
                if px[x, y] < 238:
                    cnt += 1
            col_ink[x] = cnt

        row_ink = [0] * h
        for y in range(y0, y1):
            cnt = 0
            for x in range(x0, x1):
                if px[x, y] < 238:
                    cnt += 1
            row_ink[y] = cnt

        col_radius = max(8, (x1 - x0) // max(4, cols * 5))
        row_radius = max(8, (y1 - y0) // max(4, rows * 5))

        col_cuts = [x0]
        for c in range(1, cols):
            approx_x = x0 + round(c * (x1 - x0) / cols)
            col_cuts.append(_find_gutter_midpoint(col_ink, x0, x1, approx_x, col_radius))
        col_cuts.append(x1)

        row_cuts = [y0]
        for r in range(1, rows):
            approx_y = y0 + round(r * (y1 - y0) / rows)
            row_cuts.append(_find_gutter_midpoint(row_ink, y0, y1, approx_y, row_radius))
        row_cuts.append(y1)

        for r in range(rows):
            for c in range(cols):
                if len(output_jpegs) >= max_panels:
                    break
                cx0, cx1 = col_cuts[c], col_cuts[c + 1]
                cy0, cy1 = row_cuts[r], row_cuts[r + 1]
                if cx1 - cx0 < 40 or cy1 - cy0 < 40:
                    continue
                cell = sheet.crop((cx0, cy0, cx1, cy1))
                cell_gray = cell.convert("L")
                cell_bbox = cell_gray.point(lambda v: 255 if v < 244 else 0).getbbox()
                if cell_bbox is None:
                    # Skip completely blank cells (e.g., partial final sheet)
                    continue
                tx0 = max(0, cell_bbox[0] - 6)
                ty0 = max(0, cell_bbox[1] - 6)
                tx1 = min(cell.width, cell_bbox[2] + 6)
                ty1 = min(cell.height, cell_bbox[3] + 6)
                trimmed = cell.crop((tx0, ty0, tx1, ty1))

                canvas_w, canvas_h = 1080, 1350
                inner_w, inner_h = 984, 1254
                scale = min(inner_w / trimmed.width, inner_h / trimmed.height)
                new_w = max(1, round(trimmed.width * scale))
                new_h = max(1, round(trimmed.height * scale))
                resized = trimmed.resize((new_w, new_h), Image.Resampling.LANCZOS)
                if scale > 1.15:
                    resized = resized.filter(ImageFilter.UnsharpMask(radius=1.0, percent=65, threshold=4))

                canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
                canvas.paste(resized, ((canvas_w - new_w) // 2, (canvas_h - new_h) // 2))
                buf = io.BytesIO()
                canvas.save(buf, "JPEG", quality=93, optimize=True)
                jpg_bytes = buf.getvalue()
                if len(jpg_bytes) > MAX_JPEG:
                    buf = io.BytesIO()
                    canvas.save(buf, "JPEG", quality=85, optimize=True)
                    jpg_bytes = buf.getvalue()
                output_jpegs.append(base64.b64encode(jpg_bytes).decode())

    if not output_jpegs:
        raise TransferError("시트 이미지에서 분할 가능한 컷을 찾지 못했습니다.")
    return output_jpegs


def _enforce_caption_guardrails(
    account: str,
    caption: str,
    monetization_type: str = "organic",
    uses_ai_media: bool = True,
) -> dict:
    # Pass a short placeholder title so artwork drafts aren't blocked by CSS cover line-length rules.
    guard = validate_draft_guardrails(
        account=account,
        title="표지 아트워크",
        caption=caption,
        slides=[],
        monetization_type=monetization_type,
        uses_ai_media=uses_ai_media,
    )
    if guard["status"] != "PASS":
        reasons = "\n".join(f"- [{v['gate']}] {v['message']}" for v in guard["violations"])
        fixes = "\n".join(f"- {s}" for s in guard["fixSuggestions"])
        raise TransferError(
            f"[가드레일 검수 {guard['status']} — 저장 거부]\n{reasons}\n"
            + (f"[수정 지침]\n{fixes}\n" if fixes else "")
            + "캡션을 수정한 뒤 다시 호출해 주세요."
        )
    return guard


def build_openapi_schema(server_url: str, require_bearer: bool = True) -> dict:
    """Build OpenAPI 3.1.0 schema respecting OpenAI's <=300 char endpoint description limit."""
    link_input_schema = {
        "type": "object",
        "description": "게시물 저장과 동시에 프로필 링크 허브(/l/계정)에 자동 등록할 실제 URL 정보",
        "properties": {
            "title": {"type": "string", "description": "링크 카드 제목 (예: 자동 배수 스텐 싱크대 정리대)"},
            "url": {"type": "string", "description": "https://로 시작하는 실제 공개 URL (단축 URL 금지)"},
            "subtitle": {"type": "string", "description": "선택: 가격대 또는 지원 혜택 1줄 요약"},
            "badge": {"type": "string", "description": "선택: 태그 (예: 로켓배송, 공식 신청처)"},
            "category": {"type": "string", "description": "선택: 필터 칩 카테고리 (예: 주방, 욕실, 수납, 지원금, 절약)"},
            "review": {"type": "string", "description": "선택(권장): 링크 카드에 노출할 1줄 솔직 한줄평"},
            "is_affiliate": {"type": "boolean", "description": "쿠팡 파트너스 등 제휴 수익 링크 여부"},
        },
        "required": ["title", "url"],
    }

    file_refs_schema = {
        "type": "array",
        "items": {"type": "string"},
        "description": "이 채팅에서 내장 이미지 생성으로 방금 만든 이미지(또는 사용자가 업로드한 이미지) 파일 ID 목록",
    }

    schema: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {
            "title": "삐야기 SNS 수익화 Studio API",
            "description": "등록된 인스타그램 계정 기획·가드레일·링크허브·초안함 자동화 API",
            "version": "1.0.0",
        },
        "servers": [{"url": server_url}],
        "paths": {
            "/brief": {
                "get": {
                    "operationId": "getAccountBrief",
                    "summary": "계정별 작성 가이드·성장 브리프·수익화 피드백 통합 조회",
                    "description": "기획 시작 전 반드시 호출하세요. 대상 계정의 훅 공식, 슬라이드 설계, 최근 게시물 중복 방지 목록, 링크 클릭 성과를 한 번에 반환합니다.",
                    "parameters": [
                        {
                            "name": "account",
                            "in": "query",
                            "required": True,
                            "description": "대상 인스타그램 계정 아이디",
                            "schema": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "통합 브리프 응답",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/bbiyagi-prompt": {
                "get": {
                    "operationId": "getBbiyagiPrompt",
                    "summary": "삐야기(@yagi_bbi) 순백 미니멀 낙서체 고정 프롬프트 조립",
                    "description": "삐야기 인스타툰 이미지를 내장 이미지 생성 도구로 그리기 전에 호출해 고정 캐릭터·순백 미니멀 낙서체 프롬프트를 받으세요.",
                    "parameters": [
                        {
                            "name": "outfit",
                            "in": "query",
                            "required": True,
                            "description": "상황별 고정 의상 프리셋",
                            "schema": {
                                "type": "string",
                                "enum": list(BBIYAGI_CHARACTER_LOCK["outfit_presets"]),
                            },
                        },
                        {
                            "name": "expression",
                            "in": "query",
                            "required": True,
                            "description": "삐야기의 표정과 동작 묘사",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "scene",
                            "in": "query",
                            "required": True,
                            "description": "장면·대사·컷 구성 묘사",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "supporting_characters",
                            "in": "query",
                            "required": False,
                            "description": "선택: 등장 주변 인물 (반드시 20대 초반 2등신 낙서체 사람 캐릭터)",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "sheet_layout",
                            "in": "query",
                            "required": False,
                            "description": "기본값 single(인스타에 바로 올릴 낱장 4:5 슬라이드 1장씩 개별 생성)",
                            "schema": {"type": "string", "enum": ["single", "2x2", "5x2"]},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "조립된 이미지 생성 프롬프트",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/validate-guardrails": {
                "post": {
                    "operationId": "validateGuardrails",
                    "summary": "가드레일·해요체·공정위 첫 줄·전환 점수 사전 검수",
                    "description": "초안 저장 전 제목·캡션·슬라이드 카피가 계정별 규칙을 통과하는지 검수(PASS/REWRITE/REJECT)합니다.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                                        "title": {"type": "string", "description": "1장 썸네일 제목"},
                                        "caption": {"type": "string", "description": "인스타그램 캡션 본문"},
                                        "slides": {"type": "array", "items": {"type": "string"}},
                                        "monetization_type": {
                                            "type": "string",
                                            "enum": ["organic", "affiliate", "sponsored", "group_buy"],
                                        },
                                        "uses_ai_media": {"type": "boolean"},
                                    },
                                    "required": ["account", "title", "caption"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "검수 결과",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/split-instatoon-sheet": {
                "post": {
                    "operationId": "splitInstatoonSheet",
                    "summary": "다중 컷 인스타툰 시트(5x2 또는 2x2)를 1080x1350 슬라이드로 자동 분할 후 초안함 저장",
                    "description": "내장 이미지 생성으로 그린 5x2(10컷) 또는 2x2(4컷) 순백 시트 이미지를 openaiFileIdRefs로 전달하면 여백을 감지해 개별 슬라이드로 잘라 초안함에 저장합니다.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "account": {
                                            "type": "string",
                                            "enum": list(ACCOUNT_TO_NICHE),
                                            "description": "기본값 yagi_bbi",
                                        },
                                        "title": {"type": "string", "description": "초안함 관리용 에피소드 제목"},
                                        "caption": {"type": "string", "description": "인스타그램 캡션 본문"},
                                        "cols": {"type": "integer", "description": "시트 가로 칸 수 (5x2면 5, 2x2면 2)"},
                                        "rows": {"type": "integer", "description": "시트 세로 줄 수 (5x2면 2, 2x2면 2)"},
                                        "max_panels": {"type": "integer", "description": "추출할 총 컷 수 (최대 10)"},
                                        "monetization_type": {
                                            "type": "string",
                                            "enum": ["organic", "affiliate", "sponsored", "group_buy"],
                                        },
                                        "link": link_input_schema,
                                        "openaiFileIdRefs": file_refs_schema,
                                    },
                                    "required": ["title", "caption", "openaiFileIdRefs"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "분할 및 초안함 저장 결과",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/save-image-draft": {
                "post": {
                    "operationId": "saveImageDraft",
                    "summary": "생성된 개별 이미지 1~10장을 순서대로 Studio 초안함에 직행 저장",
                    "description": "내장 이미지 생성으로 개별 제작한 이미지 1~10장을 openaiFileIdRefs 배열에 게시 순서대로 넣어 호출하면 즉시 초안함에 캐러셀로 저장합니다.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                                        "title": {"type": "string", "description": "초안함 관리용 제목"},
                                        "caption": {"type": "string", "description": "인스타그램 캡션 본문"},
                                        "monetization_type": {
                                            "type": "string",
                                            "enum": ["organic", "affiliate", "sponsored", "group_buy"],
                                        },
                                        "link": link_input_schema,
                                        "openaiFileIdRefs": file_refs_schema,
                                    },
                                    "required": ["account", "caption", "openaiFileIdRefs"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "초안함 저장 결과",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/render-carousel": {
                "post": {
                    "operationId": "renderCarouselDraft",
                    "summary": "매거진 HTML/CSS 템플릿 자동 렌더링 + 링크 동시 등록 + 초안함 저장",
                    "description": "등록된 계정별 1080x1350 매거진 카드뉴스를 렌더링해 저장합니다. 생성한 실사 사진은 openaiFileIdRefs로 전달하면 순서대로 photo_1~photo_3에 매핑됩니다.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                                        "monetization_type": {
                                            "type": "string",
                                            "enum": ["organic", "affiliate", "sponsored", "group_buy"],
                                        },
                                        "title": {"type": "string", "description": "초안함 관리용 제목"},
                                        "caption": {"type": "string", "description": "인스타그램 캡션 (검색 키워드 포함, 해시태그 5개 이하, 제휴 시 첫 줄 공정위 문구 필수)"},
                                        "reel_hook": {"type": "string", "description": "권장: 릴스 0초 첫 프레임 상단에 띄울 릴스 전용 짧은 훅(20자 이내)"},
                                        "reel_cta": {"type": "string", "description": "권장: 릴스 마지막 장 하단 DM 공유·저장 유도 1줄"},
                                        "reel_caption": {"type": "string", "description": "권장: 릴스 전용 캡션(해시태그 5개 이하)"},
                                        "link": link_input_schema,
                                        "openaiFileIdRefs": file_refs_schema,
                                        "photo_urls": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                            "description": "선택: 외부 공개 상품 이미지 https URL (최대 3개, photo_1~3 보조용)",
                                        },
                                        "slides": {
                                            "type": "array",
                                            "description": "렌더링할 4~10장 슬라이드 배열",
                                            "items": {
                                                "type": "object",
                                                "properties": {
                                                    "type": {
                                                        "type": "string",
                                                        "enum": [
                                                            "cover",
                                                            "stat_cover",
                                                            "toon_cover",
                                                            "toon_panel",
                                                            "toon_2panel",
                                                            "toon_cta",
                                                            "problem",
                                                            "feature",
                                                            "compare",
                                                            "summary",
                                                            "cta",
                                                        ],
                                                    },
                                                    "badge": {"type": "string"},
                                                    "number": {"type": "string"},
                                                    "title": {"type": "string"},
                                                    "highlight": {"type": "string"},
                                                    "subtitle": {"type": "string"},
                                                    "statValue": {"type": "string"},
                                                    "statLabel": {"type": "string"},
                                                    "speaker": {"type": "string"},
                                                    "dialogue": {"type": "string"},
                                                    "topDialogue": {"type": "string"},
                                                    "bottomDialogue": {"type": "string"},
                                                    "narration": {"type": "string"},
                                                    "bullets": {"type": "array", "items": {"type": "string"}},
                                                    "honestCon": {
                                                        "type": "string",
                                                        "description": "summary 슬라이드 권장: 솔직한 단점·구매 전 체크 1줄",
                                                    },
                                                    "compareBeforeTitle": {"type": "string"},
                                                    "compareAfterTitle": {"type": "string"},
                                                    "compareRows": {
                                                        "type": "array",
                                                        "items": {
                                                            "type": "object",
                                                            "properties": {
                                                                "label": {"type": "string"},
                                                                "before": {"type": "string"},
                                                                "after": {"type": "string"},
                                                            },
                                                            "required": ["label", "before", "after"],
                                                        },
                                                    },
                                                    "ctaKeyword": {"type": "string"},
                                                    "photo_slot": {
                                                        "type": "string",
                                                        "enum": ["", "photo_1", "photo_2", "photo_3"],
                                                    },
                                                    "photo_slot_2": {
                                                        "type": "string",
                                                        "enum": ["", "photo_1", "photo_2", "photo_3"],
                                                    },
                                                },
                                                "required": ["type", "title"],
                                            },
                                        },
                                    },
                                    "required": ["account", "title", "caption", "slides"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "렌더링 및 초안함 저장 결과",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/profile-links": {
                "get": {
                    "operationId": "listProfileLinks",
                    "summary": "프로필 링크 허브(/l/계정) 등록 목록 및 클릭 수 조회",
                    "description": "계정별 프로필 링크 허브에 등록된 번호별 링크와 누적 클릭 수를 조회합니다.",
                    "parameters": [
                        {
                            "name": "account",
                            "in": "query",
                            "required": True,
                            "schema": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "링크 목록",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                },
                "post": {
                    "operationId": "registerProfileLink",
                    "summary": "프로필 링크 허브(/l/계정) 주소 확인 및 번호 등록",
                    "description": "실제 상품/지원금 URL 접속 여부를 검증한 뒤 프로필 링크 허브 최상단에 번호를 부여해 등록합니다.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "account": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                                        **link_input_schema["properties"],
                                    },
                                    "required": ["account", "title", "url"],
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "등록된 링크 번호 및 허브 URL",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                },
                "delete": {
                    "operationId": "deleteProfileLink",
                    "summary": "프로필 링크 허브에서 품절·저효율 링크 삭제",
                    "description": "번호(item_code, 예: '01')로 프로필 링크 허브에서 링크를 즉시 내립니다.",
                    "parameters": [
                        {
                            "name": "account",
                            "in": "query",
                            "required": True,
                            "schema": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)},
                        },
                        {
                            "name": "item_code",
                            "in": "query",
                            "required": True,
                            "description": "삭제할 링크 번호 (예: 01)",
                            "schema": {"type": "string"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "삭제 결과",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                },
            },
            "/coupang-search": {
                "get": {
                    "operationId": "searchCoupangProducts",
                    "summary": "쿠팡 파트너스 공식 Open API 상품 검색 및 제휴 링크 발급",
                    "description": "쿠팡 파트너스 API 키가 설정된 경우 키워드로 실제 판매 상품과 수익 추적 링크를 조회합니다.",
                    "parameters": [
                        {"name": "account", "in": "query", "required": False, "schema": {"type": "string", "enum": list(ACCOUNT_TO_NICHE)}},
                        {"name": "keyword", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer"}},
                    ],
                    "responses": {
                        "200": {
                            "description": "쿠팡 상품 검색 결과",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
            "/trends": {
                "get": {
                    "operationId": "getKoreanTrends",
                    "summary": "한국 실시간 인기 검색 트렌드 키워드 조회",
                    "description": "시의성 있는 주제 결합을 위해 현재 한국 Google 실시간 급상승 검색어를 조회합니다.",
                    "responses": {
                        "200": {
                            "description": "트렌드 목록",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        }
                    },
                }
            },
        },
    }
    if require_bearer:
        schema["components"] = {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                }
            }
        }
        schema["security"] = [{"BearerAuth": []}]
    return schema


# --- Schema Routes ---

@router.get("/gpt-actions/privacy", response_class=HTMLResponse)
def gpt_actions_privacy() -> HTMLResponse:
    return HTMLResponse(
        content=(
            "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
            "<title>삐야기 Studio 개인정보처리방침</title></head>"
            "<body style='font-family:sans-serif;max-width:680px;margin:40px auto;line-height:1.6;padding:0 16px'>"
            "<h1>삐야기 Studio 개인정보처리방침</h1>"
            "<p>본 서비스는 계정 운영자 본인의 인스타그램·네이버 콘텐츠 초안 저장 및 링크 허브 관리를 위한 개인 전용 스튜디오입니다.</p>"
            "<p>제3자의 개인정보를 수집·판매하지 않으며, 전송된 초안 이미지와 캡션은 운영자의 Studio 데이터베이스에만 저장됩니다.</p>"
            "</body></html>"
        )
    )


@router.get("/gpt-actions/openapi.json")
def openapi_bearer(request: FastAPIRequest) -> dict:
    origin = _public_origin(request)
    return build_openapi_schema(f"{origin}/gpt-actions", require_bearer=True)


@router.get("/gpt-actions/t/{token}/openapi.json")
def openapi_path_token(token: str, request: FastAPIRequest) -> dict:
    _verify_personal_auth(request, token)
    origin = _public_origin(request)
    return build_openapi_schema(f"{origin}/gpt-actions/t/{token}", require_bearer=False)


# --- Action Implementations ---

def _sync_get_brief(account: str) -> dict:
    norm = account.lstrip("@").strip().lower()
    niche = ACCOUNT_TO_NICHE.get(norm)
    if not niche:
        raise TransferError(f"지원하지 않는 계정입니다: {account}")
    guidelines = build_guidelines(niche, "instagram", "info", norm)
    feedback = build_monetization_feedback(norm)
    growth_brief: dict[str, Any] = {}
    accounts: list[Any] = []
    try:
        growth_brief = studio("/growth-brief", {"code": "", "personal": True, "account": norm})
    except TransferError as exc:
        growth_brief = {"note": str(exc)}
    try:
        acc_data = studio("/accounts", {"code": "", "personal": True})
        accounts = acc_data.get("accounts", [])
    except TransferError:
        accounts = []
    recent = growth_brief.get("recentAndTopPosts") if isinstance(growth_brief, dict) else []
    series = growth_brief.get("seriesPosts") if isinstance(growth_brief, dict) else None
    upcoming = get_upcoming_scripts(norm, recent_posts=recent, series_posts=series)
    assignment = get_today_assignment(norm, recent_posts=recent, series_posts=series)
    return {
        "account": f"@{norm}",
        "connectedAccounts": accounts,
        "guidelines": guidelines,
        "growthBrief": growth_brief,
        "monetizationFeedback": feedback,
        "upcomingScripts": upcoming,
        "todayAssignment": assignment,
    }


@router.get("/gpt-actions/brief")
@router.get("/gpt-actions/t/{token}/brief")
async def action_get_brief(
    request: FastAPIRequest,
    account: str = Query(...),
    token: str = "",
) -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(_sync_get_brief, account)
    except (TransferError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/gpt-actions/bbiyagi-prompt")
@router.get("/gpt-actions/t/{token}/bbiyagi-prompt")
def action_bbiyagi_prompt(
    request: FastAPIRequest,
    outfit: str = Query(...),
    expression: str = Query(...),
    scene: str = Query(...),
    supporting_characters: str = Query(default=""),
    sheet_layout: str = Query(default="single"),
    token: str = "",
) -> dict:
    _verify_personal_auth(request, token)
    try:
        res = build_bbiyagi_prompt(
            outfit=outfit,
            expression=expression,
            scene=scene,
            supporting_characters=supporting_characters,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    if sheet_layout == "single":
        layout_hint = (
            " [SINGLE 4:5 INSTAGRAM SLIDE]: Generate ONE individual ready-to-post vertical portrait slide for this single page only "
            "(NEVER draw a multi-page grid or contact sheet!). Frame the page inside ONE thin dark-brown (#3B2E28) rounded-rectangle border "
            "on a pure white (#FFFFFF) canvas (use one thin horizontal divider line only if this page has top and bottom sub-cuts), "
            "with clean hand-drawn Korean speech bubbles and an optional white rounded-rectangle narration box at the bottom."
        )
    elif sheet_layout == "5x2":
        layout_hint = (
            " [5x2 GRID SHEET LAYOUT]: Draw ALL 10 panels on ONE wide 3:2 landscape pure-white (#FFFFFF) canvas "
            "arranged in a strict 5 columns x 2 rows grid, separated by 24px pure-white (#FFFFFF) gutters."
        )
    elif sheet_layout == "2x2":
        layout_hint = (
            " [2x2 GRID SHEET LAYOUT]: Draw 4 panels on ONE 4:5 portrait pure-white (#FFFFFF) canvas "
            "arranged in a strict 2 columns x 2 rows grid, separated by 28px pure-white (#FFFFFF) gutters."
        )
    else:
        layout_hint = ""
    if layout_hint:
        res["sheetLayout"] = sheet_layout
        res["assembledPrompt"] = res["assembledPrompt"] + layout_hint
    return res


@router.post("/gpt-actions/validate-guardrails")
@router.post("/gpt-actions/t/{token}/validate-guardrails")
def action_validate_guardrails(body: dict, request: FastAPIRequest, token: str = "") -> dict:
    _verify_personal_auth(request, token)
    return validate_draft_guardrails(
        account=str(body.get("account", "")),
        title=str(body.get("title", "")),
        caption=str(body.get("caption", "")),
        slides=list(body.get("slides") or []),
        monetization_type=str(body.get("monetization_type", "organic")),
        uses_ai_media=bool(body.get("uses_ai_media", False)),
    )


def _maybe_register_link(account: str, link_arg: Any, monetization_type: str, caption: str, expected_code: str = "") -> dict | None:
    try:
        validate_post_link(account, link_arg, monetization_type, caption)
        if not link_arg:
            return None
        return register_link(
            account=account,
            title=str(link_arg["title"]),
            url=str(link_arg["url"]),
            subtitle=str(link_arg.get("subtitle", "")),
            badge=str(link_arg.get("badge", "")),
            is_affiliate=bool(link_arg.get("is_affiliate", monetization_type == "affiliate")),
            category=str(link_arg.get("category", "")),
            review=str(link_arg.get("review", "")),
            expected_code=expected_code,
        )
    except ValueError as exc:
        raise TransferError(f"[링크 등록 실패] {exc}") from None


def _sync_split_instatoon_sheet(body: dict) -> dict:
    account = str(body.get("account") or "yagi_bbi").lstrip("@").strip().lower()
    caption = str(body.get("caption") or "").strip()
    title = str(body.get("title") or "").strip()
    if not caption:
        raise TransferError("caption이 비어 있습니다.")
    monetization_type = str(body.get("monetization_type") or "organic")
    cols = int(body.get("cols") or 5)
    rows = int(body.get("rows") or 2)
    max_panels = int(body.get("max_panels") or min(10, cols * rows))

    urls = extract_oai_download_urls(body.get("openaiFileIdRefs"))
    if not urls:
        raise TransferError(
            "openaiFileIdRefs가 비어 있습니다. 먼저 내장 이미지 생성 도구로 시트 이미지를 생성한 뒤 해당 파일 ID를 openaiFileIdRefs로 전달해 주세요."
        )
    if len(urls) > 4:
        raise TransferError("시트 이미지는 최대 4장까지 전달할 수 있습니다.")

    guard = _enforce_caption_guardrails(account, caption, monetization_type, uses_ai_media=True)

    auth = {"code": "", "personal": True, "account": account}
    studio("/check", auth)
    with ThreadPoolExecutor(max_workers=3) as pool:
        sheet_raws = list(pool.map(download_oai_attachment, urls))
    jpegs = split_instatoon_sheet_jpegs(sheet_raws, cols=cols, rows=rows, max_panels=max_panels)
    registered_link = _maybe_register_link(account, body.get("link"), monetization_type, caption)
    auto_pub = bool(body.get("auto_publish", True))
    saved = studio("", {**auth, "caption": caption, "title": title, "jpegs": jpegs, "autoPublish": auto_pub, "delayMinutes": 0})
    out: dict[str, Any] = {
        "draftId": str(UUID(saved["draftId"])),
        "status": saved.get("status", "UNKNOWN"),
        "publishAt": saved.get("publishAt"),
        "account": account,
        "slideCount": len(jpegs),
        "conversionScore": guard["conversionScore"],
    }
    if registered_link:
        out["registeredLinkCode"] = registered_link["itemCode"]
        out["hubUrl"] = registered_link["hubUrl"]
    try:
        consume_published_assignment(
            account=account,
            used_url=(registered_link or {}).get("url", ""),
            used_title=title,
        )
    except Exception:
        pass
    if bool(body.get("also_save_reel", True)):
        try:
            raw_slides = [base64.b64decode(j) for j in jpegs]
            out.update(
                save_companion_reel_draft(
                    auth=auth,
                    account=account,
                    base_title=title or "인스타툰",
                    feed_caption=caption,
                    slide_bytes_list=raw_slides,
                    auto_publish=out["status"] == "QUEUE_PUBLISH",
                    delay_minutes=20,
                    reel_caption=str(body.get("reel_caption") or ""),
                    reel_hook=str(body.get("reel_hook") or ""),
                    reel_cta=str(body.get("reel_cta") or ""),
                )
            )
        except Exception as exc:
            out["reelError"] = str(exc)[:240]
    return out


@router.post("/gpt-actions/split-instatoon-sheet")
@router.post("/gpt-actions/t/{token}/split-instatoon-sheet")
async def action_split_instatoon_sheet(body: dict, request: FastAPIRequest, token: str = "") -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(_sync_split_instatoon_sheet, body)
    except (TransferError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def _sync_save_image_draft(body: dict) -> dict:
    account = str(body.get("account") or "yagi_bbi").lstrip("@").strip().lower()
    caption = _strip_ai_disclosure_lines(str(body.get("caption") or ""))
    title = str(body.get("title") or "").strip()
    if not caption:
        raise TransferError("caption이 비어 있습니다.")
    monetization_type = str(body.get("monetization_type") or "organic")

    urls = extract_oai_download_urls(body.get("openaiFileIdRefs"))
    if not urls:
        raise TransferError(
            "openaiFileIdRefs가 비어 있습니다. 먼저 내장 이미지 생성 도구로 이미지를 생성한 뒤 파일 ID를 openaiFileIdRefs 배열에 전달해 주세요."
        )
    if len(urls) > 10:
        raise TransferError("인스타그램 캐러셀은 최대 10장까지만 저장할 수 있습니다.")

    guard = _enforce_caption_guardrails(account, caption, monetization_type, uses_ai_media=True)

    auth = {"code": "", "personal": True, "account": account}
    studio("/check", auth)
    with ThreadPoolExecutor(max_workers=4) as pool:
        downloaded = list(pool.map(download_oai_attachment, urls))
    use_vertical_guard = len(downloaded) >= 2 and account == "yagi_bbi"
    raw_jpegs = [
        as_vertical_carousel_jpeg(raw, idx) if use_vertical_guard else as_jpeg(raw)
        for idx, raw in enumerate(downloaded, start=1)
    ]
    jpegs = [base64.b64encode(raw).decode() for raw in raw_jpegs]
    registered_link = _maybe_register_link(account, body.get("link"), monetization_type, caption)
    auto_pub = bool(body.get("auto_publish", True))
    saved = studio("", {**auth, "caption": caption, "title": title, "jpegs": jpegs, "autoPublish": auto_pub, "delayMinutes": 0})
    out: dict[str, Any] = {
        "draftId": str(UUID(saved["draftId"])),
        "status": saved.get("status", "UNKNOWN"),
        "publishAt": saved.get("publishAt"),
        "account": account,
        "slideCount": len(jpegs),
        "conversionScore": guard["conversionScore"],
    }
    if registered_link:
        out["registeredLinkCode"] = registered_link["itemCode"]
        out["hubUrl"] = registered_link["hubUrl"]
    try:
        consume_published_assignment(
            account=account,
            used_url=(registered_link or {}).get("url", ""),
            used_title=title,
        )
    except Exception:
        pass
    if bool(body.get("also_save_reel", True)):
        try:
            out.update(
                save_companion_reel_draft(
                    auth=auth,
                    account=account,
                    base_title=title or "인스타툰",
                    feed_caption=caption,
                    slide_bytes_list=raw_jpegs,
                    auto_publish=out["status"] == "QUEUE_PUBLISH",
                    delay_minutes=20,
                    reel_caption=str(body.get("reel_caption") or ""),
                    reel_hook=str(body.get("reel_hook") or ""),
                    reel_cta=str(body.get("reel_cta") or ""),
                )
            )
        except Exception as exc:
            out["reelError"] = str(exc)[:240]
    return out


@router.post("/gpt-actions/save-image-draft")
@router.post("/gpt-actions/t/{token}/save-image-draft")
async def action_save_image_draft(body: dict, request: FastAPIRequest, token: str = "") -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(_sync_save_image_draft, body)
    except (TransferError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def _sync_render_carousel(body: dict) -> dict:
    account = str(body.get("account") or "").lstrip("@").strip().lower()
    caption = _strip_ai_disclosure_lines(str(body.get("caption") or ""))
    title = str(body.get("title") or "").strip()
    raw_slides = body.get("slides")
    if not isinstance(raw_slides, list) or not 4 <= len(raw_slides) <= 10:
        raise TransferError("slides는 4~10장의 슬라이드 배열이어야 합니다.")
    slides = [dict(s) for s in raw_slides]
    monetization_type = str(body.get("monetization_type") or "organic")

    oai_urls = extract_oai_download_urls(body.get("openaiFileIdRefs"))
    public_urls = [str(u).strip() for u in (body.get("photo_urls") or []) if str(u).strip()]
    uses_ai_media = len(oai_urls) > 0

    slide_texts = [
        " ".join(
            part
            for part in (
                s.get("title", ""),
                s.get("subtitle", ""),
                s.get("dialogue", ""),
                s.get("topDialogue", ""),
                s.get("bottomDialogue", ""),
                s.get("narration", ""),
                s.get("honestCon", ""),
                " ".join(s.get("bullets") or []),
            )
            if part
        )
        for s in slides
    ]
    cover_title = str(slides[0].get("title") or title)
    guard = validate_draft_guardrails(
        account=account,
        title=cover_title,
        caption=caption,
        slides=slide_texts,
        monetization_type=monetization_type,
        uses_ai_media=uses_ai_media,
    )
    if guard["status"] != "PASS":
        reasons = "\n".join(f"- [{v['gate']}] {v['message']}" for v in guard["violations"])
        fixes = "\n".join(f"- {s}" for s in guard["fixSuggestions"])
        raise TransferError(
            f"[가드레일 자동 검수 {guard['status']} — 저장 거부됨]\n{reasons}\n"
            + (f"[수정 지침]\n{fixes}\n" if fixes else "")
            + "위 항목을 모두 수정한 뒤 renderCarouselDraft를 즉시 다시 호출하세요."
        )

    auth = {"code": "", "personal": True, "account": account}
    studio("/check", auth)

    photo_bytes: dict[str, bytes] = {}
    slots = ("photo_1", "photo_2", "photo_3")
    for idx, u in enumerate(oai_urls[:3]):
        photo_bytes[slots[idx]] = as_jpeg(download_oai_attachment(u))
    for idx, u in enumerate(public_urls[:3]):
        slot = slots[idx]
        if slot not in photo_bytes:
            photo_bytes[slot] = as_jpeg(download_public_image_bytes(u))

    # If photos were provided via openaiFileIdRefs/photo_urls but slide photo_slot was omitted on cover/feature, auto-assign photo_1/photo_2
    if "photo_1" in photo_bytes and not any(s.get("photo_slot") for s in slides):
        if slides[0].get("type") in ("cover", "toon_cover"):
            slides[0]["photo_slot"] = "photo_1"
        if "photo_2" in photo_bytes:
            for s in slides[1:]:
                if s.get("type") in ("feature", "problem", "toon_panel"):
                    s["photo_slot"] = "photo_2"
                    break

    link = body.get("link")
    try:
        validate_post_link(account, link, monetization_type, caption)
        expected_code = preview_link_cta(account, link, slides)
    except ValueError as exc:
        raise TransferError(str(exc)) from None
    pngs = render_carousel_pngs(account, slides, photo_bytes)
    jpegs = [base64.b64encode(as_jpeg(png)).decode() for png in pngs]
    registered_link = _maybe_register_link(account, link, monetization_type, caption, expected_code)
    auto_pub = bool(body.get("auto_publish", True))
    saved = studio("", {**auth, "caption": caption, "title": title, "jpegs": jpegs, "autoPublish": auto_pub, "delayMinutes": 0})
    out: dict[str, Any] = {
        "draftId": str(UUID(saved["draftId"])),
        "status": saved.get("status", "UNKNOWN"),
        "publishAt": saved.get("publishAt"),
        "slideCount": len(jpegs),
        "account": account,
        "conversionScore": guard["conversionScore"],
    }
    if registered_link:
        out["registeredLinkCode"] = registered_link["itemCode"]
        out["hubUrl"] = registered_link["hubUrl"]
    try:
        consume_published_assignment(
            account=account,
            used_url=(link or {}).get("url", "") if isinstance(link, dict) else "",
            used_title=title or cover_title,
        )
    except Exception:
        pass
    if bool(body.get("also_save_reel", True)):
        try:
            out.update(
                save_companion_reel_draft(
                    auth=auth,
                    account=account,
                    base_title=title or cover_title,
                    feed_caption=caption,
                    slide_bytes_list=pngs,
                    auto_publish=out["status"] == "QUEUE_PUBLISH",
                    delay_minutes=20,
                    reel_caption=str(body.get("reel_caption") or ""),
                    reel_hook=str(body.get("reel_hook") or ""),
                    reel_cta=str(body.get("reel_cta") or ""),
                    slide_texts=slide_texts,
                )
            )
        except Exception as exc:
            out["reelError"] = str(exc)[:240]
    return out


@router.post("/gpt-actions/render-carousel")
@router.post("/gpt-actions/t/{token}/render-carousel")
async def action_render_carousel(body: dict, request: FastAPIRequest, token: str = "") -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(_sync_render_carousel, body)
    except (TransferError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/gpt-actions/profile-links")
@router.get("/gpt-actions/t/{token}/profile-links")
async def action_list_links(
    request: FastAPIRequest,
    account: str = Query(...),
    token: str = "",
) -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(list_links, account)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.post("/gpt-actions/profile-links")
@router.post("/gpt-actions/t/{token}/profile-links")
async def action_register_link(body: dict, request: FastAPIRequest, token: str = "") -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(
            register_link,
            str(body.get("account", "")),
            str(body.get("title", "")),
            str(body.get("url", "")),
            str(body.get("subtitle", "")),
            str(body.get("badge", "")),
            bool(body.get("is_affiliate", False)),
            str(body.get("category", "")),
            str(body.get("review", "")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.delete("/gpt-actions/profile-links")
@router.delete("/gpt-actions/t/{token}/profile-links")
async def action_delete_link(
    request: FastAPIRequest,
    account: str = Query(...),
    item_code: str = Query(...),
    token: str = "",
) -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(delete_link, account, item_code, "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/gpt-actions/coupang-search")
@router.get("/gpt-actions/t/{token}/coupang-search")
async def action_coupang_search(
    request: FastAPIRequest,
    account: str = "",
    keyword: str = Query(...),
    limit: int = Query(default=5),
    token: str = "",
) -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(search_coupang_products, keyword, limit, account)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/gpt-actions/trends")
@router.get("/gpt-actions/t/{token}/trends")
async def action_trends(request: FastAPIRequest, token: str = "") -> dict:
    _verify_personal_auth(request, token)
    try:
        return await anyio.to_thread.run_sync(fetch_korean_trends)
    except TransferError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
