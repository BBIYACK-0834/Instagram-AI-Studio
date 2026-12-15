"""Self-hosted Instagram profile link hub (/l/{account}), live URL verifier, and Coupang Partners API."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import html as html_lib
import ipaddress
import json
import os
import re
from pathlib import Path
import socket
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from content_guardrails import ACCOUNT_TO_NICHE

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

for handle, niche in ACCOUNT_TO_NICHE.items():
    if niche == "living_item" and handle not in ACCOUNT_HUB_META:
        ACCOUNT_HUB_META[handle] = {
            **ACCOUNT_HUB_META["home.pick_kr"],
            "handle": f"@{handle}",
            "title": handle,
            "monogram": handle[0].upper(),
            "bio": "게시물에서 소개한 상품과 관련 링크를 확인하세요.",
            "notice": "제휴로 표시된 링크를 통해 구매하면 일정액의 수수료를 제공받습니다.",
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
    except (OSError, ValueError) as exc:
        raise ValueError("링크 저장소를 읽을 수 없어 기존 데이터를 보존했습니다.") from exc


def _save_store(data: dict) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def normalize_account(account: str) -> str:
    norm = account.lstrip("@").strip().lower()
    if norm not in ACCOUNT_HUB_META:
        raise ValueError(f"지원하지 않는 계정입니다: {account}")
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


def is_coupang_partner_url(url: str) -> bool:
    # Accept short and redirect URLs from Partners, never browse them to test tracking.
    parsed = urlsplit(url)
    return (parsed.scheme == "https" and parsed.netloc.lower() == "link.coupang.com"
            and not re.search(r"[\s\\\x00-\x1f]", url)
            and bool(re.fullmatch(r"/(?:a|re)/[A-Za-z0-9_-]+/?", parsed.path)))


def coupang_configured() -> bool:
    return all(os.getenv(key, "").strip() for key in ("COUPANG_ACCESS_KEY", "COUPANG_SECRET_KEY"))


def _staged_ready_cards(account: str) -> list[dict]:
    norm = account.lstrip("@").strip().lower()
    path = Path(os.getenv("STUDIO_MEDIA_ROOT", "/tmp/studio-media")) / "upcoming-queue.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cards = data.get("accounts", {}).get(norm, {}).get("cards") or []
        return [c for c in cards if isinstance(c, dict) and c.get("status") == "READY" and c.get("stagedUrl")]
    except (OSError, ValueError):
        return []


def validate_post_link(account: str, link: dict | None, monetization_type: str, caption: str) -> None:
    if not link:
        return
    if not isinstance(link, dict) or not link.get("title") or not link.get("url"):
        raise ValueError("링크에는 상품명과 원본 URL이 필요합니다.")
    affiliate = monetization_type == "affiliate"
    if link.get("is_affiliate", affiliate) is not affiliate:
        raise ValueError("link.is_affiliate와 monetization_type을 일치시켜 주세요.")
    url = str(link["url"]).strip()
    if is_coupang_partner_url(url):
        if not affiliate:
            raise ValueError("쿠팡 파트너스 링크에는 monetization_type='affiliate'가 필요합니다.")
        line = caption.strip().partition("\n")[0].replace(" ", "")
        if "쿠팡파트너스" not in line or "수수료" not in line or "제공받" not in line:
            raise ValueError("캡션 첫 줄에 쿠팡 파트너스 활동과 수수료 제공 사실을 적어 주세요.")
        if not coupang_configured():
            in_hub = any(it.get("isAffiliate") and it.get("url") == url for it in list_links(account)["items"])
            in_staged = any(c.get("stagedUrl") == url for c in _staged_ready_cards(account))
            if not (in_hub or in_staged):
                raise ValueError("API 키가 없으면 모바일 예고 카드에 연결했거나 허브에 미리 등록한 파트너스 링크만 사용할 수 있습니다.")


def verify_live_url(url: str) -> dict:
    clean_url = _assert_public_https_url(url)
    host = (urlsplit(clean_url).hostname or "").lower()
    if host.rstrip(".") == "link.coupang.com":
        if not is_coupang_partner_url(clean_url):
            raise ValueError("쿠팡 파트너스에서 발급한 원본 URL을 확인해 주세요.")
        return {"reachable": None, "httpStatus": None, "note": "partner_url_format_only"}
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
                return {"reachable": None, "httpStatus": exc.code, "note": "bot_guarded_known_domain"}
            if method == "HEAD" and exc.code in (403, 405):
                continue
            raise ValueError(f"링크 접속 확인 실패 (HTTP {exc.code}): 실제 존재하는 페이지 URL인지 확인해 주세요.") from None
        except (URLError, TimeoutError, OSError):
            if method == "HEAD":
                continue
            raise ValueError("링크 서버에 연결할 수 없습니다. 실제 접속 가능한 URL인지 확인해 주세요.") from None
    raise ValueError("링크 유효성을 확인할 수 없습니다.")


def _candidate_code(store: dict, account: str, url: str) -> str:
    items = store.get("accounts", {}).get(account, [])
    for item in items:
        if item["url"] == url:
            return item["code"]
    highest = max([store.get("lastNumber", {}).get(account, 0)] + [it["number"] for it in items])
    return f"{highest + 1:02d}"


def preview_link_cta(account: str, link: dict | None, slides: list[dict]) -> str:
    """Render without writing. The subsequent locked registration checks the code again."""
    if not link:
        return ""
    norm = normalize_account(account)
    with _STORE_LOCK:
        code = _candidate_code(_load_store(), norm, link["url"].strip())
    if slides and slides[-1].get("type") in ("cta", "toon_cta"):
        slides[-1]["ctaKeyword"] = f"프로필 링크 [{code}번] 바로 보기"
    return code


def register_link(
    account: str,
    title: str,
    url: str,
    subtitle: str = "",
    badge: str = "",
    is_affiliate: bool = False,
    category: str = "",
    review: str = "",
    *, expected_code: str = "",
) -> dict:
    norm = normalize_account(account)
    clean_url = url.strip()
    host = (urlsplit(clean_url).hostname or "").lower().rstrip(".")
    if host == "link.coupang.com":
        is_affiliate = True
    if is_affiliate:
        if (host == "coupang.com" or host.endswith(".coupang.com")) and not is_coupang_partner_url(clean_url):
            raise ValueError("일반 쿠팡 상품 주소 대신 쿠팡 파트너스 발급 URL을 사용하세요.")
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

        code = _candidate_code(store, norm, clean_url)
        if expected_code and code != expected_code:
            raise ValueError("렌더링 중 링크 번호가 바뀌었습니다. 게시하지 않았으니 다시 렌더링하세요.")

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
            next_num = int(code)
            store.setdefault("lastNumber", {})[norm] = next_num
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
        "isAffiliate": target["isAffiliate"],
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
        last = store.setdefault("lastNumber", {})
        last[norm] = max(last.get(norm, 0), removed["number"])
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
            if item.get("isAffiliate"):
                badge_parts.append("<span class='pill-tag'>제휴 · 구매 시 수수료를 제공받습니다</span>")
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
    for key in ACCOUNT_HUB_META:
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


def _registered_candidates(account: str, keyword: str, limit: int) -> list[dict]:
    # Only return existing, account-specific links (staged upcoming cards first, then profile hub). No live prices or stock implied.
    tokens = keyword.lower().split()
    matches = []
    seen_urls: set[str] = set()
    for card in _staged_ready_cards(account):
        title = str(card.get("stagedTitle") or card.get("itemKeyword") or "")
        url = str(card.get("stagedUrl") or "")
        search_hay = f"{title} {card.get('itemKeyword', '')} {card.get('hookTitle', '')}".lower()
        if is_coupang_partner_url(url) and all(token in search_hay for token in tokens):
            matches.append({"title": title, "itemCode": "STAGED", "url": url,
                            "source": "upcoming_queue", "priceVerified": False, "stockVerified": False})
            seen_urls.add(url)
    for item in list_links(account)["items"]:
        title = item["title"]
        if (item.get("isAffiliate") and is_coupang_partner_url(item["url"]) and item["url"] not in seen_urls
                and all(token in title.lower() for token in tokens)):
            matches.append({"title": title, "itemCode": item["code"], "url": item["url"],
                            "source": "profile_hub", "priceVerified": False, "stockVerified": False})
    return matches[:limit]


def search_coupang_products(keyword: str, limit: int = 5, account: str = "") -> dict:
    if not keyword.strip():
        raise ValueError("쿠팡 상품 검색어를 입력하세요.")
    limit = max(1, min(int(limit), 10))
    if account:
        account = normalize_account(account)
    access_key = os.getenv("COUPANG_ACCESS_KEY", "").strip()
    secret_key = os.getenv("COUPANG_SECRET_KEY", "").strip()
    if not access_key or not secret_key:
        candidates = _registered_candidates(account, keyword, limit) if account else []
        return {
            "configured": False, "keyword": keyword.strip(), "count": 0, "products": [],
            "registeredCandidates": candidates,
            "message": ("쿠팡 API 키 미설정. " + (
                f"해당 계정에 등록된 후보가 {len(candidates)}개 있습니다. 제휴가 허용되고 상품이 일치할 때만 기존 번호와 URL을 사용하세요. 가격과 재고는 미확인입니다."
                if candidates else
                "사용 가능한 후보가 없습니다. URL과 가격을 만들지 말고 일반 콘텐츠로 진행하세요."
                if account else
                "등록된 후보만 찾으려면 대상 account를 함께 지정하세요. 링크를 임의로 만들지 마세요."
            )),
        }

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

    if not isinstance(payload, dict) or str(payload.get("rCode")) != "0":
        raise ValueError("쿠팡 파트너스 API가 검색을 거절했습니다. 키와 권한, 호출 한도를 확인하세요.")
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("productData"), list):
        raise ValueError("쿠팡 파트너스 검색 결과 형식을 확인할 수 없습니다.")
    raw_products = data["productData"]
    products = []
    for p in raw_products[:limit]:
        if not isinstance(p, dict):
            continue
        product_id = str(p.get("productId") or "")
        name, price, link = p.get("productName"), p.get("productPrice"), p.get("productUrl")
        if (not product_id.isdigit() or not isinstance(name, str) or not name.strip()
                or type(price) is not int or price <= 0 or not isinstance(link, str)
                or not is_coupang_partner_url(link)):
            continue
        products.append({
            "productId": product_id,
            "productName": name.strip()[:160],
            "productPrice": price,
            "isRocket": bool(p.get("isRocket", False)),
            "isFreeShipping": bool(p.get("isFreeShipping", False)),
            "productImage": str(p.get("productImage", "")),
            "affiliateUrl": str(p.get("productUrl", "")),
        })
    return {
        "configured": True,
        "keyword": keyword.strip(),
        "count": len(products),
        "excludedCount": len(raw_products[:limit]) - len(products),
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
        for it in sorted_by_clicks[:3] if int(it.get("clicks", 0)) > 0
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
    top_category = max(cat_clicks.items(), key=lambda kv: kv[1])[0] if total_clicks else ""

    playbooks = {
        "home.pick_kr": {
            "cadence": "주 5회 (월·수·금 카드뉴스 8장 / 화·목 같은 아이템 15초 릴스 리퍼포징)",
            "bestTimesKst": ["12:15", "20:30", "22:00"],
            "revenueFocus": "상품별 링크 클릭과 제휴사 정산 내역을 따로 확인하고 주제별 성과를 비교하세요.",
            "actionTips": [
                "상위 클릭 카테고리와 유사한 문제 해결템을 다음 주에 2편 이상 집중 배치하세요.",
                "기존 게시물에서 참조하는 번호는 유지하고 품절과 판매 종료 여부를 확인하세요.",
            ],
        },
        "don.zip_kr": {
            "cadence": "주 4~5회 (월·수·금 지원금·환급금 숫자 커버 7장 / 화·토 고정비 절약 비교)",
            "bestTimesKst": ["08:10", "12:20", "21:30"],
            "revenueFocus": "지원금은 공식 신청처를 우선하고 저장 수와 링크 이동을 함께 확인하세요.",
            "actionTips": [
                "조회·클릭이 높은 지원금 주제는 '신청 마감 D-7 리마인드' 릴스로 1회 재활용하세요.",
                "매주 최소 1편은 '월 고정비 절약(통신비·구독·카드)' 주제로 제휴 확장성을 확보하세요.",
            ],
        },
        "yagi_bbi": {
            "cadence": "주 4~5회 (1단계: 단발성 4~6컷 공감·소비 숏툰 3편 + 같은 컷 15초 릴스툰 1~2편)",
            "bestTimesKst": ["18:20", "21:00", "22:30"],
            "revenueFocus": "회차별 공유와 댓글을 비교해 다음 에피소드의 소재를 선정하세요.",
            "actionTips": [
                "마지막 컷 '1 vs 2 선택형 댓글 질문'의 댓글 수가 5개 이상 터진 주제를 시리즈화하세요.",
                "월 1~2회는 알바·자취 실생활 해결템을 자연스럽게 녹여 프로필 링크 전환 테스트를 진행하세요.",
            ],
        },
    }

    pb = playbooks.get(norm, playbooks["home.pick_kr"])
    return {
        "account": f"@{norm}",
        "hubUrl": listing["hubUrl"],
        "totalLinks": len(items),
        "totalClicks": total_clicks,
        "affiliateClicks": sum(int(it.get("clicks", 0)) for it in items if it.get("isAffiliate")),
        "coupangSearchConfigured": coupang_configured(),
        "affiliateLinks": sum(1 for it in items if it.get("isAffiliate")),
        "orders": None,
        "commissionKrw": None,
        "measurementNote": "현재 등록된 링크의 누적 이동 횟수입니다. 주문과 수수료는 미연동이며 추천 시간과 전략은 사전 설정값입니다.",
        "topCategory": top_category,
        "topPerformingLinks": top_links,
        "cleanupCandidates": low_links,
        "strategySource": "preset",
        "recommendedCadence": pb["cadence"],
        "bestPostingTimesKst": pb["bestTimesKst"],
        "revenueStrategy": pb["revenueFocus"],
        "nextActions": pb["actionTips"],
    }
