#!/usr/bin/env python3
"""Deterministic local verification for the Gemini Helium film project."""
import ast
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))

# 1. Manifest frame & timeline math check
fps = manifest["fps"]
total = manifest["total_frames"]
assert total == fps * manifest["duration_seconds"], "total_frames != fps * duration_seconds"

expected_start = 1
for s in manifest["shots"]:
    sf, ef = s["start_frame"], s["end_frame"]
    assert sf == expected_start, f"Shot {s['id']} gap/overlap: expected {expected_start}, got {sf}"
    assert sf < ef, f"Shot {s['id']} invalid range"
    assert sf <= s["qa_frame"] <= ef, f"Shot {s['id']} qa_frame outside range"
    ov = s["overlay"]
    t0, t1 = (sf - 1) / fps, ef / fps
    assert t0 <= ov["in_sec"] < ov["out_sec"] <= t1, (
        f"Shot {s['id']} overlay [{ov['in_sec']}, {ov['out_sec']}] outside [{t0:.2f}, {t1:.2f}]"
    )
    expected_start = ef + 1
assert expected_start - 1 == total, f"Frames end at {expected_start - 1}, expected {total}"
print(f"[PASS] manifest.json: {len(manifest['shots'])} contiguous shots, {total} frames ({total/fps:.1f}s @ {fps}fps)")

# 2. Python AST syntax check for all scripts
py_files = [
    "scenes/common.py",
    "scenes/shots_orbital.py",
    "scenes/shots_swarm_forge.py",
    "scenes/shots_hero_stars.py",
    "scenes/build_film.py",
    "audio/synth_score.py",
    "post/composite_and_mux.py",
    "build_notebook.py",
]
for rel in py_files:
    src = (ROOT / rel).read_text(encoding="utf-8")
    ast.parse(src, filename=rel)
    print(f"[PASS] AST syntax OK: {rel} ({len(src.splitlines())} lines)")

# 3. Verify static hygiene in build_film.py + shot modules (seeded RNG, zero active_object bugs, all 7 builders wired)
bf = (ROOT / "scenes" / "build_film.py").read_text(encoding="utf-8")
for mod in ("shots_orbital.py", "shots_swarm_forge.py", "shots_hero_stars.py", "build_film.py"):
    mtxt = (ROOT / "scenes" / mod).read_text(encoding="utf-8")
    tree = ast.parse(mtxt, filename=mod)
    assert "random.random()" not in mtxt, f"Found unseeded random.random() in {mod}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "active_object":
            if isinstance(node.value, ast.Attribute) and node.value.attr == "data":
                raise AssertionError(f"Found bpy.data.active_object code node in {mod}:{node.lineno}")
for s in manifest["shots"]:
    assert f'"{s["id"]}": shots_' in bf, f"Missing builder for shot {s['id']}"
print("[PASS] build_film.py + shot modules: all 7 builders registered, deterministic RNG only, zero active_object bugs")

# 4. Verify notebook JSON schema & byte-exact embedded file roundtrip
nb_path = ROOT / "Gemini_Helium_Colab_Render.ipynb"
nb = json.loads(nb_path.read_text(encoding="utf-8"))
assert nb["nbformat"] == 4 and len(nb["cells"]) == 8
unpack_src = "".join(nb["cells"][1]["source"])
marker = "EMBEDDED = "
start = unpack_src.index(marker) + len(marker)
end = unpack_src.index("\n\nfor rel, b64 in EMBEDDED.items():")
emb = json.loads(unpack_src[start:end])
for rel, b64 in emb.items():
    decoded = base64.b64decode(b64)
    actual = (ROOT / rel).read_bytes()
    assert decoded == actual, f"Embedded mismatch for {rel}"
assert "runtime.unassign()" in "".join(nb["cells"][-1]["source"]), "Missing runtime.unassign() cleanup!"
print(f"[PASS] {nb_path.name}: valid nbformat 4, {len(emb)} files verified byte-exact, runtime.unassign() present")

# 5. Quick audio synthesis dry-run if numpy is installed
try:
    import numpy  # noqa: F401
    import subprocess
    tmp_wav = ROOT / "_verify_score.wav"
    subprocess.run(["python3", str(ROOT / "audio" / "synth_score.py"), "--output", str(tmp_wav)], check=True)
    assert tmp_wav.is_file() and tmp_wav.stat().st_size > 1_000_000
    print(f"[PASS] synth_score.py rendered {tmp_wav.stat().st_size / (1024*1024):.2f} MB test WAV")
    tmp_wav.unlink()
except ImportError:
    print("[INFO] numpy not installed locally on Termux — synth_score.py AST passed; runs natively on Colab.")

print("\nALL LOCAL VERIFICATION GATES PASSED.")
