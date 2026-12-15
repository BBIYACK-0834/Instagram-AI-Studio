"""Magazine-grade 1080x1350 HTML/CSS carousel renderer for @yagi_bbi, @home.pick_kr, @don.zip_kr."""
from __future__ import annotations

import base64
import html as html_lib
from playwright.sync_api import sync_playwright

ACCOUNT_THEMES = {
    "yagi_bbi": {
        "brandName": "@yagi_bbi",
        "bgPrimary": "#FFFDF7",
        "bgSecondary": "#F7F1E3",
        "bgCard": "#FFFFFF",
        "border": "#3A2B22",
        "subtleBorder": "#E8DFCE",
        "textPrimary": "#261E19",
        "textSecondary": "#52463E",
        "textMuted": "#8C8076",
        "accent": "#E85D4A",
    },
    "home.pick_kr": {
        "brandName": "@home.pick_kr",
        "bgPrimary": "#F6F4EF",
        "bgSecondary": "#EFECE5",
        "bgCard": "#FFFFFF",
        "border": "#E3DDD2",
        "subtleBorder": "#E3DDD2",
        "textPrimary": "#1C1B19",
        "textSecondary": "#4A4640",
        "textMuted": "#857F75",
        "accent": "#2D5A4C",
    },
    "don.zip_kr": {
        "brandName": "@don.zip_kr",
        "bgPrimary": "#F4F6FA",
        "bgSecondary": "#EAEFF6",
        "bgCard": "#FFFFFF",
        "border": "#E5E8EB",
        "subtleBorder": "#E5E8EB",
        "textPrimary": "#191F28",
        "textSecondary": "#4E5968",
        "textMuted": "#8B95A1",
        "accent": "#3182F6",
    },
}


def _esc(text: str | None) -> str:
    cleaned = (text or "").replace("**", "").replace("__", "")
    return html_lib.escape(cleaned)


def _fmt_hl(text: str | None, highlight: str | None, cls: str = "hl") -> str:
    escaped = _esc(text).replace("\r\n", "\n").replace("\n", "<br/>")
    if highlight:
        esc_hi = _esc(highlight)
        escaped = escaped.replace(esc_hi, f"<span class='{cls}'>{esc_hi}</span>")
    return escaped


def _data_uri(jpeg_bytes: bytes | None) -> str:
    if not jpeg_bytes:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes).decode("ascii")


def _build_css(t: dict) -> str:
    return f"""
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{
  width: 1080px;
  height: 1350px;
  overflow: hidden;
  background: {t['bgPrimary']};
  color: {t['textPrimary']};
  font-family: 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif;
  font-feature-settings: "kern" 1;
  -webkit-font-smoothing: antialiased;
}}
.canvas {{
  position: relative;
  width: 1080px;
  height: 1350px;
  background: {t['bgPrimary']};
  display: flex;
  flex-direction: column;
}}
.page-num {{
  position: absolute;
  top: 56px;
  right: 68px;
  z-index: 10;
  font-size: 22px;
  font-weight: 500;
  letter-spacing: 0.08em;
  color: {t['textMuted']};
}}
.page-num.light {{ color: rgba(255,255,255,0.85); text-shadow: 0 2px 10px rgba(0,0,0,0.35); }}
.brand-mark {{
  position: absolute;
  bottom: 52px;
  left: 72px;
  z-index: 10;
  font-size: 21px;
  font-weight: 500;
  color: {t['textMuted']};
  letter-spacing: -0.01em;
}}
.brand-mark.light {{ color: rgba(255,255,255,0.8); }}
.hl {{ color: {t['accent']}; font-weight: 800; }}
.toon-cover .hl, .toon-panel .hl, .toon-cta .hl {{
  color: {t['accent']};
  background: linear-gradient(180deg, transparent 64%, rgba(232,93,74,0.16) 64%);
  padding: 0 4px;
}}
.hl-photo {{ color: #F4E6C8; }}
.hl-blue {{ color: #3182F6; }}
.hl-cta {{ color: #DBEAFE; }}

.cover-wrap {{
  position: relative;
  width: 1080px;
  height: 1350px;
  background-size: cover;
  background-position: center;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  padding: 84px 76px 128px 76px;
  gap: 20px;
}}
.cover-wrap::before {{
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(180deg, rgba(18,17,15,0.18) 0%, rgba(18,17,15,0.02) 38%, rgba(18,17,15,0.44) 68%, rgba(18,17,15,0.82) 100%);
}}
.cover-wrap > * {{ position: relative; z-index: 2; }}
.cover-tag {{
  align-self: flex-start;
  padding: 8px 18px;
  border-radius: 999px;
  background: rgba(255,255,255,0.18);
  backdrop-filter: blur(8px);
  border: 1px solid rgba(255,255,255,0.32);
  font-size: 22px;
  font-weight: 500;
  color: #FFFFFF;
}}
.cover-title {{ font-size: 76px; line-height: 1.22; font-weight: 800; letter-spacing: -0.04em; color: #FFFFFF; word-break: keep-all; }}
.cover-sub {{ font-size: 29px; line-height: 1.5; font-weight: 400; color: rgba(255,255,255,0.88); }}

.stat-cover {{
  position: relative;
  width: 1080px;
  height: 1350px;
  background: radial-gradient(circle at 88% 12%, rgba(49,130,246,0.12), transparent 44%),
              linear-gradient(180deg, #F8FAFD 0%, #EFF3F9 100%);
  padding: 112px 80px 128px 80px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 28px;
  color: #191F28;
}}
.stat-top {{
  display: flex;
  flex-direction: column;
  gap: 24px;
}}
.stat-badge {{
  align-self: flex-start;
  padding: 11px 24px;
  border-radius: 999px;
  background: #E8F3FF;
  color: #1B64DA;
  font-size: 24px;
  font-weight: 800;
  letter-spacing: -0.02em;
}}
.stat-title {{
  font-size: 72px;
  line-height: 1.24;
  font-weight: 900;
  letter-spacing: -0.042em;
  color: #191F28;
  word-break: keep-all;
}}
.stat-card {{
  background: #FFFFFF;
  border-radius: 34px;
  padding: 46px 48px;
  border: 1.5px solid #E5E8EB;
  box-shadow: 0 24px 56px rgba(25,31,40,0.08);
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.stat-label {{
  font-size: 27px;
  font-weight: 700;
  color: #4E5968;
  letter-spacing: -0.02em;
}}
.stat-big {{
  font-size: 114px;
  line-height: 1.04;
  font-weight: 900;
  letter-spacing: -0.045em;
  color: #3182F6;
  word-break: keep-all;
}}
.stat-divider {{
  width: 100%;
  height: 1.5px;
  background: #F2F4F6;
  margin: 8px 0 4px 0;
}}
.stat-sub {{
  font-size: 28px;
  line-height: 1.48;
  font-weight: 700;
  color: #F04452;
  letter-spacing: -0.025em;
  word-break: keep-all;
}}
.stat-swipe {{
  align-self: flex-start;
  padding: 14px 26px;
  border-radius: 999px;
  background: #191F28;
  color: #FFFFFF;
  font-size: 24px;
  font-weight: 700;
  letter-spacing: -0.02em;
}}

.toon-cover {{
  width: 1080px;
  height: 1350px;
  background: {t['bgPrimary']};
  padding: 96px 100px 110px 100px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 24px;
}}
.toon-badge {{
  align-self: flex-start;
  padding: 9px 20px;
  border-radius: 999px;
  background: {t['accent']};
  color: #FFFFFF;
  font-size: 22px;
  font-weight: 700;
}}
.toon-cover-title {{ font-size: 66px; line-height: 1.24; font-weight: 800; letter-spacing: -0.038em; color: {t['textPrimary']}; word-break: keep-all; }}
.toon-cover-sub {{ font-size: 27px; color: {t['textSecondary']}; font-weight: 500; }}
.toon-frame {{
  flex: 1;
  border-radius: 24px;
  border: 3.5px solid #3A2B22;
  box-shadow: 8px 8px 0 #3A2B22;
  overflow: hidden;
  background: #FFFFFF;
}}
.toon-frame img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.toon-panel {{
  width: 1080px;
  height: 1350px;
  background: {t['bgPrimary']};
  padding: 108px 84px 112px 84px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 26px;
}}
.toon-speaker {{ font-size: 24px; font-weight: 700; color: {t['accent']}; }}
.toon-panel-title {{ font-size: 54px; line-height: 1.3; font-weight: 800; letter-spacing: -0.035em; color: {t['textPrimary']}; word-break: keep-all; }}
.toon-bubble {{
  padding: 34px 38px;
  border-radius: 28px;
  background: #FFFFFF;
  border: 3px solid #3A2B22;
  box-shadow: 7px 7px 0 #3A2B22;
  font-size: 31px;
  line-height: 1.5;
  font-weight: 600;
  color: {t['textPrimary']};
  word-break: keep-all;
}}
.toon-narr {{
  padding: 20px 28px;
  border-radius: 14px;
  background: {t['bgSecondary']};
  font-size: 25px;
  font-weight: 500;
  color: {t['textSecondary']};
  text-align: center;
}}
.toon-2wrap {{
  width: 1080px;
  height: 1350px;
  background: {t['bgPrimary']};
  padding: 96px 64px 96px 64px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}}
.toon-2box {{
  flex: 1;
  position: relative;
  border-radius: 20px;
  border: 3.5px solid #3A2B22;
  overflow: hidden;
  background: #FFFFFF;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
}}
.toon-2box img {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}}
.toon-2bubble {{
  position: relative;
  z-index: 2;
  margin: 18px 22px;
  padding: 18px 24px;
  border-radius: 22px;
  background: rgba(255, 255, 255, 0.96);
  border: 2.5px solid #3A2B22;
  font-size: 28px;
  line-height: 1.4;
  font-weight: 700;
  color: {t['textPrimary']};
  text-align: center;
  word-break: keep-all;
}}
.toon-2narr {{
  padding: 22px 28px;
  border-radius: 16px;
  background: #FFFFFF;
  border: 3px solid #3A2B22;
  font-size: 27px;
  font-weight: 700;
  color: {t['textPrimary']};
  text-align: center;
  word-break: keep-all;
}}
.toon-cta {{
  width: 1080px;
  height: 1350px;
  background: linear-gradient(180deg, #FFFDF7 0%, #FDEEE8 100%);
  padding: 120px 84px 140px 84px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
  gap: 36px;
}}
.toon-cta-box {{
  padding: 26px 56px;
  border-radius: 999px;
  background: {t['accent']};
  border: 3px solid #3A2B22;
  box-shadow: 6px 6px 0 #3A2B22;
  color: #FFFFFF;
  font-size: 38px;
  font-weight: 800;
}}

.feature-wrap {{ width: 1080px; height: 1350px; display: flex; flex-direction: column; background: {t['bgPrimary']}; }}
.feature-photo {{ width: 1080px; height: 820px; position: relative; overflow: hidden; background: {t['bgSecondary']}; }}
.feature-photo img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.feature-photo::after {{ content: ""; position: absolute; inset: 0; background: linear-gradient(180deg, rgba(0,0,0,0.22) 0%, transparent 22%); }}
.feature-body {{ flex: 1; padding: 54px 76px 108px 76px; display: flex; flex-direction: column; justify-content: center; gap: 18px; }}
.feature-num {{ font-family: 'Noto Serif CJK KR', serif; font-size: 32px; font-weight: 700; color: {t['accent']}; }}
.feature-title {{ font-size: 54px; line-height: 1.3; font-weight: 700; letter-spacing: -0.035em; color: {t['textPrimary']}; word-break: keep-all; }}
.feature-sub {{ font-size: 28px; line-height: 1.62; font-weight: 400; color: {t['textSecondary']}; letter-spacing: -0.02em; word-break: keep-all; }}

.sheet-wrap {{ width: 1080px; height: 1350px; padding: 136px 84px 136px 84px; display: flex; flex-direction: column; justify-content: center; gap: 50px; }}
.sheet-title {{ font-size: 60px; line-height: 1.28; font-weight: 700; letter-spacing: -0.038em; color: {t['textPrimary']}; word-break: keep-all; }}
.clean-list {{ display: flex; flex-direction: column; border-top: 1.5px solid {t['textPrimary']}; }}
.clean-row {{ display: flex; align-items: flex-start; gap: 28px; padding: 36px 4px; border-bottom: 1px solid {t['subtleBorder']}; font-size: 30px; line-height: 1.56; font-weight: 400; color: {t['textPrimary']}; letter-spacing: -0.02em; word-break: keep-all; }}
.clean-idx {{ font-family: 'Noto Serif CJK KR', serif; font-size: 26px; font-weight: 700; color: {t['accent']}; min-width: 38px; padding-top: 4px; }}
.honest-box {{
  margin-top: 8px;
  padding: 28px 32px;
  border-radius: 18px;
  background: {t['bgSecondary']};
  border-left: 5px solid #B85D47;
  display: flex;
  flex-direction: column;
  gap: 8px;
}}
.honest-lbl {{
  font-size: 21px;
  font-weight: 800;
  color: #B85D47;
  letter-spacing: -0.01em;
}}
.honest-txt {{
  font-size: 26px;
  line-height: 1.5;
  font-weight: 500;
  color: {t['textPrimary']};
  word-break: keep-all;
}}

.compare-wrap {{ width: 1080px; height: 1350px; padding: 128px 72px 128px 72px; display: flex; flex-direction: column; justify-content: space-between; gap: 44px; }}
.compare-title {{ font-size: 58px; line-height: 1.26; font-weight: 700; letter-spacing: -0.038em; color: {t['textPrimary']}; word-break: keep-all; }}
.compare-grid {{ flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
.cmp-col {{ border-radius: 24px; padding: 44px 36px; display: flex; flex-direction: column; justify-content: space-between; }}
.cmp-col.before {{ background: {t['bgSecondary']}; border: 1px solid {t['subtleBorder']}; }}
.cmp-col.after {{ background: #FFFFFF; border: 2px solid {t['accent']}; box-shadow: 0 16px 40px rgba(15,23,42,0.08); }}
.cmp-col-head {{ font-size: 25px; font-weight: 700; padding-bottom: 22px; border-bottom: 1px solid rgba(0,0,0,0.08); }}
.cmp-col.before .cmp-col-head {{ color: {t['textMuted']}; }}
.cmp-col.after .cmp-col-head {{ color: {t['accent']}; }}
.cmp-items {{ flex: 1; display: flex; flex-direction: column; justify-content: space-evenly; padding-top: 12px; }}
.cmp-item {{ display: flex; flex-direction: column; gap: 8px; }}
.cmp-item-label {{ font-size: 21px; font-weight: 600; color: {t['textMuted']}; }}
.cmp-item-val {{ font-size: 30px; line-height: 1.42; letter-spacing: -0.025em; word-break: keep-all; }}
.cmp-col.before .cmp-item-val {{ color: {t['textMuted']}; font-weight: 400; }}
.cmp-col.after .cmp-item-val {{ color: {t['textPrimary']}; font-weight: 700; }}

.cta-wrap {{ position: relative; width: 1080px; height: 1350px; background-size: cover; background-position: center; display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center; padding: 120px 84px 160px 84px; gap: 36px; }}
.cta-wrap.photo-bg::before {{ content: ""; position: absolute; inset: 0; background: rgba(24,29,27,0.72); backdrop-filter: blur(14px); }}
.cta-wrap.solid-bg {{ background: linear-gradient(155deg, #1B64DA 0%, #3182F6 100%); }}
.cta-wrap > * {{ position: relative; z-index: 2; }}
.cta-title {{ font-size: 62px; line-height: 1.32; font-weight: 700; letter-spacing: -0.038em; color: #FFFFFF; word-break: keep-all; }}
.cta-pill {{ margin-top: 12px; padding: 26px 60px; border-radius: 999px; background: #FFFFFF; color: #0F172A; font-size: 38px; font-weight: 800; letter-spacing: -0.025em; box-shadow: 0 14px 36px rgba(0,0,0,0.28); }}
.cta-sub {{ font-size: 26px; line-height: 1.55; font-weight: 400; color: rgba(255,255,255,0.84); }}
"""


def _render_slide_html(
    slide: dict,
    idx: int,
    total: int,
    theme: dict,
    css: str,
    photos: dict[str, str],
    cover_uri: str,
) -> str:
    idx_str = f"{idx + 1:02d}"
    tot_str = f"{total:02d}"
    stype = slide.get("type", "summary")
    photo_uri = photos.get(slide.get("photo_slot", ""), "")
    is_dark_top = False
    is_dark_bottom = False
    inner = ""

    if stype == "cover":
        is_dark_top = is_dark_bottom = True
        bg_uri = photo_uri or cover_uri
        bg_style = f"background-image: url('{bg_uri}');" if bg_uri else "background: #24221F;"
        tag_html = f"<div class='cover-tag'>{_esc(slide.get('badge'))}</div>" if slide.get("badge") else ""
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl-photo")
        sub_html = f"<div class='cover-sub'>{_fmt_hl(slide.get('subtitle'), '', 'hl-photo')}</div>" if slide.get("subtitle") else ""
        inner = f"<div class='cover-wrap' style=\"{bg_style}\">{tag_html}<div class='cover-title'>{title_html}</div>{sub_html}</div>"

    elif stype == "stat_cover":
        is_dark_top = is_dark_bottom = False
        badge_html = f"<div class='stat-badge'>{_esc(slide.get('badge'))}</div>" if slide.get("badge") else ""
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl-blue")
        sub_html = f"<div class='stat-divider'></div><div class='stat-sub'>{_fmt_hl(slide.get('subtitle'), '', 'hl-blue')}</div>" if slide.get("subtitle") else ""
        inner = (
            f"<div class='stat-cover'>"
            f"<div class='stat-top'>{badge_html}<div class='stat-title'>{title_html}</div></div>"
            f"<div class='stat-card'>"
            f"<div class='stat-label'>{_esc(slide.get('statLabel'))}</div>"
            f"<div class='stat-big'>{_esc(slide.get('statValue'))}</div>"
            f"{sub_html}</div>"
            f"<div class='stat-swipe'>넘겨서 1분 만에 확인하기 &rarr;</div></div>"
        )

    elif stype == "toon_cover":
        badge_html = f"<div class='toon-badge'>{_esc(slide.get('badge'))}</div>" if slide.get("badge") else ""
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl")
        sub_html = f"<div class='toon-cover-sub'>{_esc(slide.get('subtitle'))}</div>" if slide.get("subtitle") else ""
        img_uri = photo_uri or cover_uri
        img_html = f"<img src='{img_uri}' />" if img_uri else ""
        inner = f"<div class='toon-cover'>{badge_html}<div class='toon-cover-title'>{title_html}</div>{sub_html}<div class='toon-frame'>{img_html}</div></div>"

    elif stype == "toon_panel":
        spk_html = f"<div class='toon-speaker'>{_esc(slide.get('speaker'))}</div>" if slide.get("speaker") else ""
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl")
        dlg_html = f"<div class='toon-bubble'>&ldquo;{_esc(slide.get('dialogue'))}&rdquo;</div>" if slide.get("dialogue") else ""
        narr_html = f"<div class='toon-narr'>{_esc(slide.get('narration'))}</div>" if slide.get("narration") else ""
        img_block = f"<div class='toon-frame' style='max-height:600px;'><img src='{photo_uri}' /></div>" if photo_uri else ""
        inner = f"<div class='toon-panel'><div>{spk_html}<div class='toon-panel-title' style='margin-top:12px;'>{title_html}</div></div>{img_block}{dlg_html}{narr_html}</div>"

    elif stype == "toon_2panel":
        photo_uri_2 = photos.get(slide.get("photo_slot_2", ""), "")
        top_img = f"<img src='{photo_uri}' />" if photo_uri else ""
        bot_img = f"<img src='{photo_uri_2}' />" if photo_uri_2 else ""
        top_dlg = f"<div class='toon-2bubble'>{_esc(slide.get('topDialogue') or slide.get('title'))}</div>"
        bot_dlg = f"<div class='toon-2bubble'>{_esc(slide.get('bottomDialogue') or slide.get('dialogue'))}</div>" if (slide.get("bottomDialogue") or slide.get("dialogue")) else ""
        narr_html = f"<div class='toon-2narr'>{_esc(slide.get('narration'))}</div>" if slide.get("narration") else ""
        inner = (
            f"<div class='toon-2wrap'>"
            f"<div class='toon-2box'>{top_img}{top_dlg}</div>"
            f"<div class='toon-2box'>{bot_img}{bot_dlg}</div>"
            f"{narr_html}</div>"
        )

    elif stype == "toon_cta":
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl")
        sub_html = f"<div class='feature-sub' style='text-align:center;'>{_fmt_hl(slide.get('subtitle'), '', 'hl')}</div>" if slide.get("subtitle") else ""
        kw = _esc(slide.get("ctaKeyword") or "1 vs 2")
        inner = f"<div class='toon-cta'><div class='toon-cover-title' style='font-size:60px;'>{title_html}</div><div class='toon-cta-box'>{kw}</div>{sub_html}</div>"

    elif stype == "feature":
        num = _esc(slide.get("number") or idx_str)
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl")
        sub_html = f"<div class='feature-sub'>{_fmt_hl(slide.get('subtitle'), '', 'hl')}</div>" if slide.get("subtitle") else ""
        if photo_uri:
            is_dark_top = True
            inner = (
                f"<div class='feature-wrap'><div class='feature-photo'><img src='{photo_uri}' /></div>"
                f"<div class='feature-body'><div class='feature-num'>{num}</div>"
                f"<div class='feature-title'>{title_html}</div>{sub_html}</div></div>"
            )
        else:
            inner = f"<div class='sheet-wrap'><div class='feature-num'>{num}</div><div class='sheet-title'>{title_html}</div>{sub_html}</div>"

    elif stype == "compare":
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl")
        b_title = _esc(slide.get("compareBeforeTitle") or "기존 방식")
        a_title = _esc(slide.get("compareAfterTitle") or "추천 방식")
        b_items = ""
        a_items = ""
        for row in slide.get("compareRows") or []:
            lbl = _esc(row.get("label"))
            b_items += f"<div class='cmp-item'><div class='cmp-item-label'>{lbl}</div><div class='cmp-item-val'>{_esc(row.get('before'))}</div></div>"
            a_items += f"<div class='cmp-item'><div class='cmp-item-label'>{lbl}</div><div class='cmp-item-val'>{_esc(row.get('after'))}</div></div>"
        inner = (
            f"<div class='compare-wrap'><div class='compare-title'>{title_html}</div>"
            f"<div class='compare-grid'>"
            f"<div class='cmp-col before'><div class='cmp-col-head'>{b_title}</div><div class='cmp-items'>{b_items}</div></div>"
            f"<div class='cmp-col after'><div class='cmp-col-head'>{a_title}</div><div class='cmp-items'>{a_items}</div></div>"
            f"</div></div>"
        )

    elif stype == "cta":
        is_dark_top = is_dark_bottom = True
        bg_uri = photo_uri or cover_uri
        cta_cls = "cta-wrap photo-bg" if bg_uri else "cta-wrap solid-bg"
        bg_style = f"background-image: url('{bg_uri}');" if bg_uri else ""
        hi_cls = "hl-photo" if bg_uri else "hl-cta"
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), hi_cls)
        kw_raw = (slide.get("ctaKeyword") or "프로필 링크에서 바로 확인").strip()
        pill_text = f"댓글에 &ldquo;{_esc(kw_raw)}&rdquo;" if len(kw_raw) <= 5 else _esc(kw_raw)
        sub_html = f"<div class='cta-sub'>{_fmt_hl(slide.get('subtitle'), '', hi_cls)}</div>" if slide.get("subtitle") else ""
        inner = f"<div class='{cta_cls}' style=\"{bg_style}\"><div class='cta-title'>{title_html}</div><div class='cta-pill'>{pill_text}</div>{sub_html}</div>"

    else:  # problem / summary
        title_html = _fmt_hl(slide.get("title"), slide.get("highlight"), "hl")
        rows = ""
        for k, bullet in enumerate(slide.get("bullets") or [], start=1):
            rows += f"<div class='clean-row'><div class='clean-idx'>{k:02d}</div><div>{_esc(bullet)}</div></div>"
        honest = (slide.get("honestCon") or "").strip()
        honest_html = (
            f"<div class='honest-box'><div class='honest-lbl'>솔직한 주의사항 · 단점 체크</div>"
            f"<div class='honest-txt'>{_esc(honest)}</div></div>"
            if honest else ""
        )
        inner = f"<div class='sheet-wrap'><div class='sheet-title'>{title_html}</div><div class='clean-list'>{rows}</div>{honest_html}</div>"

    top_cls = "page-num light" if is_dark_top else "page-num"
    bot_cls = "brand-mark light" if is_dark_bottom else "brand-mark"
    page_num_html = f"<div class='{top_cls}'>{idx_str} / {tot_str}</div>" if idx > 0 else ""
    return (
        f"<!DOCTYPE html><html lang='ko'><head><meta charset='UTF-8' /><style>{css}</style></head>"
        f"<body><div class='canvas'>{page_num_html}"
        f"{inner}<div class='{bot_cls}'>{_esc(theme['brandName'])}</div></div></body></html>"
    )


def render_carousel_pngs(
    account: str,
    slides: list[dict],
    photo_bytes: dict[str, bytes] | None = None,
) -> list[bytes]:
    norm = account.lstrip("@").strip().lower()
    theme = ACCOUNT_THEMES.get(norm, {**ACCOUNT_THEMES["home.pick_kr"], "brandName": f"@{norm}"})
    css = _build_css(theme)
    photos = {slot: _data_uri(raw) for slot, raw in (photo_bytes or {}).items() if raw}
    cover_uri = photos.get("photo_1", "")
    total = len(slides)
    rendered: list[bytes] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
            for idx, slide in enumerate(slides):
                doc = _render_slide_html(slide, idx, total, theme, css, photos, cover_uri)
                page.set_content(doc, wait_until="load")
                rendered.append(page.screenshot(type="png"))
        finally:
            browser.close()
    return rendered
