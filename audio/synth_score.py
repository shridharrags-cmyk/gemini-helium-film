"""Procedural 48kHz stereo cinematic score for GEMINI HELIUM (pure NumPy + wave).

Usage:
  python audio/synth_score.py --output /path/to/gemini_helium_score.wav
"""
from __future__ import annotations

import argparse
import json
import math
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
SR = 48000


def note_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def smooth_env(n: int, atk_s: float = 0.02, rel_s: float = 0.15) -> np.ndarray:
    env = np.ones(n, dtype=np.float32)
    a = min(n, max(1, int(atk_s * SR)))
    r = min(n, max(1, int(rel_s * SR)))
    env[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32) ** 1.5
    env[-r:] *= np.linspace(1.0, 0.0, r, dtype=np.float32) ** 1.6
    return env


def add_stereo(mix_l: np.ndarray, mix_r: np.ndarray, start_s: float, sig: np.ndarray, pan: float = 0.0, gain: float = 1.0):
    i0 = int(start_s * SR)
    i1 = min(len(mix_l), i0 + len(sig))
    if i1 <= i0 or i0 < 0:
        return
    seg = sig[: i1 - i0] * gain
    gl = math.cos((pan + 1.0) * math.pi * 0.25)
    gr = math.sin((pan + 1.0) * math.pi * 0.25)
    mix_l[i0:i1] += seg * gl
    mix_r[i0:i1] += seg * gr


def add_impact(mix_l, mix_r, t_s: float, gain: float = 0.34, pitch_hi: float = 140.0, pitch_lo: float = 34.0, dur: float = 1.6):
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = pitch_lo + (pitch_hi - pitch_lo) * np.exp(-t * 9.5)
    phase = 2.0 * np.pi * np.cumsum(f) / SR
    sig = np.sin(phase) * np.exp(-t * 3.1)
    # Soft punch transient
    click = np.random.default_rng(int(t_s * 100) + 7).normal(0, 1, n).astype(np.float32) * np.exp(-t * 48.0) * 0.22
    add_stereo(mix_l, mix_r, t_s, sig + click, pan=0.0, gain=gain)


def add_bell(mix_l, mix_r, t_s: float, midi: float, dur: float = 2.4, pan: float = 0.0, gain: float = 0.08):
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f0 = note_hz(midi)
    sig = (
        np.sin(2 * np.pi * f0 * t) * 0.65
        + np.sin(2 * np.pi * (f0 * 2.002) * t) * 0.22 * np.exp(-t * 1.9)
        + np.sin(2 * np.pi * (f0 * 3.005) * t) * 0.13 * np.exp(-t * 3.2)
    )
    sig *= smooth_env(n, 0.008, dur * 0.85) * np.exp(-t * 1.45)
    add_stereo(mix_l, mix_r, t_s, sig, pan=pan, gain=gain)


def build_score(output_path: Path):
    dur_s = float(MANIFEST["duration_seconds"])
    fps = float(MANIFEST["fps"])
    total_n = int(dur_s * SR)
    t = np.arange(total_n, dtype=np.float32) / SR
    rng = np.random.default_rng(202612)

    mix_l = np.zeros(total_n, dtype=np.float32)
    mix_r = np.zeros(total_n, dtype=np.float32)

    # 1. Deep evolving sub-bass + D minor9/major9 pad bed
    f_d1, f_a1, f_f2, f_e2 = note_hz(26), note_hz(33), note_hz(41), note_hz(40)
    lfo = 0.55 + 0.45 * np.sin(2 * np.pi * 0.09 * t)
    master_bed_env = smooth_env(total_n, 1.4, 3.8)
    drone_l = (
        np.sin(2 * np.pi * f_d1 * t) * 0.20
        + np.sin(2 * np.pi * (f_a1 * 0.999) * t) * 0.10 * lfo
        + np.sin(2 * np.pi * f_f2 * t + 0.2 * np.sin(2 * np.pi * 0.18 * t)) * 0.045
    ) * master_bed_env
    drone_r = (
        np.sin(2 * np.pi * f_d1 * t + 0.04) * 0.20
        + np.sin(2 * np.pi * (f_a1 * 1.001) * t) * 0.10 * (1.0 - 0.35 * lfo)
        + np.sin(2 * np.pi * f_e2 * t + 0.2 * np.sin(2 * np.pi * 0.16 * t)) * 0.045
    ) * master_bed_env
    mix_l += drone_l
    mix_r += drone_r

    # 2. Shot boundary cinematic impacts (aligned precisely to manifest.json)
    for idx, shot in enumerate(MANIFEST["shots"]):
        t_cut = (shot["start_frame"] - 1) / fps
        if idx == 0:
            add_impact(mix_l, mix_r, 0.05, gain=0.28, pitch_hi=120.0, pitch_lo=36.0, dur=2.2)
        elif idx == 3:
            add_impact(mix_l, mix_r, t_cut, gain=0.40, pitch_hi=180.0, pitch_lo=32.0, dur=2.0)
        else:
            add_impact(mix_l, mix_r, t_cut, gain=0.28, pitch_hi=135.0, pitch_lo=34.0, dur=1.4)

    # 3. Shot 01 (0-8s): Genesis orbital chimes
    for i, m in enumerate((62, 69, 74, 76, 69, 81)):
        add_bell(mix_l, mix_r, 0.8 + i * 1.05, m, dur=2.8, pan=-0.55 + (i % 3) * 0.55, gain=0.075)

    # 4. Shot 02 (8-17s): 1M context lattice pulse + rising shimmer
    for i in range(28):
        ts = 8.15 + i * 0.30
        if ts >= 16.8:
            break
        midi = 50 + (i % 5) * 3 + (12 if i % 4 == 0 else 0)
        add_bell(mix_l, mix_r, ts, midi, dur=0.85, pan=math.sin(i * 0.9) * 0.72, gain=0.055)
    # Riser sweep into Shot 03
    rn = int(3.0 * SR)
    rt = np.arange(rn, dtype=np.float32) / SR
    noise = rng.normal(0, 1, rn).astype(np.float32)
    riser_tone = np.sin(2 * np.pi * np.cumsum(160.0 + 980.0 * (rt / 3.0) ** 2.2) / SR)
    riser = (riser_tone * 0.35 + noise * 0.14) * ((rt / 3.0) ** 2.1) * np.exp(-(3.0 - rt) * 0.12)
    add_stereo(mix_l, mix_r, 14.0, riser, pan=0.0, gain=0.14)

    # 5. Shot 03 (17-26s): Escalating harmonic arpeggio (LOW -> EXTRA HIGH)
    step = 0.42
    t_cur = 17.2
    idx = 0
    scale = (50, 57, 62, 66, 69, 74, 78, 81)
    while t_cur < 25.8:
        prog = (t_cur - 17.0) / 9.0
        add_bell(mix_l, mix_r, t_cur, scale[idx % len(scale)], dur=1.2, pan=math.cos(idx * 1.1) * 0.65, gain=0.045 + 0.055 * prog)
        t_cur += max(0.11, step * (1.0 - 0.68 * prog))
        idx += 1

    # 6. Shot 04 (26-36s): Filtered rain bed + /swarm Doppler thruster pass-bys
    rain_n = int(10.6 * SR)
    rain_raw = rng.normal(0, 1, rain_n).astype(np.float32)
    # Simple moving-average smoothing for soft rain hiss
    kernel = np.ones(7, dtype=np.float32) / 7.0
    rain_l = np.convolve(rain_raw, kernel, mode="same")
    rain_r = np.convolve(rng.normal(0, 1, rain_n).astype(np.float32), kernel, mode="same")
    r_env = smooth_env(rain_n, 0.9, 1.4) * 0.055
    i0 = int(25.8 * SR)
    mix_l[i0 : i0 + rain_n] += rain_l * r_env
    mix_r[i0 : i0 + rain_n] += rain_r * r_env

    for p_idx, tp in enumerate((27.0, 29.1, 31.3, 33.4)):
        dn = int(1.9 * SR)
        dt = np.arange(dn, dtype=np.float32) / SR
        env_d = np.exp(-((dt - 0.95) ** 2) / 0.14)
        freq = 280.0 - 155.0 * (dt / 1.9)
        doppler = np.sin(2 * np.pi * np.cumsum(freq) / SR) * env_d
        pan_pos = -0.75 if p_idx % 2 == 0 else 0.75
        add_stereo(mix_l, mix_r, tp, doppler, pan=pan_pos, gain=0.14)

    # 7. Shot 05 (36-46s): Silicon forge precision metallic ticks
    for i in range(36):
        ts = 36.25 + i * 0.26
        if ts >= 45.7:
            break
        n_tick = int(0.06 * SR)
        tt = np.arange(n_tick, dtype=np.float32) / SR
        tick = np.sin(2 * np.pi * (1850 + (i % 4) * 260) * tt) * np.exp(-tt * 75.0)
        add_stereo(mix_l, mix_r, ts, tick, pan=math.sin(i * 1.3) * 0.5, gain=0.055)
        if i % 4 == 0:
            add_bell(mix_l, mix_r, ts, 50 + (i % 8), dur=1.6, pan=0.0, gain=0.05)

    # 8. Shot 06 & 07 (46-60s): Warm resolving Dmaj9 chord swell + final crystalline chime
    swell_n = int(13.8 * SR)
    st = np.arange(swell_n, dtype=np.float32) / SR
    s_env = smooth_env(swell_n, 2.2, 4.2)
    chord_l = np.zeros(swell_n, dtype=np.float32)
    chord_r = np.zeros(swell_n, dtype=np.float32)
    for m, pan in ((50, -0.3), (57, 0.2), (62, -0.4), (66, 0.45), (69, -0.15), (76, 0.3)):
        f = note_hz(m)
        w = np.sin(2 * np.pi * f * st) * 0.045 + np.sin(2 * np.pi * (f * 1.0025) * st) * 0.03
        gl = math.cos((pan + 1.0) * math.pi * 0.25)
        gr = math.sin((pan + 1.0) * math.pi * 0.25)
        chord_l += w * gl * s_env
        chord_r += w * gr * s_env
    i_sw = int(46.1 * SR)
    mix_l[i_sw : i_sw + swell_n] += chord_l
    mix_r[i_sw : i_sw + swell_n] += chord_r

    add_bell(mix_l, mix_r, 54.4, 74, dur=5.2, pan=-0.18, gain=0.11)
    add_bell(mix_l, mix_r, 54.55, 81, dur=5.0, pan=0.22, gain=0.09)
    add_bell(mix_l, mix_r, 54.8, 86, dur=4.8, pan=0.0, gain=0.06)

    # 9. Master soft limiter + -1 dBFS peak normalization
    stereo = np.stack([mix_l, mix_r], axis=1)
    stereo = np.tanh(stereo * 1.15)
    peak = float(np.max(np.abs(stereo))) or 1.0
    target_peak = 10.0 ** (-1.0 / 20.0)
    stereo = stereo * (target_peak / peak)

    pcm16 = np.clip(stereo * 32767.0, -32768, 32767).astype("<i2")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())
    print(f"[AUDIO] wrote {output_path} ({dur_s:.1f}s, {SR}Hz stereo, peak={target_peak:.3f})")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    args = p.parse_args()
    build_score(Path(args.output))


if __name__ == "__main__":
    main()
