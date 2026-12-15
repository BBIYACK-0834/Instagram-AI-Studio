"""9:16 (1080x1920) Instagram Reels v2 MP4 renderer with full-bleed canvas, 0s hook, motion, loop, and synthesized BGM."""
from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

REEL_W = 1080
REEL_H = 1920
OVERSCAN_W = 1128
OVERSCAN_H = 2006
CARD_W = 1080
CARD_H = 1350
CARD_Y = 264

ACCOUNT_REEL_META = {
    "yagi_bbi": {
        "label": "@yagi_bbi",
        "default_bg": (255, 255, 255),
        "hook_bg": (59, 46, 40),
        "hook_fg": (255, 249, 219),
        "cta_bg": (255, 249, 219),
        "cta_fg": (59, 46, 40),
        "light_bar_track": (241, 236, 225),
        "light_bar_fill": (59, 46, 40),
        "dark_bar_track": (68, 56, 48),
        "dark_bar_fill": (253, 230, 138),
        "full_bleed_blur": False,
        "max_slides": 6,
        "chord_hz": (261.63, 329.63, 392.00, 493.88),  # Light Cmaj7
        "lfo_hz": 0.42,
        "default_cta": "이거 딱 생각나는 친구한테 보내주세요 📩",
    },
    "home.pick_kr": {
        "label": "@home.pick_kr",
        "default_bg": (245, 242, 236),
        "hook_bg": (38, 83, 69),
        "hook_fg": (250, 248, 244),
        "cta_bg": (38, 83, 69),
        "cta_fg": (250, 248, 244),
        "light_bar_track": (226, 220, 210),
        "light_bar_fill": (38, 83, 69),
        "dark_bar_track": (64, 72, 68),
        "dark_bar_fill": (167, 215, 197),
        "full_bleed_blur": True,
        "max_slides": 5,
        "chord_hz": (174.61, 220.00, 261.63, 329.63),  # Warm Fmaj7
        "lfo_hz": 0.28,
        "default_cta": "자취하는 친구한테 슬쩍 보내두세요 📩",
    },
    "don.zip_kr": {
        "label": "@don.zip_kr",
        "default_bg": (244, 246, 250),
        "hook_bg": (27, 100, 218),
        "hook_fg": (255, 255, 255),
        "cta_bg": (25, 31, 40),
        "cta_fg": (255, 255, 255),
        "light_bar_track": (223, 229, 238),
        "light_bar_fill": (49, 130, 246),
        "dark_bar_track": (51, 65, 85),
        "dark_bar_fill": (147, 197, 253),
        "full_bleed_blur": True,
        "max_slides": 5,
        "chord_hz": (146.83, 220.00, 261.63, 329.63),  # Clean Dm9
        "lfo_hz": 0.34,
        "default_cta": "매달 돈 새는 친구·가족한테 바로 보내세요 📩",
    },
}

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKkr-Bold.otf",
    "C:/Windows/Fonts/NotoSansKR-VF.ttf",
    "C:/Windows/Fonts/malgunbd.ttf",
)


def _account_meta(account: str) -> dict:
    norm = (account or "").lstrip("@").strip().lower()
    if norm in ACCOUNT_REEL_META:
        return ACCOUNT_REEL_META[norm]
    # Extra product accounts (STUDIO_PRODUCT_ACCOUNTS) inherit home.pick_kr editorial styling
    base = dict(ACCOUNT_REEL_META["home.pick_kr"])
    base["label"] = f"@{norm}" if norm else "Studio Reel"
    return base


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in _FONT_CANDIDATES_BOLD:
        if os.path.isfile(candidate):
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _sample_edge_bg(card: Image.Image, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    rgb = card.convert("RGB")
    w, _ = rgb.size
    samples = [
        rgb.getpixel((8, 8)),
        rgb.getpixel((w // 2, 8)),
        rgb.getpixel((max(0, w - 9), 8)),
    ]
    r = sum(p[0] for p in samples) // 3
    g = sum(p[1] for p in samples) // 3
    b = sum(p[2] for p in samples) // 3
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if lum < 75:
        return (r, g, b)
    return fallback


def _vertical_feather_mask(width: int, height: int, feather: int = 38) -> Image.Image:
    """Create a vertical alpha mask that softly blends top/bottom edges of the 4:5 card into the 9:16 backdrop."""
    mask = Image.new("L", (width, height), 255)
    f = min(feather, height // 6)
    if f <= 0:
        return mask
    draw = ImageDraw.Draw(mask)
    for y in range(f):
        alpha = round(255 * ((y + 1) / (f + 1)))
        draw.line([(0, y), (width - 1, y)], fill=alpha)
        draw.line([(0, height - 1 - y), (width - 1, height - 1 - y)], fill=alpha)
    return mask


def _draw_centered_pill(
    draw: ImageDraw.ImageDraw,
    text: str,
    y_center: int,
    bg_color: tuple[int, int, int],
    fg_color: tuple[int, int, int],
    max_width: int = 920,
    font_size: int = 36,
    min_font_size: int = 24,
) -> None:
    clean = " ".join((text or "").strip().split())
    if not clean:
        return
    size = font_size
    font = _load_font(size)
    bbox = draw.textbbox((0, 0), clean, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    while tw + 64 > max_width and size > min_font_size:
        size -= 2
        font = _load_font(size)
        bbox = draw.textbbox((0, 0), clean, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if tw + 64 > max_width:
        while len(clean) > 8 and draw.textbbox((0, 0), clean + "…", font=font)[2] + 64 > max_width:
            clean = clean[:-1]
        clean = clean.rstrip() + "…"
        bbox = draw.textbbox((0, 0), clean, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    pad_x = 34
    pad_y = 18
    pill_w = min(max_width, tw + pad_x * 2)
    pill_h = th + pad_y * 2
    x0 = (REEL_W - pill_w) // 2
    y0 = y_center - pill_h // 2
    draw.rounded_rectangle((x0, y0, x0 + pill_w, y0 + pill_h), radius=pill_h // 2, fill=bg_color)
    tx = (REEL_W - tw) // 2 - bbox[0]
    ty = y0 + (pill_h - th) // 2 - bbox[1]
    draw.text((tx, ty), clean, fill=fg_color, font=font)


def select_reel_slides(
    slide_bytes_list: list[bytes],
    account: str,
    slide_texts: list[str] | None = None,
) -> tuple[list[bytes], list[str]]:
    """Curate the highest-retention 3~5 slides (or up to 6 cuts for narrative comics) for punchy 9~13s Reels."""
    meta = _account_meta(account)
    cap = int(meta.get("max_slides", 5))
    total = len(slide_bytes_list)
    texts = [str(t or "") for t in (slide_texts or [])]
    if len(texts) < total:
        texts.extend([""] * (total - len(texts)))

    if total <= cap:
        return list(slide_bytes_list), texts[:total]

    if cap >= 6:
        # Story comics keep consecutive cuts from the start so narrative stays intact
        indices = list(range(cap))
    else:
        # Editorial/product carousels: Cover(0) -> Empathy(1) -> Feature(2) -> Trust/Comparison(-2) -> CTA(-1)
        raw_indices = [0, 1, 2, total - 2, total - 1]
        indices = []
        for idx in raw_indices:
            if 0 <= idx < total and idx not in indices:
                indices.append(idx)
    return [slide_bytes_list[i] for i in indices], [texts[i] for i in indices]


def compose_reel_frame(
    slide_raw: bytes,
    account: str,
    slide_index: int,
    total_slides: int,
    reel_hook: str = "",
    reel_cta: str = "",
) -> Image.Image:
    meta = _account_meta(account)

    with Image.open(io.BytesIO(slide_raw)) as src:
        slide = ImageOps.exif_transpose(src).convert("RGB")

    scale = min(CARD_W / slide.width, CARD_H / slide.height)
    new_w = max(1, round(slide.width * scale))
    new_h = max(1, round(slide.height * scale))
    resized = slide.resize((new_w, new_h), Image.Resampling.LANCZOS)

    bg_color = _sample_edge_bg(resized, meta["default_bg"]) if meta["full_bleed_blur"] else meta["default_bg"]
    is_dark = (0.299 * bg_color[0] + 0.587 * bg_color[1] + 0.114 * bg_color[2]) < 105

    if meta["full_bleed_blur"]:
        # Full-bleed 9:16 ambient blurred backdrop removes letterbox "repost" borders
        blurred = ImageOps.fit(slide, (REEL_W, REEL_H), method=Image.Resampling.LANCZOS)
        blurred = blurred.filter(ImageFilter.GaussianBlur(radius=30))
        tint = Image.new("RGB", (REEL_W, REEL_H), bg_color)
        canvas = Image.blend(blurred, tint, alpha=0.40)
        paste_x = (REEL_W - new_w) // 2
        paste_y = CARD_Y + (CARD_H - new_h) // 2
        feather_mask = _vertical_feather_mask(new_w, new_h, feather=36)
        canvas.paste(resized, (paste_x, paste_y), feather_mask)
    else:
        canvas = Image.new("RGB", (REEL_W, REEL_H), bg_color)
        paste_x = (REEL_W - new_w) // 2
        paste_y = CARD_Y + (CARD_H - new_h) // 2
        canvas.paste(resized, (paste_x, paste_y))

    draw = ImageDraw.Draw(canvas)
    track_color = meta["dark_bar_track"] if is_dark else meta["light_bar_track"]
    fill_color = meta["dark_bar_fill"] if is_dark else meta["light_bar_fill"]

    # 0-second fresh Hook banner on slide 0 (top safe-zone, instant visibility at t=0.0s, no fade-in)
    if slide_index == 0 and reel_hook.strip():
        _draw_centered_pill(
            draw,
            text=reel_hook.strip(),
            y_center=198,
            bg_color=meta["hook_bg"],
            fg_color=meta["hook_fg"],
            font_size=36,
        )

    # Bottom safe-zone DM-share / save CTA pill on the final slide
    if slide_index == total_slides - 1:
        cta_text = reel_cta.strip() or meta.get("default_cta", "")
        if cta_text:
            _draw_centered_pill(
                draw,
                text=cta_text,
                y_center=1572,
                bg_color=meta["cta_bg"],
                fg_color=meta["cta_fg"],
                font_size=30,
                min_font_size=22,
            )

    # Minimal subtle bottom progress bar only (removed 1/7 page counter & bulky brand pill)
    if total_slides > 1:
        bar_x0, bar_x1 = 96, REEL_W - 96
        bar_y0, bar_y1 = 1646, 1652
        draw.rounded_rectangle((bar_x0, bar_y0, bar_x1, bar_y1), radius=3, fill=track_color)
        progress_ratio = (slide_index + 1) / total_slides
        prog_x1 = max(bar_x0 + 18, round(bar_x0 + (bar_x1 - bar_x0) * progress_ratio))
        draw.rounded_rectangle((bar_x0, bar_y0, prog_x1, bar_y1), radius=3, fill=fill_color)

    return canvas


def _slide_durations(
    count: int,
    custom_seconds: float | None = None,
    slide_texts: list[str] | None = None,
) -> list[float]:
    if count <= 1:
        return [max(4.5, custom_seconds or 5.0)]
    if custom_seconds and 1.5 <= custom_seconds <= 8.0:
        return [float(custom_seconds)] * count

    if slide_texts and any((t or "").strip() for t in slide_texts):
        durations: list[float] = []
        for idx in range(count):
            char_len = len((slide_texts[idx] if idx < len(slide_texts) else "").strip())
            if idx == 0:
                # Snappy opening so motion/transition fires well before 3s skip mark
                dur = max(1.85, min(2.35, 1.75 + char_len * 0.011))
            elif idx == count - 1:
                dur = max(2.2, min(3.0, 2.0 + char_len * 0.013))
            else:
                dur = max(1.9, min(3.2, 1.65 + char_len * 0.016))
            durations.append(round(dur, 2))
        return durations

    # Fast, retention-focused default pacing (~10-12.5s total for 5-6 slides)
    if count <= 5:
        middle = 2.15
    else:
        middle = 1.95
    durations = [middle] * count
    durations[0] = 1.9
    durations[-1] = 2.35
    return durations


def _custom_bgm_path(account: str) -> Path | None:
    norm = (account or "").lstrip("@").strip().lower()
    bgm_dir = Path(__file__).resolve().parent / "assets" / "bgm"
    if not bgm_dir.is_dir():
        return None
    for stem in (norm, "default"):
        for ext in (".mp3", ".m4a", ".wav", ".aac"):
            cand = bgm_dir / f"{stem}{ext}"
            if cand.is_file():
                return cand
    return None


def _build_ambient_audio_source(account: str) -> tuple[list[str], str]:
    """Return ffmpeg input args and audio post-filter for gentle copyright-free ambient BGM."""
    custom = _custom_bgm_path(account)
    if custom is not None:
        return ["-stream_loop", "-1", "-i", str(custom)], "volume=0.22"

    meta = _account_meta(account)
    f1, f2, f3, f4 = meta["chord_hz"]
    lfo = float(meta["lfo_hz"])
    left = (
        f"0.055*(sin(2*PI*{f1:.2f}*t)+0.80*sin(2*PI*{f2:.2f}*t)"
        f"+0.65*sin(2*PI*{f3:.2f}*t)+0.45*sin(2*PI*{f4:.2f}*t))"
        f"*(0.72+0.28*sin(2*PI*{lfo:.2f}*t))"
    )
    right = (
        f"0.055*(sin(2*PI*{f1 + 0.35:.2f}*t)+0.80*sin(2*PI*{f2 - 0.30:.2f}*t)"
        f"+0.65*sin(2*PI*{f3 + 0.25:.2f}*t)+0.45*sin(2*PI*{f4 - 0.20:.2f}*t))"
        f"*(0.72+0.28*cos(2*PI*{lfo:.2f}*t))"
    )
    expr = f"aevalsrc=exprs='{left}|{right}':s=48000:c=stereo"
    return ["-f", "lavfi", "-i", expr], "highpass=f=90,lowpass=f=850"


def _motion_crop_expr(slide_idx: int, duration: float) -> str:
    """Fast, zero-jitter Ken Burns pan on 1128x2006 overscanned frame -> 1080x1920."""
    dur = max(0.5, duration)
    mode = slide_idx % 4
    if mode == 0:
        # Gentle drift right
        return f"crop={REEL_W}:{REEL_H}:x='(iw-ow)*min(1,t/{dur:.2f})':y='(ih-oh)/2'"
    if mode == 1:
        # Gentle drift left
        return f"crop={REEL_W}:{REEL_H}:x='(iw-ow)*(1-min(1,t/{dur:.2f}))':y='(ih-oh)/2'"
    if mode == 2:
        # Gentle drift down
        return f"crop={REEL_W}:{REEL_H}:x='(iw-ow)/2':y='(ih-oh)*min(1,t/{dur:.2f})'"
    # Gentle drift up
    return f"crop={REEL_W}:{REEL_H}:x='(iw-ow)/2':y='(ih-oh)*(1-min(1,t/{dur:.2f}))'"


def _build_ffmpeg_cmd(
    frame_paths: list[Path],
    durations: list[float],
    account: str,
    output_path: Path,
    use_ambient_audio: bool,
) -> tuple[list[str], float]:
    transition_sec = 0.24
    loop_sec = 0.50 if len(frame_paths) >= 2 else 0.0
    loop_xfade = 0.28 if len(frame_paths) >= 2 else 0.0

    cmd = ["ffmpeg", "-y"]
    clip_paths = list(frame_paths)
    clip_durs = list(durations)
    if loop_sec > 0:
        # Seamless loop tail: gently morph final slide back into frame 0 for invisible replay loop
        clip_paths.append(frame_paths[0])
        clip_durs.append(loop_sec)

    for fp, dur in zip(clip_paths, clip_durs):
        cmd.extend(["-loop", "1", "-t", f"{dur:.2f}", "-framerate", "30", "-i", str(fp)])

    audio_idx = len(clip_paths)
    if use_ambient_audio:
        audio_in, audio_post = _build_ambient_audio_source(account)
        cmd.extend(audio_in)
    else:
        cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
        audio_post = ""

    filters: list[str] = []
    for i, dur in enumerate(clip_durs):
        crop_filter = _motion_crop_expr(i, dur) if i < len(frame_paths) else f"crop={REEL_W}:{REEL_H}:x='0':y='(ih-oh)/2'"
        filters.append(f"[{i}:v]{crop_filter},format=yuv420p,setsar=1[m{i}]")

    if len(clip_paths) == 1:
        total_dur = clip_durs[0]
        last_v = "[m0]"
    else:
        cum_dur = clip_durs[0]
        prev = "[m0]"
        for i in range(1, len(clip_paths)):
            is_loop_tail = loop_sec > 0 and i == len(clip_paths) - 1
            xdur = loop_xfade if is_loop_tail else transition_sec
            xtype = "fade" if is_loop_tail else "smoothleft"
            offset = max(0.2, cum_dur - xdur)
            out_label = f"[v{i}]"
            filters.append(f"{prev}[m{i}]xfade=transition={xtype}:duration={xdur:.2f}:offset={offset:.2f}{out_label}")
            prev = out_label
            cum_dur = offset + clip_durs[i]
        total_dur = cum_dur
        last_v = prev

    fade_out_st = max(0.4, total_dur - 0.70)
    if use_ambient_audio:
        chain = f"{audio_post},afade=t=in:st=0:d=0.55,afade=t=out:st={fade_out_st:.2f}:d=0.70"
        filters.append(f"[{audio_idx}:a]{chain}[aout]")
        audio_map = "[aout]"
    else:
        audio_map = f"{audio_idx}:a"

    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", last_v,
        "-map", audio_map,
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(output_path),
    ])
    return cmd, total_dur


def render_reel_mp4_for_run(
    run_id: UUID,
    account: str,
    slide_bytes_list: list[bytes],
    seconds_per_slide: float | None = None,
    reel_hook: str = "",
    reel_cta: str = "",
    slide_texts: list[str] | None = None,
) -> dict:
    """Render a 1080x1920 H.264 + AAC Instagram Reel v2 MP4 into STUDIO_MEDIA_ROOT/{run_id}/reel.mp4."""
    if not slide_bytes_list:
        raise ValueError("릴스로 변환할 슬라이드 이미지가 없습니다.")

    selected_slides, selected_texts = select_reel_slides(slide_bytes_list[:10], account, slide_texts)
    media_root = Path(os.getenv("STUDIO_MEDIA_ROOT", "/tmp/studio-media"))
    target_dir = media_root / str(run_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    output_path = target_dir / "reel.mp4"

    durations = _slide_durations(len(selected_slides), seconds_per_slide, selected_texts)

    with tempfile.TemporaryDirectory(prefix="studio-reel-") as tmp_dir:
        tmp = Path(tmp_dir)
        frame_paths: list[Path] = []
        for idx, raw in enumerate(selected_slides):
            frame = compose_reel_frame(
                raw,
                account=account,
                slide_index=idx,
                total_slides=len(selected_slides),
                reel_hook=reel_hook,
                reel_cta=reel_cta,
            )
            overscanned = frame.resize((OVERSCAN_W, OVERSCAN_H), Image.Resampling.LANCZOS)
            fp = tmp / f"frame_{idx:02d}.png"
            overscanned.save(fp, format="PNG")
            frame_paths.append(fp)

        audio_mode = "ambient_synth" if _custom_bgm_path(account) is None else "custom_bgm"
        cmd, total_dur = _build_ffmpeg_cmd(frame_paths, durations, account, output_path, use_ambient_audio=True)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        if proc.returncode != 0 or not output_path.is_file() or output_path.stat().st_size < 1024:
            # Fault-tolerant fallback to silent track if synthesized filter fails on a minimal ffmpeg build
            audio_mode = "silent_fallback"
            cmd, total_dur = _build_ffmpeg_cmd(frame_paths, durations, account, output_path, use_ambient_audio=False)
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
            if proc.returncode != 0 or not output_path.is_file() or output_path.stat().st_size < 1024:
                err_tail = (proc.stderr or "")[-400:]
                raise RuntimeError(f"릴스 MP4 렌더링에 실패했습니다: {err_tail}")

    return {
        "reelPath": str(output_path),
        "durationSeconds": round(total_dur, 1),
        "slideCount": len(selected_slides),
        "sourceSlideCount": len(slide_bytes_list[:10]),
        "audioMode": audio_mode,
        "loopEnabled": len(selected_slides) >= 2,
        "fileSizeBytes": output_path.stat().st_size,
    }
