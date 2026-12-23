#!/usr/bin/env python3
"""Generate self-contained zero-tunnel Gemini_Helium_Colab_Render.ipynb."""
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = [
    "manifest.json",
    "scenes/common.py",
    "scenes/shots_orbital.py",
    "scenes/shots_swarm_forge.py",
    "scenes/shots_hero_stars.py",
    "scenes/build_film.py",
    "audio/synth_score.py",
    "post/composite_and_mux.py",
]

embedded = {}
for rel in FILES:
    raw = (ROOT / rel).read_bytes()
    embedded[rel] = base64.b64encode(raw).decode("ascii")


def md_cell(text: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": [line + "\n" for line in text.splitlines()],
    }


def code_cell(text: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [line + "\n" for line in text.splitlines()],
    }


unpack_code = f'''import base64, json, os
from pathlib import Path

# Toggle Google Drive persistence (recommended for disconnect-proof renders)
USE_DRIVE = True
if USE_DRIVE:
    from google.colab import drive
    drive.mount("/content/drive")
    WORK_ROOT = Path("/content/drive/MyDrive/gemini_helium_film")
else:
    WORK_ROOT = Path("/content/gemini_helium_film")

PROJ_DIR = Path("/content/gemini_helium_src")
OUT_DIR = WORK_ROOT / "output"
QA_DIR = WORK_ROOT / "qa"
PROJ_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR.mkdir(parents=True, exist_ok=True)
QA_DIR.mkdir(parents=True, exist_ok=True)

EMBEDDED = {json.dumps(embedded, indent=2)}

for rel, b64 in EMBEDDED.items():
    p = PROJ_DIR / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(base64.b64decode(b64))
    print(f"Unpacked {{rel}} ({{p.stat().st_size}} bytes)")

print("Project ready:", PROJ_DIR)
print("Persistent outputs:", WORK_ROOT)
'''

install_code = '''import subprocess, shutil
from pathlib import Path

# 1. Verify GPU runtime
print("=== GPU CHECK ===")
subprocess.run(["nvidia-smi"], check=False)

# 2. Install FFmpeg, fonts, Pillow, NumPy
subprocess.run(["apt-get", "-qq", "update"], check=True)
subprocess.run(["apt-get", "-qq", "install", "-y", "ffmpeg", "fonts-dejavu-core", "fonts-liberation", "xz-utils", "libgl1", "libxi6", "libxkbcommon0", "libsm6", "libxrender1"], check=True)
subprocess.run(["pip", "install", "-q", "numpy", "pillow"], check=True)

# 3. Install Blender 4.3.2 LTS headless tarball (fast & CUDA/OptiX ready)
BLENDER_VER = "4.3.2"
BLENDER_DIR = Path(f"/opt/blender-{BLENDER_VER}-linux-x64")
BLENDER_BIN = BLENDER_DIR / "blender"
if not BLENDER_BIN.is_file():
    tar_url = f"https://download.blender.org/release/Blender4.3/blender-{BLENDER_VER}-linux-x64.tar.xz"
    tar_path = "/tmp/blender.tar.xz"
    print("Downloading", tar_url)
    subprocess.run(["curl", "-sSL", "-o", tar_path, tar_url], check=True)
    subprocess.run(["tar", "-xf", tar_path, "-C", "/opt"], check=True)
    Path(tar_path).unlink(missing_ok=True)

res = subprocess.run([str(BLENDER_BIN), "--version"], capture_output=True, text=True, check=True)
print(res.stdout.splitlines()[0])
print("FFmpeg:", shutil.which("ffmpeg"))
'''

qa_code = '''import subprocess
from IPython.display import Image, display

# Gate 1: Render 1 mid-frame still from all 7 shots at 1280x720 (32 samples)
subprocess.run([
    str(BLENDER_BIN), "--background",
    "--python", str(PROJ_DIR / "scenes" / "build_film.py"),
    "--", "--mode", "qa", "--shot", "all", "--output", str(QA_DIR)
], check=True)

subprocess.run([
    "python3", str(PROJ_DIR / "post" / "composite_and_mux.py"),
    "--mode", "qa", "--frames-dir", str(QA_DIR), "--out-dir", str(QA_DIR)
], check=True)

sheet = QA_DIR / "QA_STILLS_SHEET.png"
print("Saved QA contact sheet:", sheet)
display(Image(filename=str(sheet)))
'''

audio_code = '''import subprocess
AUDIO_WAV = WORK_ROOT / "gemini_helium_score.wav"
subprocess.run([
    "python3", str(PROJ_DIR / "audio" / "synth_score.py"),
    "--output", str(AUDIO_WAV)
], check=True)
print("Score ready:", AUDIO_WAV, f"({AUDIO_WAV.stat().st_size / (1024*1024):.2f} MB)")
'''

render_code = '''import subprocess

# Gate 2: Full 1920x1080 Cycles GPU render (resumable: existing PNG frames are skipped!)
RUN_FINAL_RENDER = True
SHOT_FILTER = "all"   # or "01" .. "07" to render one shot at a time
FINAL_SAMPLES = 96    # 64 = faster on T4, 96 = hero L4/A100, 128+ = cinema max

if RUN_FINAL_RENDER:
    subprocess.run([
        str(BLENDER_BIN), "--background",
        "--python", str(PROJ_DIR / "scenes" / "build_film.py"),
        "--", "--mode", "final",
        "--shot", SHOT_FILTER,
        "--samples", str(FINAL_SAMPLES),
        "--output", str(OUT_DIR)
    ], check=True)
else:
    print("Skipped final render (RUN_FINAL_RENDER=False).")
'''

mux_code = '''import subprocess
from pathlib import Path

# Gate 3: Composite kinetic typography & mux 48kHz stereo soundtrack into final MP4
FRAMES_DIR = OUT_DIR / "frames"
FINAL_MP4 = OUT_DIR / "GEMINI_HELIUM_FINAL_1080p.mp4"

if FRAMES_DIR.is_dir():
    subprocess.run([
        "python3", str(PROJ_DIR / "post" / "composite_and_mux.py"),
        "--mode", "final",
        "--frames-dir", str(FRAMES_DIR),
        "--audio", str(AUDIO_WAV),
        "--out-dir", str(OUT_DIR)
    ], check=True)
    print("FINAL VIDEO READY:", FINAL_MP4)
else:
    print("No frames directory found yet — run Gate 2 first.")
'''

cleanup_code = '''# Automatically release GPU runtime when done so you never burn idle credits.
AUTO_UNASSIGN = True
if AUTO_UNASSIGN:
    from google.colab import runtime
    print("All outputs saved to Drive. Unassigning runtime...")
    runtime.unassign()
else:
    print("AUTO_UNASSIGN=False — remember to disconnect runtime manually!")
'''

nb = {
    "nbformat": 4,
    "nbformat_minor": 5,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
        "accelerator": "GPU",
        "colab": {"name": "Gemini_Helium_Colab_Render.ipynb", "provenance": []},
    },
    "cells": [
        md_cell(
            "# GEMINI HELIUM — Zero-Tunnel Colab GPU Film Renderer\n\n"
            "Self-contained **Blender 4.3.2 LTS Cycles GPU** + **48kHz procedural audio** + **FFmpeg H.264** pipeline.\n\n"
            "**Before running:** `Runtime → Change runtime type → GPU` (T4 works; **L4 or A100** recommended for 1080p @ 96 samples).\n"
            "Every QA still, animation frame, WAV score, and final MP4 checkpoints straight to Google Drive (`MyDrive/gemini_helium_film/`) with **no tunnels**."
        ),
        code_cell(unpack_code),
        code_cell(install_code),
        code_cell(qa_code),
        code_cell(audio_code),
        code_cell(render_code),
        code_cell(mux_code),
        code_cell(cleanup_code),
    ],
}

out_nb = ROOT / "Gemini_Helium_Colab_Render.ipynb"
out_nb.write_text(json.dumps(nb, indent=2), encoding="utf-8")
print(f"Wrote {out_nb} ({out_nb.stat().st_size} bytes, {len(nb['cells'])} cells)")
