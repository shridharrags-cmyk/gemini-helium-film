"""Post-production: QA contact sheet, kinetic typography overlays, and FFmpeg H.264 mux.

Usage:
  python post/composite_and_mux.py --mode qa --frames-dir /path/to/qa --out-dir /path/to/out
  python post/composite_and_mux.py --mode final --frames-dir /path/to/frames --audio /path/to/score.wav --out-dir /path/to/out
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))

FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]
FONT_CANDIDATES_REG = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
]


def load_font(candidates, size: int):
    for fp in candidates:
        if Path(fp).is_file():
            return ImageFont.truetype(fp, size=size)
    return ImageFont.load_default()


def ease_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def overlay_alpha(t: float, t_in: float, t_out: float, fade: float = 0.55) -> tuple[float, float]:
    """Return (alpha, y_offset_px) for smooth title-safe entrance/exit."""
    if t < t_in or t > t_out:
        return 0.0, 0.0
    if t < t_in + fade:
        p = ease_cubic((t - t_in) / fade)
        return p, (1.0 - p) * 22.0
    if t > t_out - fade:
        p = ease_cubic((t_out - t) / fade)
        return p, -(1.0 - p) * 14.0
    return 1.0, 0.0


def build_qa_sheet(frames_dir: Path, out_dir: Path):
    shots = MANIFEST["shots"]
    tw, th = 640, 360
    cols = 2
    rows = math.ceil(len(shots) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * th), (6, 9, 16))
    draw = ImageDraw.Draw(sheet)
    font = load_font(FONT_CANDIDATES_BOLD, 20)

    found = 0
    for idx, shot in enumerate(shots):
        fp = frames_dir / f"qa_shot_{shot['id']}_f{shot['qa_frame']:04d}.png"
        cx = (idx % cols) * tw
        cy = (idx // cols) * th
        if fp.is_file():
            im = Image.open(fp).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            sheet.paste(im, (cx, cy))
            found += 1
        else:
            draw.rectangle([cx + 4, cy + 4, cx + tw - 4, cy + th - 4], outline=(80, 120, 180), width=2)
            draw.text((cx + 24, cy + th // 2), f"MISSING {fp.name}", fill=(255, 110, 110), font=font)
        draw.rectangle([cx, cy + th - 36, cx + tw, cy + th], fill=(4, 8, 16))
        draw.text((cx + 16, cy + th - 29), shot["label"], fill=(210, 232, 255), font=font)

    out_path = out_dir / "QA_STILLS_SHEET.png"
    sheet.save(out_path)
    print(f"[QA] wrote {out_path} ({found}/{len(shots)} shots)")


def draw_overlay(img: Image.Image, shot: dict, t: float, total_dur: float) -> Image.Image:
    ov = shot["overlay"]
    alpha, dy = overlay_alpha(t, ov["in_sec"], ov["out_sec"])
    w, h = img.size
    rgba = img.convert("RGBA")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    # Subtle cinematic 2.39:1 soft edge bars (light touch: 4.5% top/bottom)
    bar_h = int(h * 0.048)
    d.rectangle([0, 0, w, bar_h], fill=(2, 4, 10, 215))
    d.rectangle([0, h - bar_h, w, h], fill=(2, 4, 10, 215))

    # Minimal progress hairline along bottom bar
    prog = max(0.0, min(1.0, t / total_dur))
    d.rectangle([0, h - 4, int(w * prog), h], fill=(40, 195, 255, 210))

    if alpha > 0.01:
        f_eye = load_font(FONT_CANDIDATES_BOLD, int(h * 0.019))
        f_head = load_font(FONT_CANDIDATES_BOLD, int(h * 0.068))
        f_sub = load_font(FONT_CANDIDATES_REG, int(h * 0.022))

        a_eye = int(215 * alpha)
        a_head = int(250 * alpha)
        a_sub = int(195 * alpha)

        cx = w // 2
        if shot["id"] == "07":
            base_y = int(h * 0.60 + dy)
        else:
            base_y = int(h * 0.72 + dy)

        # Hairline accent
        line_w = int(w * 0.065 * alpha)
        d.line([(cx - line_w, base_y - int(h * 0.024)), (cx + line_w, base_y - int(h * 0.024))], fill=(56, 200, 255, a_eye), width=2)

        def centered_text(y, txt, font, fill):
            bb = d.textbbox((0, 0), txt, font=font)
            tw = bb[2] - bb[0]
            d.text((cx - tw // 2, y), txt, font=font, fill=fill)

        centered_text(base_y - int(h * 0.058), ov["eyebrow"], f_eye, (110, 210, 255, a_eye))
        centered_text(base_y - int(h * 0.008), ov["headline"], f_head, (242, 247, 255, a_head))
        centered_text(base_y + int(h * 0.078), ov["sub"], f_sub, (186, 204, 228, a_sub))

    return Image.alpha_composite(rgba, layer).convert("RGB")


def composite_and_mux(frames_dir: Path, audio_path: Path, out_dir: Path):
    fps = int(MANIFEST["fps"])
    total_frames = int(MANIFEST["total_frames"])
    total_dur = float(MANIFEST["duration_seconds"])
    comp_dir = out_dir / "composited"
    comp_dir.mkdir(parents=True, exist_ok=True)

    # Frame -> shot lookup
    shot_map = {}
    for s in MANIFEST["shots"]:
        for f in range(s["start_frame"], s["end_frame"] + 1):
            shot_map[f] = s

    missing = 0
    for f in range(1, total_frames + 1):
        src = frames_dir / f"frame_{f:04d}.png"
        dst = comp_dir / f"frame_{f:04d}.png"
        if not src.is_file():
            missing += 1
            continue
        if dst.is_file() and dst.stat().st_size > 1000:
            continue
        im = Image.open(src).convert("RGB")
        t = (f - 1) / fps
        out_im = draw_overlay(im, shot_map[f], t, total_dur)
        out_im.save(dst, compress_level=3)

    if missing > 0:
        print(f"[WARN] {missing}/{total_frames} source frames missing — FFmpeg will stop or skip accordingly.")

    final_mp4 = out_dir / "GEMINI_HELIUM_FINAL_1080p.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-start_number", "1",
        "-i", str(comp_dir / "frame_%04d.png"),
        "-i", str(audio_path),
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", "16",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac",
        "-b:a", "256k",
        "-shortest",
        str(final_mp4),
    ]
    print("[FFMPEG]", " ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"[DONE] wrote {final_mp4} ({final_mp4.stat().st_size / (1024*1024):.2f} MB)")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("qa", "final"), required=True)
    p.add_argument("--frames-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--audio", default="")
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.mode == "qa":
        build_qa_sheet(Path(args.frames_dir), out_dir)
    else:
        if not args.audio:
            raise SystemExit("--audio is required for --mode final")
        composite_and_mux(Path(args.frames_dir), Path(args.audio), out_dir)


if __name__ == "__main__":
    main()
