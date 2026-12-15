import base64
import hmac
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs
from urllib.request import urlopen
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from gpt_actions import router as gpt_actions_router
from link_hub import build_monetization_feedback, record_click_and_get_url, render_hub_html, render_hub_index_html
from upcoming_queue import attach_coupang_link, clear_coupang_link, get_upcoming_scripts, replace_upcoming_card
from work_mcp import (
    MAX_DIRECT_UPLOAD,
    DraftImageError,
    TransferError,
    as_jpeg,
    encode_attachment,
    lite_manager,
    manager,
    personal_authorized,
)


@asynccontextmanager
async def lifespan(_app):
    async with manager.run(), lite_manager.run():
        yield


app = FastAPI(title="Instagram AI Studio Worker", version="0.5.0", lifespan=lifespan)
app.include_router(gpt_actions_router)


class McpTransport:
    def __init__(self, session_manager, base_path: str = "/mcp"):
        self.session_manager = session_manager
        self.base_path = base_path
        self.token_prefix = f"{base_path}/t/"

    async def __call__(self, scope, receive, send):
        personal_key = os.getenv("STUDIO_MCP_PERSONAL_TOKEN", "")
        authorized = False
        raw_path = scope.get("path", "")
        path_token = ""
        if raw_path.startswith(self.token_prefix):
            path_token = raw_path[len(self.token_prefix):].strip("/")
            scope = {**scope, "path": self.base_path}
        if personal_key:
            headers = dict(scope.get("headers") or [])
            auth = headers.get(b"authorization", b"").decode("latin-1").strip()
            token = ""
            if auth.lower().startswith("bearer "):
                token = auth[7:].strip()
            elif path_token:
                token = path_token
            else:
                qs = parse_qs(scope.get("query_string", b"").decode("latin-1"))
                token = (qs.get("token") or [""])[0].strip()
            if token:
                authorized = hmac.compare_digest(personal_key, token)
        token_ctx = personal_authorized.set(authorized)
        try:
            await self.session_manager.handle_request(scope, receive, send)
        finally:
            personal_authorized.reset(token_ctx)


app.add_route("/mcp", McpTransport(manager, "/mcp"), methods=["GET", "POST", "DELETE"])
app.add_route("/mcp/t/{token}", McpTransport(manager, "/mcp"), methods=["GET", "POST", "DELETE"])
app.add_route("/mcp-lite", McpTransport(lite_manager, "/mcp-lite"), methods=["GET", "POST", "DELETE"])
app.add_route("/mcp-lite/t/{token}", McpTransport(lite_manager, "/mcp-lite"), methods=["GET", "POST", "DELETE"])

MEDIA_ROOT = Path(os.getenv("STUDIO_MEDIA_ROOT", "/tmp/studio-media"))


def internal(x_studio_worker: str = Header(default="")) -> None:
    key = os.getenv("STUDIO_WORKER_KEY", "")
    if not key or not hmac.compare_digest(key, x_studio_worker):
        raise HTTPException(404)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "up"}


@app.post("/link-summary", dependencies=[Depends(internal)])
def link_summary(payload: dict[str, str]) -> dict:
    try:
        report = build_monetization_feedback(payload["username"])
    except ValueError:
        return {"supported": False}
    return {
        "supported": True,
        "clicks": report["totalClicks"],
        "links": report["totalLinks"],
        "affiliateLinks": report["affiliateLinks"],
        "affiliateClicks": report["affiliateClicks"],
        "coupangSearchConfigured": report["coupangSearchConfigured"],
        "top": next((item for item in report["topPerformingLinks"] if item["clicks"] > 0), None),
    }


@app.post("/upcoming-scripts", dependencies=[Depends(internal)])
def upcoming_scripts(payload: dict) -> dict:
    username = str(payload.get("username") or "")
    recent_posts = payload.get("recentPosts") if isinstance(payload.get("recentPosts"), list) else []
    series_posts = payload.get("seriesPosts") if isinstance(payload.get("seriesPosts"), list) else None
    return get_upcoming_scripts(username, recent_posts=recent_posts, series_posts=series_posts)


@app.post("/upcoming-scripts/link", dependencies=[Depends(internal)])
def upcoming_scripts_link(payload: dict) -> dict:
    username = str(payload.get("username") or "")
    card_id = str(payload.get("cardId") or "")
    url = str(payload.get("url") or "").strip()
    title = str(payload.get("title") or "").strip()
    try:
        if not url:
            return clear_coupang_link(username, card_id)
        return attach_coupang_link(username, card_id, url, title)
    except ValueError as exc:
        msg = str(exc)
        code = "upcoming_card_not_found" if "찾을 수 없습니다" in msg else "invalid_coupang_partner_url"
        raise HTTPException(422, code) from None


@app.post("/upcoming-scripts/replace", dependencies=[Depends(internal)])
def upcoming_scripts_replace(payload: dict) -> dict:
    username = str(payload.get("username") or "")
    card_id = str(payload.get("cardId") or "")
    recent_posts = payload.get("recentPosts") if isinstance(payload.get("recentPosts"), list) else []
    try:
        return replace_upcoming_card(username, card_id, recent_posts=recent_posts)
    except ValueError as exc:
        msg = str(exc)
        code = "upcoming_card_not_found" if "찾을 수 없습니다" in msg else "upcoming_replace_not_supported"
        raise HTTPException(422, code) from None


@app.get("/l", response_class=HTMLResponse)
@app.get("/l/", response_class=HTMLResponse)
def profile_link_index():
    return HTMLResponse(content=render_hub_index_html())


@app.get("/l/{account}", response_class=HTMLResponse)
def profile_link_hub(account: str):
    try:
        return HTMLResponse(content=render_hub_html(account))
    except ValueError:
        raise HTTPException(404) from None


@app.get("/l/{account}/go/{item_id}")
def profile_link_go(account: str, item_id: str):
    try:
        target = record_click_and_get_url(account, item_id)
    except ValueError:
        raise HTTPException(404) from None
    if not target:
        raise HTTPException(404)
    return RedirectResponse(url=target, status_code=302)


def asset_file(run_id: UUID, filename: str) -> Path:
    if filename not in {"reel.mp4", *(f"page-{i}.jpg" for i in range(1, 9))}:
        raise HTTPException(404)
    target = MEDIA_ROOT / str(run_id) / filename
    if not target.is_file():
        raise HTTPException(404)
    return target


@app.get("/assets/{run_id}/{filename}", dependencies=[Depends(internal)])
def asset(run_id: UUID, filename: str):
    path = asset_file(run_id, filename)
    return FileResponse(path, media_type="video/mp4" if filename.endswith(".mp4") else "image/jpeg")


@app.post("/normalize-work-image", dependencies=[Depends(internal)])
def normalize_work_image(body: dict) -> dict:
    image = body.get("image")
    if not isinstance(image, str) or not image:
        raise HTTPException(422, "invalid_work_image")
    if len(image) > ((MAX_DIRECT_UPLOAD + 2) // 3) * 4:
        raise HTTPException(422, "work_image_too_large")
    try:
        raw = base64.b64decode(image, validate=True)
    except ValueError:
        raise HTTPException(422, "invalid_work_image") from None
    if len(raw) > MAX_DIRECT_UPLOAD:
        raise HTTPException(422, "work_image_too_large")
    try:
        data = as_jpeg(raw)
    except DraftImageError as error:
        raise HTTPException(422, error.code) from None
    return {"jpeg": base64.b64encode(data).decode()}


@app.post("/import-work-attachments", dependencies=[Depends(internal)])
def import_work_attachments(body: dict) -> dict:
    urls = body.get("urls")
    if not isinstance(urls, list) or not 1 <= len(urls) <= 10:
        raise HTTPException(422, "invalid_work_image_count")
    if any(not isinstance(url, str) or not url or len(url) > 8192 for url in urls):
        raise HTTPException(422, "invalid_work_image")
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            return {"jpegs": list(pool.map(encode_attachment, urls))}
    except DraftImageError as error:
        raise HTTPException(422, error.code) from None
    except TransferError:
        raise HTTPException(422, "work_attachment_unavailable") from None


@app.post("/delivery/{run_id}/{filename}", dependencies=[Depends(internal)])
def delivery(run_id: UUID, filename: str, body: dict) -> dict:
    from google.cloud import storage

    jpeg = body.get("jpeg")
    if jpeg is not None:
        if filename != "page-1.jpg" or not isinstance(jpeg, str) or len(jpeg) > 5_592_408:
            raise HTTPException(422, "invalid_work_image")
        try:
            image_bytes = base64.b64decode(jpeg, validate=True)
        except ValueError:
            raise HTTPException(422, "invalid_work_image") from None
        if not image_bytes.startswith(b"\xff\xd8") or len(image_bytes) > 4_194_304:
            raise HTTPException(422, "invalid_work_image")
    else:
        path = asset_file(run_id, filename)
    bucket = os.getenv("STUDIO_GCS_BUCKET", "")
    if not bucket:
        raise HTTPException(503, "gcs_not_configured")
    try:
        blob = storage.Client().bucket(bucket).blob(f"instagram-studio/{run_id}/{filename}")
        mime = "video/mp4" if filename.endswith(".mp4") else "image/jpeg"
        if jpeg is not None:
            blob.upload_from_string(image_bytes, content_type=mime, timeout=60)
        else:
            blob.upload_from_filename(str(path), content_type=mime, timeout=60)
        return {"url": blob.generate_signed_url(expiration=timedelta(hours=2), method="GET", version="v4")}
    except Exception:
        raise HTTPException(502, "gcs_delivery_failed") from None


@app.get("/trends", dependencies=[Depends(internal)])
def korean_trends() -> dict:
    from xml.etree import ElementTree
    from urllib.parse import urlencode
    try:
        with urlopen("https://trends.google.com/trending/rss?geo=KR", timeout=12) as response:
            tree = ElementTree.fromstring(response.read(1_000_000))
        items = []
        for node in tree.findall("./channel/item")[:30]:
            title = (node.findtext("title") or "").strip()
            date = node.findtext("pubDate") or ""
            if title:
                items.append({"title": title[:160], "category": "한국 검색 트렌드", "kind": "GOOGLE_KR",
                              "url": "https://trends.google.com/trending?" + urlencode({"geo": "KR"}),
                              "notes": date[:100]})
        return {"items": items}
    except (URLError, TimeoutError, ElementTree.ParseError):
        raise HTTPException(502, "trends_unavailable") from None
