"""Procedural Blender Cycles 3D film builder for GEMINI HELIUM (7 hero shots).

Usage inside Blender:
  blender --background --python scenes/build_film.py -- --mode qa --output /path/to/out
  blender --background --python scenes/build_film.py -- --mode final --shot 01 --output /path/to/out
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Reusable sculptural meshes
# ---------------------------------------------------------------------------

def create_gemini_star_prism(name: str, radius: float = 1.6, depth: float = 0.42, mat=None) -> bpy.types.Object:
    """Create a beveled 4-point hyperbolic concave star prism (Gemini Helium emblem)."""
    bm = bmesh.new()
    segs = 96
    ring_verts_front = []
    ring_verts_back = []
    for i in range(segs):
        a = (i / segs) * math.tau
        # Concave 4-point astroid-blended star profile
        c = abs(math.cos(a))
        s = abs(math.sin(a))
        r = radius * (0.28 + 0.72 * ((max(c, s) ** 5.2)))
        x = r * math.cos(a)
        y = r * math.sin(a)
        ring_verts_front.append(bm.verts.new((x, y, depth * 0.5)))
        ring_verts_back.append(bm.verts.new((x, y, -depth * 0.5)))

    c_front = bm.verts.new((0.0, 0.0, depth * 0.85))
    c_back = bm.verts.new((0.0, 0.0, -depth * 0.85))

    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((ring_verts_front[i], ring_verts_front[ni], c_front))
        bm.faces.new((ring_verts_back[ni], ring_verts_back[i], c_back))
        bm.faces.new((ring_verts_front[i], ring_verts_back[i], ring_verts_back[ni], ring_verts_front[ni]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    common.smooth_shade(obj)
    if mat:
        obj.data.materials.append(mat)
    return obj


def create_gimbal_ring(
    name: str,
    major_radius: float,
    minor_radius: float,
    segments: int = 96,
    mat=None,
    notch_count: int = 0,
    notch_mat=None,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_radius,
        minor_radius=minor_radius,
        major_segments=segments,
        minor_segments=28,
        location=(0, 0, 0),
    )
    ring = bpy.context.active_object
    ring.name = name
    common.smooth_shade(ring)
    if mat:
        ring.data.materials.append(mat)

    if notch_count > 0:
        for i in range(notch_count):
            a = (i / notch_count) * math.tau
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=(math.cos(a) * major_radius, math.sin(a) * major_radius, 0.0),
            )
            lug = bpy.context.active_object
            lug.name = f"{name}_Lug_{i}"
            lug.scale = (minor_radius * 2.4, minor_radius * 0.9, minor_radius * 2.6)
            lug.rotation_euler = (0, 0, a)
            common.add_bevel(lug, width=minor_radius * 0.16, segments=2)
            common.smooth_shade(lug)
            if notch_mat:
                lug.data.materials.append(notch_mat)
            lug.parent = ring
    return ring


def create_dark_floor(name: str = "ObsidianFloor", size: float = 120.0, z: float = -2.6, mat=None):
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, z))
    fl = bpy.context.active_object
    fl.name = name
    if mat:
        fl.data.materials.append(mat)
    return fl


def create_instanced_drone(base_name: str, mat_body, mat_glass, mat_glow, mat_amber) -> bpy.types.Object:
    """Multi-part autonomous carbon/glass micro-drone for the /swarm rain shot."""
    root = bpy.data.objects.new(base_name, None)
    bpy.context.collection.objects.link(root)

    # Sculpted fusiform body
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.45, location=(0, 0, 0))
    body = bpy.context.active_object
    body.name = f"{base_name}_Body"
    body.scale = (0.72, 1.9, 0.36)
    common.smooth_shade(body)
    body.data.materials.append(mat_body)
    body.parent = root

    # Dorsal glass canopy
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.30, location=(0, 0.12, 0.11))
    canopy = bpy.context.active_object
    canopy.name = f"{base_name}_Canopy"
    canopy.scale = (0.72, 1.55, 0.42)
    common.smooth_shade(canopy)
    canopy.data.materials.append(mat_glass)
    canopy.parent = root

    # Swept forward wings + amber thruster pods
    for side in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(side * 0.56, -0.10, -0.02))
        wing = bpy.context.active_object
        wing.name = f"{base_name}_Wing_{'L' if side < 0 else 'R'}"
        wing.scale = (0.68, 0.34, 0.045)
        wing.rotation_euler = (0.0, side * 0.14, side * -0.26)
        common.add_bevel(wing, width=0.012, segments=2)
        common.smooth_shade(wing)
        wing.data.materials.append(mat_body)
        wing.parent = root

        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.095, depth=0.38, location=(side * 0.48, -0.58, -0.02))
        pod = bpy.context.active_object
        pod.name = f"{base_name}_Pod_{'L' if side < 0 else 'R'}"
        pod.rotation_euler = (math.pi * 0.5, 0, 0)
        common.smooth_shade(pod)
        pod.data.materials.append(mat_body)
        pod.parent = root

        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.072, depth=0.05, location=(side * 0.48, -0.78, -0.02))
        thr = bpy.context.active_object
        thr.name = f"{base_name}_Thruster_{'L' if side < 0 else 'R'}"
        thr.rotation_euler = (math.pi * 0.5, 0, 0)
        thr.data.materials.append(mat_amber)
        thr.parent = root

    # Forward cyan sensor eye
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.075, location=(0, 0.80, 0.0))
    eye = bpy.context.active_object
    eye.name = f"{base_name}_Eye"
    eye.scale = (1.6, 0.55, 0.55)
    common.smooth_shade(eye)
    eye.data.materials.append(mat_glow)
    eye.parent = root

    # Forward volumetric spot beam
    ldata = bpy.data.lights.new(f"{base_name}_Spot", type="SPOT")
    ldata.energy = 280.0
    ldata.color = (0.45, 0.85, 1.0)
    ldata.spot_size = math.radians(32.0)
    ldata.spot_blend = 0.45
    ldata.shadow_soft_size = 0.08
    spot = bpy.data.objects.new(f"{base_name}_Spot", ldata)
    bpy.context.collection.objects.link(spot)
    spot.location = (0, 0.86, -0.01)
    spot.rotation_euler = (math.pi * 0.5 - 0.08, 0, 0)
    spot.parent = root
    return root


# ---------------------------------------------------------------------------
# Shot Builders (01 .. 07)
# ---------------------------------------------------------------------------

def build_shot_01(scene, shot):
    """01 · Genesis Orbital: Machined titanium Helium-2 gimbal + twin electrons + refractive shell."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    common.setup_world(scene, bg_color=(0.003, 0.006, 0.014), strength=0.4, volume_density=0.014)

    mat_ti = common.make_pbr_material("Titanium", (0.26, 0.29, 0.36), metallic=0.94, roughness=0.22, noise_scale=28.0, bump_strength=0.04, roughness_var=0.07)
    mat_dark_ti = common.make_pbr_material("Anodized", (0.06, 0.075, 0.11), metallic=0.88, roughness=0.30, noise_scale=40.0, bump_strength=0.03)
    mat_glass = common.make_pbr_material("ContainmentGlass", (0.85, 0.94, 1.0), metallic=0.0, roughness=0.04, transmission=0.96, ior=1.52)
    mat_core = common.make_pbr_material("HeliumCore", (0.18, 0.72, 1.0), emission_color=(0.18, 0.78, 1.0), emission_strength=26.0, roughness=0.1)
    mat_iris = common.make_pbr_material("IrisGlow", (0.48, 0.38, 1.0), emission_color=(0.48, 0.38, 1.0), emission_strength=16.0)
    mat_electron = common.make_pbr_material("Electron", (0.92, 0.97, 1.0), emission_color=(0.35, 0.88, 1.0), emission_strength=48.0)
    mat_floor = common.make_pbr_material("ObsidianFloor", (0.012, 0.016, 0.025), metallic=0.12, roughness=0.12, coat_weight=0.75, coat_roughness=0.05, noise_scale=12.0, bump_strength=0.02, roughness_var=0.05)

    create_dark_floor(z=-3.1, mat=mat_floor)

    # Outer & inner gimbals
    g_outer = create_gimbal_ring("GimbalOuter", 2.35, 0.095, mat=mat_ti, notch_count=16, notch_mat=mat_dark_ti)
    g_mid = create_gimbal_ring("GimbalMid", 1.82, 0.07, mat=mat_dark_ti, notch_count=12, notch_mat=mat_ti)
    g_inner = create_gimbal_ring("GimbalInner", 1.28, 0.042, mat=mat_iris)

    # Thin luminous orbital tracks for twin Helium electrons
    e_orb_a = create_gimbal_ring("ElectronTrackA", 2.85, 0.010, mat=mat_core)
    e_orb_b = create_gimbal_ring("ElectronTrackB", 2.85, 0.010, mat=mat_iris)
    for orb, ea_name, col_mat in ((e_orb_a, "ElectronA", mat_electron), (e_orb_b, "ElectronB", mat_electron)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.095, location=(2.85, 0, 0))
        el = bpy.context.active_object
        el.name = ea_name
        common.smooth_shade(el)
        el.data.materials.append(col_mat)
        el.parent = orb

    # Refractive glass shell + central twin-nucleon plasma core
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.78, location=(0, 0, 0))
    shell = bpy.context.active_object
    shell.name = "GlassShell"
    common.smooth_shade(shell)
    shell.data.materials.append(mat_glass)

    core_root = bpy.data.objects.new("CoreRoot", None)
    bpy.context.collection.objects.link(core_root)
    for i, off in enumerate((Vector((-0.18, 0.06, 0.0)), Vector((0.18, -0.06, 0.04)), Vector((0.0, 0.14, -0.14)), Vector((0.0, -0.14, 0.12)))):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, radius=0.22, location=off)
        n = bpy.context.active_object
        n.name = f"Nucleon_{i}"
        common.smooth_shade(n)
        n.data.materials.append(mat_core if i % 2 == 0 else mat_iris)
        n.parent = core_root

    # Lighting: chiaroscuro rim + cool key + subtle warm bounce
    common.add_area_light("Key", (5.8, -5.2, 4.5), (0, 0, 0), 420.0, (0.72, 0.88, 1.0), size=3.2, size_y=1.6)
    common.add_area_light("RimLeft", (-6.0, 4.2, 2.8), (0, 0, 0), 540.0, (0.20, 0.72, 1.0), size=4.0, size_y=0.9)
    common.add_area_light("RimRight", (4.5, 5.5, -0.5), (0, 0, 0), 320.0, (0.58, 0.40, 1.0), size=3.5, size_y=0.9)
    common.add_area_light("CoreBounce", (0, -1.8, -2.5), (0, 0, 0), 110.0, (1.0, 0.74, 0.45), size=2.4, size_y=2.4)

    cam, _ = common.make_camera("Cam01", (0.2, -9.8, 1.2), (0, 0, 0), lens_mm=shot["lens_mm"], fstop=shot["fstop"])

    # Animation
    for obj, r0, r1 in (
        (g_outer, (0.35, 0.1, 0.0), (0.85, 0.4, 2.2)),
        (g_mid, (0.9, -0.4, 0.2), (-0.4, 1.8, -1.6)),
        (g_inner, (-0.5, 0.6, 0.0), (2.4, -1.4, 1.8)),
        (e_orb_a, (1.08, 0.18, 0.0), (1.08, 0.18, 7.6)),
        (e_orb_b, (-0.92, 0.45, 1.2), (-0.92, 0.45, -6.8)),
        (core_root, (0, 0, 0), (1.6, 2.4, 3.2)),
    ):
        common.key_linear_or_bezier(obj, "rotation_euler", f0, r0, "LINEAR")
        common.key_linear_or_bezier(obj, "rotation_euler", f1, r1, "LINEAR")

    common.key_linear_or_bezier(cam, "location", f0, (0.9, -10.5, 1.65), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (-0.35, -5.8, 0.55), "BEZIER")


def build_shot_02(scene, shot):
    """02 · 1M Context Lattice: Converging crystalline slab tunnel & fiber data pulses."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    rng = random.Random(2026)
    common.setup_world(scene, bg_color=(0.002, 0.005, 0.015), strength=0.35, volume_density=0.018, volume_anisotropy=0.72)

    mat_slab = common.make_pbr_material("GlassSlab", (0.14, 0.24, 0.42), metallic=0.15, roughness=0.18, transmission=0.68, ior=1.48)
    mat_frame = common.make_pbr_material("FrameAlloy", (0.14, 0.17, 0.23), metallic=0.92, roughness=0.25)
    mat_cyan = common.make_pbr_material("DataCyan", (0.15, 0.85, 1.0), emission_color=(0.15, 0.88, 1.0), emission_strength=22.0)
    mat_gold = common.make_pbr_material("DataGold", (1.0, 0.72, 0.22), emission_color=(1.0, 0.72, 0.22), emission_strength=26.0)
    mat_iris = common.make_pbr_material("DataIris", (0.50, 0.36, 1.0), emission_color=(0.50, 0.36, 1.0), emission_strength=18.0)

    # Shared base slab mesh for GPU-friendly instancing
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.04, segments=2, affect="EDGES")
    slab_mesh = bpy.data.meshes.new("TokenSlabMesh")
    bm.to_mesh(slab_mesh)
    bm.free()
    slab_mesh.materials.append(mat_slab)

    # Radial lattice tunnel spanning Z = 0 .. 110 m
    tunnel_len = 110.0
    for z_idx in range(28):
        z = z_idx * 4.0
        for ring_i in range(14):
            a = (ring_i / 14) * math.tau + z_idx * 0.08
            rad = 4.6 + rng.uniform(-0.35, 1.8)
            obj = bpy.data.objects.new(f"Slab_{z_idx}_{ring_i}", slab_mesh)
            bpy.context.collection.objects.link(obj)
            obj.location = (math.cos(a) * rad, math.sin(a) * rad, z)
            obj.rotation_euler = (0.0, 0.0, a + math.pi * 0.5)
            obj.scale = (rng.uniform(0.65, 1.5), rng.uniform(0.08, 0.22), rng.uniform(1.6, 3.2))

    # Longitudinal fiber-optic conduits + racing data packets
    packet_mesh = bpy.data.meshes.new("PacketMesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(packet_mesh)
    bm.free()
    packet_mesh.materials.append(mat_gold)

    for i in range(20):
        a = (i / 20) * math.tau
        rad = 3.85 if i % 2 == 0 else 5.4
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.025, depth=tunnel_len, location=(math.cos(a) * rad, math.sin(a) * rad, tunnel_len * 0.5))
        rail = bpy.context.active_object
        rail.name = f"Conduit_{i}"
        rail.data.materials.append(mat_cyan if i % 3 else mat_iris if i % 2 else mat_frame)

        pkt = bpy.data.objects.new(f"Packet_{i}", packet_mesh)
        bpy.context.collection.objects.link(pkt)
        pkt.scale = (0.09, 0.09, rng.uniform(2.2, 5.0))
        z_start = rng.uniform(2.0, 35.0)
        z_end = z_start + rng.uniform(55.0, 82.0)
        common.key_linear_or_bezier(pkt, "location", f0, (math.cos(a) * rad, math.sin(a) * rad, z_start), "LINEAR")
        common.key_linear_or_bezier(pkt, "location", f1, (math.cos(a) * rad, math.sin(a) * rad, z_end), "LINEAR")

    # Vanishing horizon light core
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, radius=2.6, location=(0, 0, tunnel_len + 8.0))
    beacon = bpy.context.active_object
    beacon.name = "HorizonBeacon"
    beacon.data.materials.append(mat_cyan)

    common.add_area_light("BackFlare", (0, 0, tunnel_len + 2.0), (0, 0, 0), 28000.0, (0.35, 0.80, 1.0), size=9.0, size_y=9.0)
    common.add_area_light("SideWarm", (5.5, 2.0, 38.0), (0, 0, 50.0), 1600.0, (1.0, 0.70, 0.30), size=6.0, size_y=2.0)

    cam, tgt = common.make_camera("Cam02", (0.0, -0.4, -2.0), (0.0, 0.0, 18.0), lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    common.key_linear_or_bezier(cam, "location", f0, (0.0, -0.3, -1.0), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (0.35, 0.25, 62.0), "BEZIER")
    common.key_linear_or_bezier(tgt, "location", f0, (0.0, 0.0, 22.0), "BEZIER")
    common.key_linear_or_bezier(tgt, "location", f1, (0.0, 0.0, 108.0), "BEZIER")
    common.key_linear_or_bezier(cam, "rotation_euler", f0, (0, 0, 0), "LINEAR")


def build_shot_03(scene, shot):
    """03 · Thinking Resonance: Dichroic chronometer prism escalating LOW -> EXTRA HIGH."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    common.setup_world(scene, bg_color=(0.004, 0.006, 0.013), strength=0.35, volume_density=0.012)

    mat_obsidian = common.make_pbr_material("ObsidianStage", (0.014, 0.018, 0.028), metallic=0.18, roughness=0.09, coat_weight=0.9, coat_roughness=0.04, noise_scale=16.0, bump_strength=0.025, roughness_var=0.04)
    mat_brushed = common.make_pbr_material("BrushedAlu", (0.62, 0.66, 0.74), metallic=0.96, roughness=0.22, noise_scale=60.0, bump_strength=0.03)
    mat_dichroic = common.make_pbr_material("DichroicGlass", (0.48, 0.80, 1.0), metallic=0.05, roughness=0.03, transmission=0.98, ior=1.66, coat_weight=1.0, coat_roughness=0.02)
    mat_cyan = common.make_pbr_material("RingCyan", (0.14, 0.84, 1.0), emission_color=(0.14, 0.84, 1.0), emission_strength=18.0)
    mat_gold = common.make_pbr_material("RingGold", (1.0, 0.72, 0.25), emission_color=(1.0, 0.72, 0.25), emission_strength=22.0)

    create_dark_floor(z=-2.25, mat=mat_obsidian)

    # Stepped precision pedestal
    for idx, (r, h, z) in enumerate(((2.9, 0.16, -2.17), (2.3, 0.18, -2.0), (1.7, 0.12, -1.85))):
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r, depth=h, location=(0, 0, z))
        p = bpy.context.active_object
        p.name = f"Pedestal_{idx}"
        common.add_bevel(p, width=0.025, segments=3)
        common.smooth_shade(p)
        p.data.materials.append(mat_brushed if idx == 1 else mat_obsidian)

    # Central faceted prism (octahedron stretched)
    bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=1.05, radius2=0.0, depth=1.55, location=(0, 0, 0.77))
    top_p = bpy.context.active_object
    top_p.name = "PrismTop"
    common.add_bevel(top_p, width=0.03, segments=2)
    top_p.data.materials.append(mat_dichroic)

    bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=1.05, radius2=0.0, depth=1.55, location=(0, 0, -0.77))
    bot_p = bpy.context.active_object
    bot_p.name = "PrismBot"
    bot_p.rotation_euler = (math.pi, 0, 0)
    common.add_bevel(bot_p, width=0.03, segments=2)
    bot_p.data.materials.append(mat_dichroic)

    prism_root = bpy.data.objects.new("PrismRoot", None)
    bpy.context.collection.objects.link(prism_root)
    top_p.parent = prism_root
    bot_p.parent = prism_root
    prism_root.location = (0, 0, 0.15)

    # 4 tiered resonance rings scaling up across LOW -> MEDIUM -> HIGH -> EXTRA HIGH
    rings = []
    for i, (rad, mat) in enumerate(((1.65, mat_cyan), (2.25, mat_brushed), (2.90, mat_gold), (3.55, mat_cyan))):
        r = create_gimbal_ring(f"ThinkingRing_{i}", rad, 0.038 - i * 0.005, mat=mat, notch_count=8 + i * 4, notch_mat=mat_brushed)
        r.location = (0, 0, 0.15)
        rings.append(r)

        # Sequential reveal timing across shot
        t_in = f0 + int((f1 - f0) * (i * 0.22))
        common.key_linear_or_bezier(r, "scale", f0, (0.01, 0.01, 0.01) if i > 0 else (1, 1, 1), "BEZIER")
        common.key_linear_or_bezier(r, "scale", t_in, (0.01, 0.01, 0.01) if i > 0 else (1, 1, 1), "BEZIER")
        common.key_linear_or_bezier(r, "scale", min(f1, t_in + 28), (1.0, 1.0, 1.0), "BEZIER")

        common.key_linear_or_bezier(r, "rotation_euler", f0, (0.25 * (i + 1), 0.15 * i, 0.0), "LINEAR")
        common.key_linear_or_bezier(r, "rotation_euler", f1, (0.25 * (i + 1) + 2.2 * (1 if i % 2 == 0 else -1), 2.8, 3.6), "LINEAR")

    common.key_linear_or_bezier(prism_root, "rotation_euler", f0, (0, 0, 0), "LINEAR")
    common.key_linear_or_bezier(prism_root, "rotation_euler", f1, (0, 0, 4.4), "LINEAR")

    # Starburst core point light ramping intensity for EXTRA HIGH
    ldata = bpy.data.lights.new("CoreBurst", type="POINT")
    ldata.color = (0.55, 0.88, 1.0)
    ldata.shadow_soft_size = 0.22
    burst = bpy.data.objects.new("CoreBurst", ldata)
    bpy.context.collection.objects.link(burst)
    burst.location = (0, 0, 0.15)
    ldata.energy = 120.0
    ldata.keyframe_insert(data_path="energy", frame=f0)
    ldata.energy = 2400.0
    ldata.keyframe_insert(data_path="energy", frame=f1 - 24)

    common.add_area_light("SweepKey", (5.5, -4.5, 4.2), (0, 0, 0.15), 480.0, (0.78, 0.90, 1.0), size=3.5, size_y=1.2)
    common.add_area_light("WarmRim", (-5.5, 3.8, 2.2), (0, 0, 0.15), 520.0, (1.0, 0.72, 0.34), size=4.2, size_y=0.9)

    cam, _ = common.make_camera("Cam03", (1.8, -8.8, 2.1), (0, 0, 0.15), lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    common.key_linear_or_bezier(cam, "location", f0, (2.2, -9.2, 2.3), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (-1.9, -7.2, 1.4), "BEZIER")


def build_shot_04(scene, shot):
    """04 · Parallel /swarm in Rain: 8 sleek autonomous micro-drones skimming wet mirror plane."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    rng = random.Random(404)
    common.setup_world(scene, bg_color=(0.006, 0.012, 0.024), strength=0.55, volume_density=0.020, volume_anisotropy=0.76)

    # Wet rippled mirror asphalt
    mat_wet = common.make_pbr_material("WetMirror", (0.012, 0.016, 0.022), metallic=0.25, roughness=0.06, coat_weight=1.0, coat_roughness=0.02, noise_scale=7.5, bump_strength=0.09, roughness_var=0.06)
    mat_body = common.make_pbr_material("CarbonBody", (0.045, 0.052, 0.068), metallic=0.78, roughness=0.24, coat_weight=0.85, coat_roughness=0.06, noise_scale=65.0, bump_strength=0.03)
    mat_glass = common.make_pbr_material("DroneGlass", (0.10, 0.22, 0.36), metallic=0.1, roughness=0.04, transmission=0.65, ior=1.5)
    mat_cyan = common.make_pbr_material("DroneCyan", (0.20, 0.88, 1.0), emission_color=(0.20, 0.88, 1.0), emission_strength=32.0)
    mat_amber = common.make_pbr_material("DroneAmber", (1.0, 0.56, 0.14), emission_color=(1.0, 0.56, 0.14), emission_strength=42.0)
    mat_rain = common.make_pbr_material("RainStreak", (0.72, 0.86, 1.0), metallic=0.0, roughness=0.05, transmission=0.92, emission_color=(0.45, 0.72, 1.0), emission_strength=1.4)

    create_dark_floor("WetGround", size=220.0, z=0.0, mat=mat_wet)

    # Distant architectural skyline pylons for parallax reflection
    for i in range(18):
        side = -1 if i % 2 == 0 else 1
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(side * rng.uniform(11.0, 26.0), rng.uniform(-10.0, 95.0), rng.uniform(3.5, 16.0)))
        py = bpy.context.active_object
        py.name = f"Pylon_{i}"
        py.scale = (rng.uniform(1.8, 4.2), rng.uniform(2.0, 5.5), rng.uniform(8.0, 32.0))
        common.add_bevel(py, width=0.08, segments=2)
        py.data.materials.append(mat_body)

    # 8 drones flying in V-chevron swarm formation
    formations = [
        (0.0, 0.0, 2.0),
        (-2.4, -2.1, 1.6), (2.4, -2.1, 1.6),
        (-4.8, -4.3, 2.2), (4.8, -4.3, 2.2),
        (-1.4, -4.9, 1.15), (1.4, -4.9, 1.15),
        (0.0, -7.2, 2.65),
    ]
    for idx, (ox, oy, oz) in enumerate(formations):
        d = create_instanced_drone(f"Drone_{idx}", mat_body, mat_glass, mat_cyan, mat_amber)
        y0 = oy - 6.0
        y1 = oy + 46.0
        x_sway = rng.uniform(-0.7, 0.7)
        common.key_linear_or_bezier(d, "location", f0, (ox, y0, oz), "BEZIER")
        common.key_linear_or_bezier(d, "location", (f0 + f1) // 2, (ox + x_sway, (y0 + y1) * 0.5, oz + 0.35), "BEZIER")
        common.key_linear_or_bezier(d, "location", f1, (ox * 1.18, y1, oz + 0.15), "BEZIER")
        common.key_linear_or_bezier(d, "rotation_euler", f0, (0.04, -x_sway * 0.12, 0.0), "BEZIER")
        common.key_linear_or_bezier(d, "rotation_euler", f1, (0.02, x_sway * 0.10, 0.0), "BEZIER")

    # Shared slender rain streak mesh (motion-stretched streaks)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    rain_mesh = bpy.data.meshes.new("RainStreakMesh")
    bm.to_mesh(rain_mesh)
    bm.free()
    rain_mesh.materials.append(mat_rain)
    for i in range(220):
        rx = rng.uniform(-11.0, 11.0)
        ry = rng.uniform(-4.0, 52.0)
        rz = rng.uniform(0.6, 12.5)
        r_obj = bpy.data.objects.new(f"Rain_{i}", rain_mesh)
        bpy.context.collection.objects.link(r_obj)
        r_obj.scale = (0.008, 0.008, rng.uniform(0.45, 1.1))
        r_obj.rotation_euler = (0.14, 0.06, 0.0)
        common.key_linear_or_bezier(r_obj, "location", f0, (rx, ry, rz + 8.0), "LINEAR")
        common.key_linear_or_bezier(r_obj, "location", f1, (rx - 0.8, ry - 2.0, rz - 10.0), "LINEAR")

    common.add_area_light("SkyStrip", (0, 22, 18), (0, 22, 0), 3600.0, (0.42, 0.68, 1.0), size=28.0, size_y=8.0)
    common.add_area_light("WarmHorizon", (0, 62, 4.5), (0, 0, 1.0), 6500.0, (1.0, 0.62, 0.25), size=22.0, size_y=3.0)

    cam, tgt = common.make_camera("Cam04", (-5.6, -11.5, 1.35), (0, 2.0, 1.6), lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    common.key_linear_or_bezier(cam, "location", f0, (-5.8, -11.0, 1.3), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (4.2, 34.0, 2.1), "BEZIER")
    common.key_linear_or_bezier(tgt, "location", f0, (0.0, -2.0, 1.7), "BEZIER")
    common.key_linear_or_bezier(tgt, "location", f1, (0.0, 44.0, 1.9), "BEZIER")


def build_shot_05(scene, shot):
    """05 · Code-to-Silicon Forge: Macro optical wafer & rising gold/copper RISC micro-blocks."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    rng = random.Random(505)
    common.setup_world(scene, bg_color=(0.005, 0.008, 0.015), strength=0.45, volume_density=0.006)

    mat_si = common.make_pbr_material("SiliconWafer", (0.06, 0.09, 0.14), metallic=0.88, roughness=0.14, coat_weight=0.9, coat_roughness=0.03)
    mat_gold = common.make_pbr_material("GoldTrace", (0.96, 0.74, 0.28), metallic=1.0, roughness=0.18, noise_scale=50.0, bump_strength=0.025)
    mat_copper = common.make_pbr_material("CopperVia", (0.85, 0.45, 0.24), metallic=1.0, roughness=0.22)
    mat_cyan = common.make_pbr_material("LogicPulse", (0.14, 0.85, 1.0), emission_color=(0.14, 0.85, 1.0), emission_strength=16.0)

    # Substrate wafer disc + die carrier
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=7.5, depth=0.22, location=(0, 0, -0.11))
    wafer = bpy.context.active_object
    wafer.name = "SiliconWafer"
    common.add_bevel(wafer, width=0.03, segments=3)
    common.smooth_shade(wafer)
    wafer.data.materials.append(mat_si)

    # Shared beveled die-block mesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.06, segments=2, affect="EDGES")
    blk_mesh_gold = bpy.data.meshes.new("DieBlockGold")
    bm.to_mesh(blk_mesh_gold)
    blk_mesh_gold.materials.append(mat_gold)
    blk_mesh_si = blk_mesh_gold.copy()
    blk_mesh_si.materials.clear()
    blk_mesh_si.materials.append(mat_si)
    blk_mesh_cu = blk_mesh_gold.copy()
    blk_mesh_cu.materials.clear()
    blk_mesh_cu.materials.append(mat_copper)
    blk_mesh_cy = blk_mesh_gold.copy()
    blk_mesh_cy.materials.clear()
    blk_mesh_cy.materials.append(mat_cyan)
    bm.free()

    grid = 12
    spacing = 0.56
    half = (grid - 1) * spacing * 0.5
    for gx in range(grid):
        for gy in range(grid):
            x = gx * spacing - half
            y = gy * spacing - half
            dist = math.hypot(x, y)
            if dist > 4.2:
                continue
            rval = rng.random()
            if rval < 0.09:
                mesh = blk_mesh_cy
                h = rng.uniform(0.18, 0.34)
            elif rval < 0.34:
                mesh = blk_mesh_gold
                h = rng.uniform(0.24, 0.85)
            elif rval < 0.58:
                mesh = blk_mesh_cu
                h = rng.uniform(0.14, 0.58)
            else:
                mesh = blk_mesh_si
                h = rng.uniform(0.22, 1.15)
            blk = bpy.data.objects.new(f"Die_{gx}_{gy}", mesh)
            bpy.context.collection.objects.link(blk)
            blk.location = (x, y, 0.0)
            t_start = f0 + int(dist * 16.0)
            t_end = min(f1 - 24, t_start + 40)
            w = rng.uniform(0.32, 0.49)
            common.key_linear_or_bezier(blk, "scale", f0, (w, w, 0.02), "BEZIER")
            common.key_linear_or_bezier(blk, "scale", t_start, (w, w, 0.02), "BEZIER")
            common.key_linear_or_bezier(blk, "scale", t_end, (w, w, h), "BEZIER")
            common.key_linear_or_bezier(blk, "location", f0, (x, y, 0.01), "BEZIER")
            common.key_linear_or_bezier(blk, "location", t_start, (x, y, 0.01), "BEZIER")
            common.key_linear_or_bezier(blk, "location", t_end, (x, y, h * 0.5), "BEZIER")

    # Cleanroom overhead softbox strips
    common.add_area_light("StripA", (-3.5, -2.5, 4.8), (0, 0, 0.2), 260.0, (0.86, 0.94, 1.0), size=6.0, size_y=0.7)
    common.add_area_light("StripB", (3.8, 2.2, 3.6), (0, 0, 0.2), 220.0, (1.0, 0.80, 0.46), size=5.5, size_y=0.65)
    common.add_area_light("RimLow", (-4.2, 3.5, 1.2), (0, 0, 0.3), 180.0, (0.20, 0.78, 1.0), size=4.0, size_y=0.5)

    cam, _ = common.make_camera("Cam05", (5.8, -5.8, 3.8), (0, 0, 0.35), lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    common.key_linear_or_bezier(cam, "location", f0, (6.2, -5.2, 4.1), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (2.2, -6.5, 2.3), "BEZIER")


def build_shot_06(scene, shot):
    """06 · Prism Convergence: Twin orbitals collapse into glowing refractive Gemini 4-point star."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    common.setup_world(scene, bg_color=(0.003, 0.006, 0.014), strength=0.4, volume_density=0.010)

    mat_obsidian = common.make_pbr_material("ObsidianHero", (0.012, 0.016, 0.025), metallic=0.14, roughness=0.08, coat_weight=1.0, coat_roughness=0.03)
    mat_star = common.make_pbr_material("GeminiStarPrism", (0.52, 0.82, 1.0), metallic=0.08, roughness=0.03, transmission=0.92, ior=1.62, emission_color=(0.24, 0.64, 1.0), emission_strength=3.2, coat_weight=1.0, coat_roughness=0.02)
    mat_ring = common.make_pbr_material("ConvergenceRing", (0.76, 0.82, 0.92), metallic=0.96, roughness=0.16)
    mat_glow = common.make_pbr_material("StarEdge", (0.30, 0.85, 1.0), emission_color=(0.30, 0.85, 1.0), emission_strength=28.0)

    create_dark_floor(z=-2.1, mat=mat_obsidian)

    star = create_gemini_star_prism("GeminiStarHero", radius=1.75, depth=0.44, mat=mat_star)
    star.location = (0, 0, 0.25)

    r_a = create_gimbal_ring("ConvergeA", 2.9, 0.022, mat=mat_ring)
    r_b = create_gimbal_ring("ConvergeB", 2.35, 0.015, mat=mat_glow)
    for r in (r_a, r_b):
        r.location = (0, 0, 0.25)

    common.key_linear_or_bezier(r_a, "scale", f0, (1.45, 1.45, 1.45), "BEZIER")
    common.key_linear_or_bezier(r_a, "scale", f1, (0.92, 0.92, 0.92), "BEZIER")
    common.key_linear_or_bezier(r_b, "scale", f0, (1.65, 1.65, 1.65), "BEZIER")
    common.key_linear_or_bezier(r_b, "scale", f1, (0.86, 0.86, 0.86), "BEZIER")

    common.key_linear_or_bezier(r_a, "rotation_euler", f0, (1.1, 0.2, 0.0), "LINEAR")
    common.key_linear_or_bezier(r_a, "rotation_euler", f1, (0.2, 1.4, 3.2), "LINEAR")
    common.key_linear_or_bezier(r_b, "rotation_euler", f0, (-0.9, 0.4, 0.4), "LINEAR")
    common.key_linear_or_bezier(r_b, "rotation_euler", f1, (0.1, -0.5, -3.5), "LINEAR")

    common.key_linear_or_bezier(star, "rotation_euler", f0, (0.15, -0.35, 0.0), "BEZIER")
    common.key_linear_or_bezier(star, "rotation_euler", f1, (0.0, 0.25, 0.0), "BEZIER")

    common.add_area_light("KeyHero", (4.5, -5.0, 3.8), (0, 0, 0.25), 520.0, (0.78, 0.90, 1.0), size=3.4, size_y=1.4)
    common.add_area_light("RimHeroL", (-5.5, 3.2, 1.8), (0, 0, 0.25), 620.0, (0.18, 0.72, 1.0), size=3.8, size_y=0.9)
    common.add_area_light("RimHeroR", (4.8, 3.8, 1.4), (0, 0, 0.25), 440.0, (0.58, 0.36, 1.0), size=3.8, size_y=0.8)

    cam, _ = common.make_camera("Cam06", (0.0, -7.2, 0.6), (0, 0, 0.25), lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    common.key_linear_or_bezier(cam, "location", f0, (0.6, -6.2, 0.8), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (0.0, -8.8, 0.45), "BEZIER")


def build_shot_07(scene, shot):
    """07 · Title Card / Outro: Pure obsidian chrome Gemini star catchlight & reflection sweep."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    common.setup_world(scene, bg_color=(0.002, 0.004, 0.010), strength=0.25, volume_density=0.004)

    mat_chrome = common.make_pbr_material("HeliumChrome", (0.82, 0.88, 0.96), metallic=1.0, roughness=0.08, coat_weight=1.0, coat_roughness=0.02)
    mat_glow = common.make_pbr_material("OutroGlow", (0.28, 0.82, 1.0), emission_color=(0.28, 0.82, 1.0), emission_strength=20.0)

    star = create_gemini_star_prism("OutroStar", radius=1.05, depth=0.28, mat=mat_chrome)
    star.location = (0, 0, 0.95)
    common.key_linear_or_bezier(star, "rotation_euler", f0, (0.0, -0.45, 0.0), "BEZIER")
    common.key_linear_or_bezier(star, "rotation_euler", f1, (0.0, 0.35, 0.0), "BEZIER")

    halo = create_gimbal_ring("OutroHalo", 1.38, 0.009, mat=mat_glow)
    halo.location = (0, 0, 0.95)
    halo.rotation_euler = (math.pi * 0.5, 0, 0)

    sweep = common.add_area_light("SweepLight", (-6.0, -3.5, 2.2), (0, 0, 0.95), 480.0, (0.65, 0.88, 1.0), size=2.4, size_y=4.0)
    common.key_linear_or_bezier(sweep, "location", f0, (-6.2, -3.5, 2.2), "BEZIER")
    common.key_linear_or_bezier(sweep, "location", f1, (6.2, -3.5, 1.8), "BEZIER")

    common.add_area_light("RimTop", (0, 3.8, 3.6), (0, 0, 0.95), 360.0, (0.50, 0.36, 1.0), size=5.0, size_y=0.6)
    common.make_camera("Cam07", (0, -7.8, 0.2), (0, 0, 0.35), lens_mm=shot["lens_mm"], fstop=shot["fstop"])


BUILDERS = {
    "01": build_shot_01,
    "02": build_shot_02,
    "03": build_shot_03,
    "04": build_shot_04,
    "05": build_shot_05,
    "06": build_shot_06,
    "07": build_shot_07,
}


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("qa", "final"), default="qa")
    p.add_argument("--shot", default="all", help="Shot id '01'..'07' or 'all'")
    p.add_argument("--output", required=True, help="Output folder for PNG frames")
    p.add_argument("--samples", type=int, default=0, help="Override sample count")
    return p.parse_args(argv)


def main():
    args = parse_args()
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    res_w, res_h = MANIFEST["resolution"][args.mode]
    samples = args.samples if args.samples > 0 else MANIFEST["samples"][args.mode]

    selected = [s for s in MANIFEST["shots"] if args.shot == "all" or s["id"] == args.shot]
    if not selected:
        raise SystemExit(f"No matching shot for --shot={args.shot}")

    summary = {"mode": args.mode, "resolution": [res_w, res_h], "samples": samples, "shots": []}

    for shot in selected:
        t0 = time.time()
        scene = common.reset_scene()
        dev = common.configure_cycles(scene, width=res_w, height=res_h, samples=samples, fps=MANIFEST["fps"], use_motion_blur=(args.mode == "final"))
        scene.frame_start = shot["start_frame"]
        scene.frame_end = shot["end_frame"]
        BUILDERS[shot["id"]](scene, shot)
        common.add_compositor_bloom(scene)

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
            for f in range(shot["start_frame"], shot["end_frame"] + 1):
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
