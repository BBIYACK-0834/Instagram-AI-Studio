"""Self-hosted Instagram profile link hub (/l/{account}), live URL verifier, and Coupang Partners API."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import html as html_lib
import ipaddress
import json
import os
from pathlib import Path
import socket
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

_STORE_LOCK = threading.Lock()

ACCOUNT_HUB_META = {
    "home.pick_kr": {
        "handle": "@home.pick_kr",
        "title": "살림집",
        "bio": "자취·생활 꿀템 정리 노트",
        "bg": "#F6F4EF",
        "card": "#FFFFFF",
        "border": "#E3DDD2",
        "text": "#1C1B19",
        "muted": "#6B655E",
        "accent": "#2D5A4C",
        "accentText": "#FAF9F5",
        "notice": "일부 링크는 쿠팡 파트너스 활동의 일환으로 이에 따른 일정액의 수수료를 제공받습니다.",
    },
    "don.zip_kr": {
        "handle": "@don.zip_kr",
        "title": "머니집",
        "bio": "놓치면 손해 보는 지원금·재테크·절약 공식 링크 모음",
        "bg": "#F7F9FC",
        "card": "#FFFFFF",
        "border": "#DCE4EE",
        "text": "#0F172A",
        "muted": "#475569",
        "accent": "#1D4ED8",
        "accentText": "#FFFFFF",
        "notice": "공식 신청처 및 제휴 링크 모음입니다. 지원금 자격과 마감일은 공식 사이트에서 최종 확인해 주세요.",
    },
    "yagi_bbi": {
        "handle": "@yagi_bbi",
        "title": "삐야기 현실 생존툰",
        "bio": "알바·직장·자취 공감툰 & 추천 링크",
        "bg": "#FFFDF7",
        "card": "#FFFFFF",
        "border": "#3A2B22",
        "text": "#261E19",
        "muted": "#6B5E54",
        "accent": "#E85D4A",
        "accentText": "#FFFFFF",
        "notice": "삐야기 공식 링크 허브입니다.",
    },
}

# Public Korean e-commerce & gov domains that sometimes return 403/405 to automated HEAD requests while valid.
BOT_GUARDED_DOMAINS = (
    "coupang.com",
    "gov.kr",
    "go.kr",
    "korea-pass.kr",
    "naver.com",
    "smartstore.naver.com",
)


def _store_path() -> Path:
    root = Path(os.getenv("STUDIO_MEDIA_ROOT", "/tmp/studio-media"))
    return root / "link-hub.json"


def _load_store() -> dict:
    path = _store_path()
    if not path.is_file():
        return {"accounts": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"accounts": {}}


def _save_store(data: dict) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def normalize_account(account: str) -> str:
    norm = account.lstrip("@").strip().lower()
    if norm not in ACCOUNT_HUB_META:
        raise ValueError(f"지원하지 않는 계정입니다: {account} (허용: home.pick_kr, don.zip_kr, yagi_bbi)")
    return norm


def public_hub_url(account: str) -> str:
    norm = normalize_account(account)
    origin = os.getenv("STUDIO_PUBLIC_ORIGIN", "").rstrip("/")
    if not origin:
        domain = os.getenv("STUDIO_DOMAIN", "bbiyagi-studio.duckdns.org").strip()
        origin = f"https://{domain}"
    return f"{origin}/l/{norm}"


def _assert_public_https_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("https:// 형식의 공개 웹 주소만 등록할 수 있습니다.")
    if len(url) > 2048:
        raise ValueError("URL이 너무 깁니다 (최대 2048자).")
    host = parsed.hostname.lower()
    if host in ("localhost", "backend", "db", "ai", "frontend", "gateway") or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("내부 네트워크 주소는 등록할 수 없습니다.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"도메인 주소를 찾을 수 없습니다: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError("사설/로컬 IP 주소는 등록할 수 없습니다.")
    return url.strip()


def verify_live_url(url: str) -> dict:
    clean_url = _assert_public_https_url(url)
    host = (urlsplit(clean_url).hostname or "").lower()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    for method in ("HEAD", "GET"):
        req = Request(clean_url, headers=headers, method=method)
        try:
            with urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 400:
                    return {"reachable": True, "httpStatus": resp.status, "finalUrl": resp.geturl()}
        except HTTPError as exc:
            if exc.code in (403, 405, 429) and any(host == d or host.endswith("." + d) for d in BOT_GUARDED_DOMAINS):
                return {"reachable": True, "httpStatus": exc.code, "finalUrl": clean_url, "note": "bot_guarded_known_domain"}
            if method == "HEAD" and exc.code in (403, 405):
                continue
            raise ValueError(f"링크 접속 확인 실패 (HTTP {exc.code}): 실제 존재하는 페이지 URL인지 확인해 주세요.") from None
        except (URLError, TimeoutError, OSError):
            if method == "HEAD":
                continue
            raise ValueError("링크 서버에 연결할 수 없습니다. 실제 접속 가능한 URL인지 확인해 주세요.") from None
    raise ValueError("링크 유효성을 확인할 수 없습니다.")


def register_link(
    account: str,
    title: str,
    url: str,
    subtitle: str = "",
    badge: str = "",
    is_affiliate: bool = False,
) -> dict:
    norm = normalize_account(account)
    verification = verify_live_url(url)
    clean_url = url.strip()
    now_iso = datetime.now(timezone.utc).isoformat()

    with _STORE_LOCK:
        store = _load_store()
        accounts = store.setdefault("accounts", {})
        items: list[dict] = accounts.setdefault(norm, [])

        # Deduplicate by URL: if same URL already exists, update metadata and bump to top.
        existing = next((it for it in items if it.get("url") == clean_url), None)
        if existing:
            existing["title"] = title.strip()
            existing["subtitle"] = subtitle.strip()
            existing["badge"] = badge.strip()
            existing["isAffiliate"] = bool(is_affiliate)
            existing["updatedAt"] = now_iso
            items.remove(existing)
            items.insert(0, existing)
            target = existing
        else:
            next_num = max((int(it.get("number", 0)) for it in items), default=0) + 1
            target = {
                "id": uuid4().hex[:10],
                "number": next_num,
                "code": f"{next_num:02d}",
                "title": title.strip(),
                "subtitle": subtitle.strip(),
                "badge": badge.strip(),
                "url": clean_url,
                "isAffiliate": bool(is_affiliate),
                "clicks": 0,
                "createdAt": now_iso,
                "updatedAt": now_iso,
            }
            items.insert(0, target)
            # Keep newest 50 links per account
            del items[50:]

        _save_store(store)

    hub = public_hub_url(norm)
    code = target["code"]
    return {
        "account": f"@{norm}",
        "itemId": target["id"],
        "itemCode": code,
        "title": target["title"],
        "url": target["url"],
        "hubUrl": hub,
        "ctaButtonText": f"프로필 링크 [{code}번] 바로 보기",
        "verification": verification,
    }


def list_links(account: str) -> dict:
    norm = normalize_account(account)
    with _STORE_LOCK:
        store = _load_store()
        items = list(store.get("accounts", {}).get(norm, []))
    return {
        "account": f"@{norm}",
        "hubUrl": public_hub_url(norm),
        "count": len(items),
        "items": items,
    }


def record_click_and_get_url(account: str, item_id: str) -> str | None:
    norm = normalize_account(account)
    with _STORE_LOCK:
        store = _load_store()
        items = store.get("accounts", {}).get(norm, [])
        for item in items:
            if item.get("id") == item_id:
                item["clicks"] = int(item.get("clicks", 0)) + 1
                _save_store(store)
                return item.get("url")
    return None


def render_hub_html(account: str) -> str:
    norm = normalize_account(account)
    meta = ACCOUNT_HUB_META[norm]
    data = list_links(norm)
    items = data["items"]

    cards_html = ""
    if not items:
        cards_html = "<div class='empty'>아직 등록된 링크가 없습니다. 곧 업데이트될 예정입니다.</div>"
    else:
        for item in items:
            badge = f"<span class='badge'>{html_lib.escape(item['badge'])}</span>" if item.get("badge") else ""
            sub = f"<div class='sub'>{html_lib.escape(item['subtitle'])}</div>" if item.get("subtitle") else ""
            go_href = f"/l/{norm}/go/{html_lib.escape(item['id'])}"
            cards_html += (
                f"<a class='card' href='{go_href}' rel='noopener noreferrer'>"
                f"<div class='num'>{html_lib.escape(item['code'])}</div>"
                f"<div class='info'>"
                f"<div class='top-row'>{badge}</div>"
                f"<div class='title'>{html_lib.escape(item['title'])}</div>{sub}"
                f"</div>"
                f"<div class='arrow'>&rarr;</div>"
                f"</a>"
            )

    banner_html = os.getenv("COUPANG_BANNER_HTML", "").strip()
    banner_block = f"<section class='banner'>{banner_html}</section>" if (banner_html and norm == "home.pick_kr") else ""

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{html_lib.escape(meta['title'])} ({html_lib.escape(meta['handle'])})</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    min-height: 100vh;
    background: {meta['bg']};
    color: {meta['text']};
    font-family: 'Noto Sans CJK KR', -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', sans-serif;
    padding: 36px 18px 56px;
    display: flex;
    justify-content: center;
  }}
  .wrap {{ width: 100%; max-width: 480px; display: flex; flex-direction: column; gap: 22px; }}
  .header {{ text-align: center; padding: 12px 6px 8px; display: flex; flex-direction: column; gap: 8px; }}
  .handle {{ font-size: 13px; font-weight: 700; letter-spacing: 0.04em; color: {meta['accent']}; }}
  h1 {{ font-size: 26px; font-weight: 800; letter-spacing: -0.03em; }}
  .bio {{ font-size: 14px; color: {meta['muted']}; line-height: 1.5; }}
  .list {{ display: flex; flex-direction: column; gap: 12px; }}
  .card {{
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 18px 18px;
    border-radius: 16px;
    background: {meta['card']};
    border: 1.5px solid {meta['border']};
    text-decoration: none;
    color: inherit;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
    transition: transform 0.12s ease, border-color 0.12s ease;
  }}
  .card:active {{ transform: scale(0.985); }}
  .num {{
    flex-shrink: 0;
    width: 42px;
    height: 42px;
    border-radius: 12px;
    background: {meta['accent']};
    color: {meta['accentText']};
    font-size: 15px;
    font-weight: 800;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .info {{ flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }}
  .badge {{
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    color: {meta['accent']};
    margin-bottom: 2px;
  }}
  .title {{ font-size: 16px; font-weight: 700; line-height: 1.35; word-break: keep-all; }}
  .sub {{ font-size: 13px; color: {meta['muted']}; line-height: 1.4; word-break: keep-all; }}
  .arrow {{ font-size: 18px; font-weight: 700; color: {meta['muted']}; padding-left: 4px; }}
  .empty {{
    text-align: center;
    padding: 40px 20px;
    border-radius: 16px;
    background: {meta['card']};
    border: 1px dashed {meta['border']};
    color: {meta['muted']};
    font-size: 14px;
  }}
  .banner {{ display: flex; justify-content: center; overflow: hidden; border-radius: 12px; }}
  .cross-nav {{
    display: flex;
    justify-content: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 6px;
  }}
  .cross-nav a {{
    font-size: 12px;
    font-weight: 600;
    color: {meta['muted']};
    text-decoration: none;
    padding: 6px 12px;
    border-radius: 999px;
    border: 1px solid {meta['border']};
    background: {meta['card']};
  }}
  .notice {{
    margin-top: 4px;
    font-size: 12px;
    line-height: 1.55;
    color: {meta['muted']};
    text-align: center;
    padding: 0 12px;
  }}
</style>
</head>
<body>
  <main class="wrap">
    <header class="header">
      <div class="handle">{html_lib.escape(meta['handle'])}</div>
      <h1>{html_lib.escape(meta['title'])}</h1>
      <p class="bio">{html_lib.escape(meta['bio'])}</p>
    </header>
    <section class="list">{cards_html}</section>
    {banner_block}
    <nav class="cross-nav">
      <a href="/l/home.pick_kr">살림집</a>
      <a href="/l/don.zip_kr">머니집</a>
      <a href="/l/yagi_bbi">삐야기</a>
    </nav>
    <p class="notice">{html_lib.escape(meta['notice'])}</p>
  </main>
</body>
</html>"""


def render_hub_index_html() -> str:
    cards = ""
    for key in ("home.pick_kr", "don.zip_kr", "yagi_bbi"):
        m = ACCOUNT_HUB_META[key]
        cards += (
            f"<a class='card' href='/l/{key}'>"
            f"<div class='dot' style='background:{m['accent']}'></div>"
            f"<div class='info'><div class='handle'>{html_lib.escape(m['handle'])}</div>"
            f"<div class='title'>{html_lib.escape(m['title'])}</div>"
            f"<div class='bio'>{html_lib.escape(m['bio'])}</div></div>"
            f"<div class='arrow'>&rarr;</div></a>"
        )
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>삐야기 스튜디오 링크 허브</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ min-height: 100vh; background: #F6F4EF; color: #1C1B19; font-family: 'Noto Sans CJK KR', sans-serif; padding: 44px 18px; display: flex; justify-content: center; }}
  .wrap {{ width: 100%; max-width: 480px; display: flex; flex-direction: column; gap: 18px; }}
  h1 {{ text-align: center; font-size: 24px; font-weight: 800; margin-bottom: 8px; }}
  .card {{ display: flex; align-items: center; gap: 14px; padding: 20px; border-radius: 16px; background: #FFF; border: 1.5px solid #E3DDD2; text-decoration: none; color: inherit; }}
  .dot {{ width: 14px; height: 48px; border-radius: 999px; flex-shrink: 0; }}
  .info {{ flex: 1; display: flex; flex-direction: column; gap: 3px; }}
  .handle {{ font-size: 12px; font-weight: 700; color: #6B655E; }}
  .title {{ font-size: 17px; font-weight: 800; }}
  .bio {{ font-size: 13px; color: #6B655E; }}
  .arrow {{ font-size: 18px; font-weight: 700; color: #6B655E; }}
</style>
</head>
<body>
  <main class="wrap">
    <h1>공식 링크 허브</h1>
    {cards}
  </main>
</body>
</html>"""


def search_coupang_products(keyword: str, limit: int = 5) -> dict:
    access_key = os.getenv("COUPANG_ACCESS_KEY", "").strip()
    secret_key = os.getenv("COUPANG_SECRET_KEY", "").strip()
    if not access_key or not secret_key:
        return {
            "configured": False,
            "message": (
                "COUPANG_ACCESS_KEY / COUPANG_SECRET_KEY가 아직 서버 .env에 설정되지 않았습니다. "
                "쿠팡 파트너스 API 키 발급 전에는 사용자가 제공한 상품 링크나 공개 URL을 "
                "register_profile_link 도구로 직접 등록해 주세요."
            ),
            "products": [],
        }

    limit = max(1, min(int(limit), 10))
    path = "/v2/providers/affiliate_open_api/apis/openapi/v1/products/search"
    query = urlencode({"keyword": keyword.strip(), "limit": limit}, quote_via=quote)
    signed_date = datetime.now(timezone.utc).strftime("%y%m%dT%H%M%SZ")
    message = f"{signed_date}GET{path}{query}"
    signature = hmac.new(secret_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    auth_header = f"CEA algorithm=HmacSHA256, access-key={access_key}, signed-date={signed_date}, signature={signature}"

    url = f"https://api-gateway.coupang.com{path}?{query}"
    req = Request(url, headers={"Authorization": auth_header, "Content-Type": "application/json;charset=UTF-8"})
    try:
        with urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise ValueError(f"쿠팡 파트너스 API 조회에 실패했습니다: {exc}") from None

    raw_products = (payload.get("data") or {}).get("productData") or []
    products = []
    for p in raw_products[:limit]:
        products.append({
            "productId": str(p.get("productId", "")),
            "productName": str(p.get("productName", ""))[:160],
            "productPrice": p.get("productPrice"),
            "isRocket": bool(p.get("isRocket", False)),
            "isFreeShipping": bool(p.get("isFreeShipping", False)),
            "productImage": str(p.get("productImage", "")),
            "affiliateUrl": str(p.get("productUrl", "")),
        })
    return {
        "configured": True,
        "keyword": keyword.strip(),
        "count": len(products),
        "products": products,
    }
