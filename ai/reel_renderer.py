"""9:16 (1080x1920) Instagram Reels MP4 renderer from carousel slide images using Pillow + ffmpeg."""
from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID

from PIL import Image, ImageDraw, ImageFont, ImageOps

REEL_W = 1080
REEL_H = 1920
CARD_W = 1080
CARD_H = 1350
CARD_Y = 246

ACCOUNT_REEL_META = {
    "yagi_bbi": {
        "label": "@yagi_bbi · 삐야기",
        "default_bg": (255, 255, 255),
        "light_pill_bg": (255, 249, 219),
        "light_pill_fg": (59, 46, 40),
        "light_bar_track": (241, 236, 225),
        "light_bar_fill": (59, 46, 40),
        "dark_pill_bg": (36, 28, 23),
        "dark_pill_fg": (253, 230, 138),
        "dark_bar_track": (68, 56, 48),
        "dark_bar_fill": (253, 230, 138),
        "adaptive_bg": False,
    },
    "home.pick_kr": {
        "label": "@home.pick_kr · 살림집",
        "default_bg": (245, 242, 236),
        "light_pill_bg": (234, 229, 220),
        "light_pill_fg": (38, 83, 69),
        "light_bar_track": (226, 220, 210),
        "light_bar_fill": (38, 83, 69),
        "dark_pill_bg": (36, 42, 39),
        "dark_pill_fg": (245, 242, 236),
        "dark_bar_track": (64, 72, 68),
        "dark_bar_fill": (167, 215, 197),
        "adaptive_bg": True,
    },
    "don.zip_kr": {
        "label": "@don.zip_kr · 머니집",
        "default_bg": (244, 247, 251),
        "light_pill_bg": (226, 234, 246),
        "light_pill_fg": (15, 23, 42),
        "light_bar_track": (219, 228, 240),
        "light_bar_fill": (29, 78, 216),
        "dark_pill_bg": (30, 41, 59),
        "dark_pill_fg": (241, 245, 249),
        "dark_bar_track": (51, 65, 85),
        "dark_bar_fill": (59, 130, 246),
        "adaptive_bg": True,
    },
}

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKkr-Bold.otf",
    "C:/Windows/Fonts/NotoSansKR-VF.ttf",
    "C:/Windows/Fonts/malgunbd.ttf",
)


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
    # Only adopt dark canvas when the slide itself has a dark solid header (e.g., don.zip_kr stat_cover/cta);
    # otherwise use the clean warm/cool editorial canvas so lifestyle photos don't tint the backdrop muddy grey.
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if lum < 75:
        return (r, g, b)
    return fallback


def compose_reel_frame(
    slide_raw: bytes,
    account: str,
    slide_index: int,
    total_slides: int,
) -> Image.Image:
    norm = account.lstrip("@").strip().lower()
    meta = ACCOUNT_REEL_META.get(
        norm,
        {
            "label": f"@{norm}" if norm else "Studio Reel",
            "default_bg": (255, 255, 255),
            "light_pill_bg": (242, 242, 242),
            "light_pill_fg": (30, 30, 30),
            "light_bar_track": (230, 230, 230),
            "light_bar_fill": (30, 30, 30),
            "dark_pill_bg": (38, 38, 38),
            "dark_pill_fg": (245, 245, 245),
            "dark_bar_track": (70, 70, 70),
            "dark_bar_fill": (245, 245, 245),
            "adaptive_bg": False,
        },
    )

    with Image.open(io.BytesIO(slide_raw)) as src:
        slide = ImageOps.exif_transpose(src).convert("RGB")

    # Fit slide into 1080x1350 card area without distortion
    scale = min(CARD_W / slide.width, CARD_H / slide.height)
    new_w = max(1, round(slide.width * scale))
    new_h = max(1, round(slide.height * scale))
    resized = slide.resize((new_w, new_h), Image.Resampling.LANCZOS)

    bg_color = (
        _sample_edge_bg(resized, meta["default_bg"])
        if meta["adaptive_bg"]
        else meta["default_bg"]
    )
    is_dark = (0.299 * bg_color[0] + 0.587 * bg_color[1] + 0.114 * bg_color[2]) < 105

    canvas = Image.new("RGB", (REEL_W, REEL_H), bg_color)
    paste_x = (REEL_W - new_w) // 2
    paste_y = CARD_Y + (CARD_H - new_h) // 2
    canvas.paste(resized, (paste_x, paste_y))

    draw = ImageDraw.Draw(canvas)
    pill_bg = meta["dark_pill_bg"] if is_dark else meta["light_pill_bg"]
    pill_fg = meta["dark_pill_fg"] if is_dark else meta["light_pill_fg"]
    track_color = meta["dark_bar_track"] if is_dark else meta["light_bar_track"]
    fill_color = meta["dark_bar_fill"] if is_dark else meta["light_bar_fill"]

    font_brand = _load_font(26)
    font_step = _load_font(24)

    # Top safe-zone brand pill (y = 152..204, safely below IG Reels top overlay)
    label_text = meta["label"]
    bbox = draw.textbbox((0, 0), label_text, font=font_brand)
    text_w = bbox[2] - bbox[0]
    pill_h = 50
    pill_w = text_w + 44
    pill_x = 64
    pill_y = 152
    draw.rounded_rectangle(
        (pill_x, pill_y, pill_x + pill_w, pill_y + pill_h),
        radius=25,
        fill=pill_bg,
    )
    draw.text((pill_x + 22, pill_y + 10), label_text, fill=pill_fg, font=font_brand)

    # Slide counter badge on top-right
    if total_slides > 1:
        step_text = f"{slide_index + 1} / {total_slides}"
        sbbox = draw.textbbox((0, 0), step_text, font=font_step)
        sw = sbbox[2] - sbbox[0]
        step_w = sw + 36
        step_x = REEL_W - 64 - step_w
        draw.rounded_rectangle(
            (step_x, pill_y, step_x + step_w, pill_y + pill_h),
            radius=25,
            fill=pill_bg,
        )
        draw.text((step_x + 18, pill_y + 11), step_text, fill=pill_fg, font=font_step)

        # Bottom safe-zone progress bar (y = 1632, safely above IG Reels bottom caption overlay)
        bar_x0, bar_x1 = 64, REEL_W - 64
        bar_y0, bar_y1 = 1632, 1642
        draw.rounded_rectangle((bar_x0, bar_y0, bar_x1, bar_y1), radius=5, fill=track_color)
        progress_ratio = (slide_index + 1) / total_slides
        prog_x1 = max(bar_x0 + 16, round(bar_x0 + (bar_x1 - bar_x0) * progress_ratio))
        draw.rounded_rectangle((bar_x0, bar_y0, prog_x1, bar_y1), radius=5, fill=fill_color)

    return canvas


def _slide_durations(count: int, custom_seconds: float | None = None) -> list[float]:
    if count <= 1:
        return [max(4.5, custom_seconds or 5.0)]
    if custom_seconds and 1.8 <= custom_seconds <= 8.0:
        return [float(custom_seconds)] * count
    if count <= 5:
        middle = 2.9
    elif count <= 7:
        middle = 2.7
    else:
        middle = 2.5
    durations = [middle] * count
    durations[0] = max(2.4, middle - 0.2)
    durations[-1] = middle + 0.3
    return durations


def render_reel_mp4_for_run(
    run_id: UUID,
    account: str,
    slide_bytes_list: list[bytes],
    seconds_per_slide: float | None = None,
) -> dict:
    """Render a 1080x1920 H.264 + AAC Instagram Reel MP4 into STUDIO_MEDIA_ROOT/{run_id}/reel.mp4."""
    if not slide_bytes_list:
        raise ValueError("릴스로 변환할 슬라이드 이미지가 없습니다.")
    slides = slide_bytes_list[:10]
    media_root = Path(os.getenv("STUDIO_MEDIA_ROOT", "/tmp/studio-media"))
    target_dir = media_root / str(run_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    output_path = target_dir / "reel.mp4"

    durations = _slide_durations(len(slides), seconds_per_slide)
    transition_sec = 0.28

    with tempfile.TemporaryDirectory(prefix="studio-reel-") as tmp_dir:
        tmp = Path(tmp_dir)
        frame_paths: list[Path] = []
        for idx, raw in enumerate(slides):
            frame = compose_reel_frame(raw, account=account, slide_index=idx, total_slides=len(slides))
            fp = tmp / f"frame_{idx:02d}.png"
            frame.save(fp, format="PNG")
            frame_paths.append(fp)

        if len(frame_paths) == 1:
            total_dur = durations[0]
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-t", f"{total_dur:.2f}", "-framerate", "30", "-i", str(frame_paths[0]),
                "-f", "lavfi", "-t", f"{total_dur:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-r", "30",
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                "-shortest", "-movflags", "+faststart",
                str(output_path),
            ]
        else:
            cmd = ["ffmpeg", "-y"]
            for fp, dur in zip(frame_paths, durations):
                cmd.extend(["-loop", "1", "-t", f"{dur:.2f}", "-framerate", "30", "-i", str(fp)])
            audio_idx = len(frame_paths)
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])

            filters: list[str] = ["[0:v]format=yuv420p[v0]"]
            cum_dur = durations[0]
            for i in range(1, len(frame_paths)):
                offset = max(0.2, cum_dur - transition_sec)
                filters.append(
                    f"[v{i - 1}][{i}:v]xfade=transition=smoothleft:duration={transition_sec:.2f}:offset={offset:.2f}[v{i}]"
                )
                cum_dur = offset + durations[i]
            total_dur = cum_dur
            last_v = f"[v{len(frame_paths) - 1}]"
            cmd.extend([
                "-filter_complex", ";".join(filters),
                "-map", last_v,
                "-map", f"{audio_idx}:a",
                "-t", f"{total_dur:.2f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-r", "30",
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart",
                str(output_path),
            ])

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        if proc.returncode != 0 or not output_path.is_file() or output_path.stat().st_size < 1024:
            err_tail = (proc.stderr or "")[-400:]
            raise RuntimeError(f"릴스 MP4 렌더링에 실패했습니다: {err_tail}")

    return {
        "reelPath": str(output_path),
        "durationSeconds": round(total_dur, 1),
        "slideCount": len(slides),
        "fileSizeBytes": output_path.stat().st_size,
    }
