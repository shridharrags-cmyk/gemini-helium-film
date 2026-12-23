"""Procedural Blender Cycles 3D film runner for GEMINI HELIUM (7 hero shots, swarm-upgraded v2).

Usage inside Blender:
  blender --background --python scenes/build_film.py -- --mode qa --output /path/to/out
  blender --background --python scenes/build_film.py -- --mode final --shot 01 --output /path/to/out
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402
import shots_orbital  # noqa: E402
import shots_swarm_forge  # noqa: E402
import shots_hero_stars  # noqa: E402

MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))

BUILDERS = {
    "01": shots_orbital.build_shot_01,
    "02": shots_orbital.build_shot_02,
    "03": shots_orbital.build_shot_03,
    "04": shots_swarm_forge.build_shot_04,
    "05": shots_swarm_forge.build_shot_05,
    "06": shots_hero_stars.build_shot_06,
    "07": shots_hero_stars.build_shot_07,
}


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("qa", "final"), default="qa")
    p.add_argument("--res-preset", choices=("qa", "final"), default="", help="Override resolution preset independently of mode")
    p.add_argument("--shot", default="all", help="Shot id '01'..'07' or 'all'")
    p.add_argument("--output", required=True, help="Output folder for PNG frames")
    p.add_argument("--samples", type=int, default=0, help="Override sample count")
    p.add_argument("--start-frame", type=int, default=0, help="Optional inclusive chunk start frame")
    p.add_argument("--end-frame", type=int, default=0, help="Optional inclusive chunk end frame")
    p.add_argument("--no-motion-blur", action="store_true", help="Disable motion blur for faster CPU sequence renders")
    return p.parse_args(argv)


def main():
    args = parse_args()
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    res_key = args.res_preset if args.res_preset else args.mode
    res_w, res_h = MANIFEST["resolution"][res_key]
    samples = args.samples if args.samples > 0 else MANIFEST["samples"][args.mode]

    selected = [s for s in MANIFEST["shots"] if args.shot == "all" or s["id"] == args.shot]
    if not selected:
        raise SystemExit(f"No matching shot for --shot={args.shot}")

    summary = {"mode": args.mode, "resolution": [res_w, res_h], "samples": samples, "shots": []}

    for shot in selected:
        t0 = time.time()
        scene = common.reset_scene()
        dev = common.configure_cycles(
            scene,
            width=res_w,
            height=res_h,
            samples=samples,
            fps=MANIFEST["fps"],
            use_motion_blur=(args.mode == "final" and not args.no_motion_blur),
            exposure=-0.3,
        )
        scene.frame_start = shot["start_frame"]
        scene.frame_end = shot["end_frame"]
        BUILDERS[shot["id"]](scene, shot)
        common.add_compositor_bloom(scene, glare_threshold=1.8, glare_mix=-0.72)

        if args.mode == "qa":
            frame = shot["qa_frame"]
            out_file = out_dir / f"qa_shot_{shot['id']}_f{frame:04d}.png"
            scene.frame_set(frame)
            scene.render.filepath = str(out_file)
            bpy.ops.render.render(write_still=True)
            rendered = 1
        else:
            rendered = 0
            frames_dir = out_dir / "frames"
            frames_dir.mkdir(parents=True, exist_ok=True)
            rs = max(shot["start_frame"], args.start_frame) if args.start_frame > 0 else shot["start_frame"]
            re_ = min(shot["end_frame"], args.end_frame) if args.end_frame > 0 else shot["end_frame"]
            for f in range(rs, re_ + 1):
                fp = frames_dir / f"frame_{f:04d}.png"
                if fp.exists() and fp.stat().st_size > 1000:
                    continue
                scene.frame_set(f)
                scene.render.filepath = str(fp)
                bpy.ops.render.render(write_still=True)
                rendered += 1

        elapsed = round(time.time() - t0, 2)
        summary["shots"].append({"id": shot["id"], "device": dev, "rendered": rendered, "seconds": elapsed})
        print(f"[SHOT {shot['id']}] device={dev['backend']} rendered={rendered} elapsed={elapsed}s", flush=True)

    (out_dir / f"render_report_{args.mode}_{args.shot}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
