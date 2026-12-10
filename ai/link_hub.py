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
        "monogram": "H",
        "title": "살림집",
        "bio": "자취·생활에서 진짜 잘 쓴 꿀템만 골라 모았어요",
        "bg": "#F5F2EC",
        "bgGlow": "rgba(45, 90, 76, 0.10)",
        "card": "#FFFFFF",
        "border": "#E6E0D6",
        "text": "#191816",
        "muted": "#726B62",
        "accent": "#265345",
        "accentSoft": "rgba(38, 83, 69, 0.09)",
        "accentText": "#FAF9F5",
        "ctaLabel": "보러가기",
        "notice": "일부 링크는 쿠팡 파트너스 활동의 일환으로 이에 따른 일정액의 수수료를 제공받습니다.",
    },
    "don.zip_kr": {
        "handle": "@don.zip_kr",
        "monogram": "D",
        "title": "머니집",
        "bio": "놓치면 손해 보는 지원금·환급금·생활절약 공식 링크",
        "bg": "#F4F7FB",
        "bgGlow": "rgba(29, 78, 216, 0.10)",
        "card": "#FFFFFF",
        "border": "#DFE7F2",
        "text": "#0F172A",
        "muted": "#52627A",
        "accent": "#1D4ED8",
        "accentSoft": "rgba(29, 78, 216, 0.09)",
        "accentText": "#FFFFFF",
        "ctaLabel": "신청하기",
        "notice": "공식 신청처 및 제휴 링크 모음입니다. 지원금 자격과 마감일은 공식 사이트에서 최종 확인해 주세요.",
    },
    "yagi_bbi": {
        "handle": "@yagi_bbi",
        "monogram": "B",
        "title": "삐야기",
        "bio": "알바·직장·자취 현실 생존툰 & 추천 링크",
        "bg": "#FFFBF2",
        "bgGlow": "rgba(232, 93, 74, 0.12)",
        "card": "#FFFFFF",
        "border": "#EFE4D1",
        "text": "#241C17",
        "muted": "#76685C",
        "accent": "#E85D4A",
        "accentSoft": "rgba(232, 93, 74, 0.10)",
        "accentText": "#FFFFFF",
        "ctaLabel": "보러가기",
        "notice": "삐야기 공식 링크 모음입니다.",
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

BLOCKED_AFFILIATE_SHORTENERS = (
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "me2.do",
    "han.gl",
    "vo.la",
    "url.kr",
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
    category: str = "",
    review: str = "",
) -> dict:
    norm = normalize_account(account)
    clean_url = url.strip()
    if is_affiliate:
        host = (urlsplit(clean_url).hostname or "").lower()
        if any(host == s or host.endswith("." + s) for s in BLOCKED_AFFILIATE_SHORTENERS):
            raise ValueError(
                f"제휴 링크에는 외부 단축 URL({host})을 사용할 수 없습니다. "
                "쿠팡 파트너스 원본 링크(https://link.coupang.com/...)를 그대로 넣어 주세요."
            )
    verification = verify_live_url(clean_url)
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_cat = category.strip()[:20]
    clean_review = review.strip()[:120]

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
            if clean_cat:
                existing["category"] = clean_cat
            if clean_review:
                existing["review"] = clean_review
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
                "category": clean_cat,
                "review": clean_review,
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


def delete_link(account: str, item_code: str = "", item_id: str = "") -> dict:
    norm = normalize_account(account)
    code_clean = item_code.strip().lstrip("#").replace("NO.", "").replace("번", "").zfill(2) if item_code.strip() else ""
    id_clean = item_id.strip()
    if not code_clean and not id_clean:
        raise ValueError("삭제할 링크의 item_code(예: '01') 또는 item_id를 지정해 주세요.")
    with _STORE_LOCK:
        store = _load_store()
        items: list[dict] = store.get("accounts", {}).get(norm, [])
        removed = None
        for idx, item in enumerate(items):
            if (id_clean and item.get("id") == id_clean) or (code_clean and item.get("code") == code_clean):
                removed = items.pop(idx)
                break
        if not removed:
            raise ValueError(f"@{norm} 링크 허브에서 해당 링크({item_code or item_id})를 찾지 못했습니다.")
        _save_store(store)
    return {
        "account": f"@{norm}",
        "deletedCode": removed.get("code", ""),
        "deletedTitle": removed.get("title", ""),
        "remainingCount": len(items),
        "hubUrl": public_hub_url(norm),
    }


def render_hub_html(account: str) -> str:
    norm = normalize_account(account)
    meta = ACCOUNT_HUB_META[norm]
    data = list_links(norm)
    items = data["items"]

    # Determine top clicked item for social proof badge (>= 5 clicks)
    max_clicks = max((int(it.get("clicks", 0)) for it in items), default=0)
    hot_threshold = max(5, int(max_clicks * 0.7)) if max_clicks >= 5 else 999999

    categories: list[str] = []
    for it in items:
        cat = (it.get("category") or "").strip()
        if cat and cat not in categories:
            categories.append(cat)

    cards_html = ""
    if not items:
        cards_html = (
            "<div class='empty'>"
            "<div class='empty-title'>곧 추천 링크가 올라올 예정이에요</div>"
            "<div class='empty-sub'>인스타 게시물에 소개된 링크가 이곳에 번호별로 정리됩니다.</div>"
            "</div>"
        )
    else:
        for idx, item in enumerate(items):
            is_first = idx == 0
            clicks = int(item.get("clicks", 0))
            cat = (item.get("category") or "").strip()
            badge_parts = []
            if is_first:
                badge_parts.append("<span class='pill-new'>NEW</span>")
            if clicks >= hot_threshold:
                badge_parts.append(f"<span class='pill-hot'>인기 · {clicks}회</span>")
            if cat:
                badge_parts.append(f"<span class='pill-tag'>{html_lib.escape(cat)}</span>")
            if item.get("badge"):
                badge_parts.append(f"<span class='pill-tag'>{html_lib.escape(item['badge'])}</span>")
            badges_html = f"<div class='badges'>{''.join(badge_parts)}</div>" if badge_parts else ""
            sub = f"<div class='sub'>{html_lib.escape(item['subtitle'])}</div>" if item.get("subtitle") else ""
            rev = f"<div class='review-note'>&ldquo;{html_lib.escape(item['review'])}&rdquo;</div>" if item.get("review") else ""
            go_href = f"/l/{norm}/go/{html_lib.escape(item['id'])}"
            card_cls = "card featured" if is_first else "card"
            search_key = html_lib.escape(f"{item['code']} {item['title']} {item.get('subtitle', '')} {item.get('badge', '')} {cat}").lower()
            action_html = (
                f"<div class='cta-chip'>{html_lib.escape(meta['ctaLabel'])} <span>&nearr;</span></div>"
                if is_first else
                "<div class='arrow-btn'>&nearr;</div>"
            )
            cards_html += (
                f"<a class='{card_cls}' href='{go_href}' data-q='{search_key}' data-cat='{html_lib.escape(cat)}' rel='noopener noreferrer'>"
                f"<div class='card-top'>"
                f"<div class='num'>NO.{html_lib.escape(item['code'])}</div>"
                f"{badges_html}"
                f"</div>"
                f"<div class='card-mid'>"
                f"<div class='info'>"
                f"<div class='title'>{html_lib.escape(item['title'])}</div>{sub}"
                f"</div>"
                f"{action_html}"
                f"</div>"
                f"{rev}"
                f"</a>"
            )

    cat_bar = ""
    if len(categories) >= 2:
        cat_chips = "<button type='button' class='cat-chip active' data-cat=''>전체</button>"
        for cat in categories[:6]:
            esc_cat = html_lib.escape(cat)
            cat_chips += f"<button type='button' class='cat-chip' data-cat='{esc_cat}'>{esc_cat}</button>"
        cat_bar = f"<div class='cat-bar' id='catBar'>{cat_chips}</div>"

    search_block = ""
    if len(items) >= 4:
        search_block = (
            "<div class='search-box'>"
            "<input id='q' type='search' placeholder='번호 또는 상품명 검색 (예: 01, 싱크대)' autocomplete='off' />"
            "</div>"
        )

    banner_html = os.getenv("COUPANG_BANNER_HTML", "").strip()
    banner_block = f"<section class='banner'>{banner_html}</section>" if (banner_html and norm == "home.pick_kr") else ""
    count_label = f"총 {len(items)}개의 큐레이션" if items else "준비 중"

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
<title>{html_lib.escape(meta['title'])} · {html_lib.escape(meta['handle'])}</title>
<link rel="stylesheet" as="style" crossorigin href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }}
  body {{
    min-height: 100vh;
    background: radial-gradient(circle at 50% -10%, {meta['bgGlow']} 0%, transparent 52%), {meta['bg']};
    color: {meta['text']};
    font-family: 'Pretendard Variable', 'Pretendard', 'Noto Sans CJK KR', -apple-system, BlinkMacSystemFont, sans-serif;
    padding: 44px 18px 64px;
    display: flex;
    justify-content: center;
    -webkit-font-smoothing: antialiased;
  }}
  .wrap {{
    width: 100%;
    max-width: 460px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }}
  .header {{
    text-align: center;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    padding-bottom: 22px;
    border-bottom: 1px solid {meta['border']};
  }}
  .avatar {{
    width: 64px;
    height: 64px;
    border-radius: 50%;
    background: {meta['accent']};
    color: {meta['accentText']};
    font-size: 26px;
    font-weight: 800;
    letter-spacing: -0.02em;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 10px 24px -8px {meta['accent']}66, 0 0 0 5px {meta['card']}, 0 0 0 6px {meta['border']};
    margin-bottom: 4px;
  }}
  .handle-pill {{
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: {meta['accent']};
    background: {meta['accentSoft']};
    padding: 5px 12px;
    border-radius: 999px;
  }}
  h1 {{
    font-size: 26px;
    font-weight: 800;
    letter-spacing: -0.035em;
    line-height: 1.2;
  }}
  .bio {{
    font-size: 14px;
    color: {meta['muted']};
    line-height: 1.55;
    max-width: 340px;
    word-break: keep-all;
  }}
  .section-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0 4px;
    margin-bottom: -10px;
  }}
  .section-title {{
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: {meta['muted']};
  }}
  .section-count {{
    font-size: 12px;
    font-weight: 600;
    color: {meta['muted']};
  }}
  .search-box input {{
    width: 100%;
    padding: 13px 16px;
    border-radius: 14px;
    border: 1.5px solid {meta['border']};
    background: {meta['card']};
    color: {meta['text']};
    font-family: inherit;
    font-size: 14px;
    outline: none;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
  }}
  .search-box input:focus {{
    border-color: {meta['accent']};
    box-shadow: 0 0 0 3px {meta['accentSoft']};
  }}
  .list {{
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .card {{
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 20px 20px 20px 22px;
    border-radius: 20px;
    background: {meta['card']};
    border: 1px solid {meta['border']};
    text-decoration: none;
    color: inherit;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.035);
    transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
  }}
  .card:hover {{
    transform: translateY(-2px);
    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.075);
    border-color: {meta['accent']}55;
  }}
  .card:active {{
    transform: scale(0.985);
  }}
  .card.featured {{
    border: 1.5px solid {meta['accent']}44;
    box-shadow: 0 12px 30px -10px {meta['accent']}33, 0 2px 8px rgba(15, 23, 42, 0.03);
  }}
  .card-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .num {{
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.06em;
    color: {meta['accent']};
    background: {meta['accentSoft']};
    padding: 4px 10px;
    border-radius: 999px;
  }}
  .badges {{
    display: flex;
    gap: 6px;
    align-items: center;
  }}
  .pill-new {{
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.05em;
    background: {meta['accent']};
    color: {meta['accentText']};
    padding: 3px 8px;
    border-radius: 999px;
  }}
  .pill-hot {{
    font-size: 10px;
    font-weight: 800;
    background: #FFF1EE;
    color: #D94E34;
    padding: 3px 8px;
    border-radius: 999px;
  }}
  .cat-bar {{
    display: flex;
    gap: 8px;
    overflow-x: auto;
    padding-bottom: 2px;
    scrollbar-width: none;
  }}
  .cat-bar::-webkit-scrollbar {{ display: none; }}
  .cat-chip {{
    flex-shrink: 0;
    padding: 8px 14px;
    border-radius: 999px;
    border: 1px solid {meta['border']};
    background: {meta['card']};
    color: {meta['muted']};
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.14s ease;
  }}
  .cat-chip.active {{
    background: {meta['accent']};
    color: {meta['accentText']};
    border-color: {meta['accent']};
  }}
  .pill-tag {{
    font-size: 11px;
    font-weight: 600;
    color: {meta['muted']};
    background: {meta['bg']};
    padding: 3px 9px;
    border-radius: 999px;
  }}
  .card-mid {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
  }}
  .info {{
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 5px;
  }}
  .title {{
    font-size: 16.5px;
    font-weight: 700;
    line-height: 1.38;
    letter-spacing: -0.02em;
    word-break: keep-all;
  }}
  .sub {{
    font-size: 13px;
    color: {meta['muted']};
    line-height: 1.45;
    word-break: keep-all;
  }}
  .review-note {{
    padding: 10px 14px;
    border-radius: 12px;
    background: {meta['bg']};
    font-size: 12.5px;
    color: {meta['text']};
    line-height: 1.45;
    word-break: keep-all;
  }}
  .cta-chip {{
    flex-shrink: 0;
    padding: 9px 14px;
    border-radius: 12px;
    background: {meta['accent']};
    color: {meta['accentText']};
    font-size: 12.5px;
    font-weight: 700;
    letter-spacing: -0.01em;
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }}
  .arrow-btn {{
    flex-shrink: 0;
    width: 36px;
    height: 36px;
    border-radius: 12px;
    background: {meta['bg']};
    color: {meta['text']};
    font-size: 16px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .empty {{
    text-align: center;
    padding: 48px 22px;
    border-radius: 20px;
    background: {meta['card']};
    border: 1px dashed {meta['border']};
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .empty-title {{ font-size: 15px; font-weight: 700; color: {meta['text']}; }}
  .empty-sub {{ font-size: 13px; color: {meta['muted']}; line-height: 1.5; }}
  .banner {{ display: flex; justify-content: center; overflow: hidden; border-radius: 14px; }}
  .notice {{
    margin-top: 6px;
    padding: 14px 16px;
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.55);
    border: 1px solid {meta['border']};
    font-size: 11.5px;
    line-height: 1.6;
    color: {meta['muted']};
    text-align: center;
    word-break: keep-all;
  }}
</style>
</head>
<body>
  <main class="wrap">
    <header class="header">
      <div class="avatar">{html_lib.escape(meta['monogram'])}</div>
      <div class="handle-pill">{html_lib.escape(meta['handle'])}</div>
      <h1>{html_lib.escape(meta['title'])}</h1>
      <p class="bio">{html_lib.escape(meta['bio'])}</p>
    </header>
    <div class="section-bar">
      <span class="section-title">CURATED LINKS</span>
      <span class="section-count">{count_label}</span>
    </div>
    {cat_bar}
    {search_block}
    <section class="list" id="linkList">{cards_html}</section>
    {banner_block}
    <p class="notice">{html_lib.escape(meta['notice'])}</p>
  </main>
  <script>
    const q = document.getElementById('q');
    let activeCat = '';
    function applyFilter() {{
      const term = q ? q.value.trim().toLowerCase() : '';
      document.querySelectorAll('#linkList .card').forEach(el => {{
        const matchQ = !term || (el.dataset.q || '').includes(term);
        const matchCat = !activeCat || (el.dataset.cat || '') === activeCat;
        el.style.display = (matchQ && matchCat) ? '' : 'none';
      }});
    }}
    if (q) q.addEventListener('input', applyFilter);
    document.querySelectorAll('#catBar .cat-chip').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('#catBar .cat-chip').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeCat = btn.dataset.cat || '';
        applyFilter();
      }});
    }});
  </script>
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


def build_monetization_feedback(account: str) -> dict:
    """Analyze link hub click performance and return actionable next-week monetization guidance."""
    norm = normalize_account(account)
    listing = list_links(norm)
    items = listing["items"]
    total_clicks = sum(int(it.get("clicks", 0)) for it in items)
    sorted_by_clicks = sorted(items, key=lambda x: int(x.get("clicks", 0)), reverse=True)
    top_links = [
        {
            "code": it["code"],
            "title": it["title"],
            "category": it.get("category", ""),
            "clicks": int(it.get("clicks", 0)),
        }
        for it in sorted_by_clicks[:3]
    ]
    low_links = [
        {"code": it["code"], "title": it["title"], "clicks": int(it.get("clicks", 0))}
        for it in sorted_by_clicks[-3:]
        if int(it.get("clicks", 0)) <= 2
    ]

    cat_clicks: dict[str, int] = {}
    for it in items:
        cat = (it.get("category") or "미분류").strip()
        cat_clicks[cat] = cat_clicks.get(cat, 0) + int(it.get("clicks", 0))
    top_category = max(cat_clicks.items(), key=lambda kv: kv[1])[0] if cat_clicks else ""

    playbooks = {
        "home.pick_kr": {
            "cadence": "주 5회 (월·수·금 카드뉴스 8장 / 화·목 같은 아이템 15초 릴스 리퍼포징)",
            "bestTimesKst": ["12:15", "20:30", "22:00"],
            "revenueFocus": "쿠팡 24시간 쿠키 룰 극대화 — 5천~3만 원대 대중적 주방·수납·청소 꿀템으로 대량 클릭 확보 후 누적 15만 원 달성 → API 자동화 & 공구(10~30%) 진입",
            "actionTips": [
                "상위 클릭 카테고리와 유사한 문제 해결템을 다음 주에 2편 이상 집중 배치하세요.",
                "클릭 2회 이하 링크는 1주 뒤 delete_profile_link로 정리해 최상단 집중도를 유지하세요.",
            ],
        },
        "don.zip_kr": {
            "cadence": "주 4~5회 (월·수·금 지원금·환급금 숫자 커버 7장 / 화·토 고정비 절약 비교)",
            "bestTimesKst": ["08:10", "12:20", "21:30"],
            "revenueFocus": "마감일·금액 숫자로 저장률 폭발 → 공식 신청처 링크 허브 유입 → 팔로워 3천+ 시점 핀테크/카드 CPA 및 노션 가계부 PDF 판매",
            "actionTips": [
                "조회·클릭이 높은 지원금 주제는 '신청 마감 D-7 리마인드' 릴스로 1회 재활용하세요.",
                "매주 최소 1편은 '월 고정비 절약(통신비·구독·카드)' 주제로 제휴 확장성을 확보하세요.",
            ],
        },
        "yagi_bbi": {
            "cadence": "주 4~5회 (1단계: 단발성 4~6컷 공감·소비 숏툰 3편 + 같은 컷 15초 릴스툰 1~2편)",
            "bestTimesKst": ["18:20", "21:00", "22:30"],
            "revenueFocus": "팔로워 3,000~5,000명까지 DM 공유 폭발형 숏툰 집중 → 돌파 즉시 《청춘일기》 EP.01 고정 게시물 론칭 → 네이티브 브랜드 PPL 툰(건당 50~200만 원+)",
            "actionTips": [
                "마지막 컷 '1 vs 2 선택형 댓글 질문'의 댓글 수가 5개 이상 터진 주제를 시리즈화하세요.",
                "월 1~2회는 알바·자취 실생활 해결템을 자연스럽게 녹여 프로필 링크 전환 테스트를 진행하세요.",
            ],
        },
    }

    pb = playbooks[norm]
    return {
        "account": f"@{norm}",
        "hubUrl": listing["hubUrl"],
        "totalLinks": len(items),
        "totalClicks": total_clicks,
        "topCategory": top_category,
        "topPerformingLinks": top_links,
        "cleanupCandidates": low_links,
        "recommendedCadence": pb["cadence"],
        "bestPostingTimesKst": pb["bestTimesKst"],
        "revenueStrategy": pb["revenueFocus"],
        "nextActions": pb["actionTips"],
    }
