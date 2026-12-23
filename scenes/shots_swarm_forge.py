"""Shots 04-05 (Swarm in Rain & Code-to-Silicon Forge) for GEMINI HELIUM."""
from __future__ import annotations

import math
import random
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402


# ---------------------------------------------------------------------------
# Pure-bmesh helpers (zero bpy.ops / active_object side effects)
# ---------------------------------------------------------------------------

def _link_mesh_object(name: str, mesh: bpy.types.Mesh, parent=None, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    obj.scale = scale
    if parent is not None:
        obj.parent = parent
    return obj


def _set_flat_shaded(mesh: bpy.types.Mesh):
    if len(mesh.polygons):
        mesh.polygons.foreach_set("use_smooth", [False] * len(mesh.polygons))
    mesh.update()


def _set_smooth_shaded(mesh: bpy.types.Mesh):
    if len(mesh.polygons):
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def _loft_closed_rings(bm: bmesh.types.BMesh, rings: list[list[bmesh.types.BMVert]], cap_start: bool = True, cap_end: bool = True, mat_index: int = 0):
    """Connect matching vertex rings with outward quads and optional caps."""
    n = len(rings[0])
    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        for i in range(n):
            ni = (i + 1) % n
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat_index
    if cap_start:
        f = bm.faces.new(list(reversed(rings[0])))
        f.material_index = mat_index
    if cap_end:
        f = bm.faces.new(rings[-1])
        f.material_index = mat_index


def _add_prism_box(bm: bmesh.types.BMesh, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, chamfer: float = 0.0, mat_index: int = 0):
    """Add an axis-aligned rectangular or octagonal-chamfered prism."""
    if chamfer <= 0.0:
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        c = min(chamfer, (x1 - x0) * 0.42, (y1 - y0) * 0.42)
        pts = [
            (x0 + c, y0), (x1 - c, y0),
            (x1, y0 + c), (x1, y1 - c),
            (x1 - c, y1), (x0 + c, y1),
            (x0, y1 - c), (x0, y0 + c),
        ]
    r_bot = [bm.verts.new((px, py, z0)) for px, py in pts]
    r_top = [bm.verts.new((px, py, z1)) for px, py in pts]
    _loft_closed_rings(bm, [r_bot, r_top], cap_start=True, cap_end=True, mat_index=mat_index)


# ---------------------------------------------------------------------------
# Shot 04 materials & procedural stealth interceptor meshes
# ---------------------------------------------------------------------------

def _make_wet_mirror_material(name: str = "WetMirror") -> bpy.types.Material:
    """Dark rippled wet asphalt mirror with multi-scale rain puddle bump."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (680, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (320, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    common.set_input(bsdf, ("Base Color",), (0.008, 0.011, 0.018, 1.0))
    common.set_input(bsdf, ("Metallic",), 0.18)
    common.set_input(bsdf, ("Roughness",), 0.055)
    common.set_input(bsdf, ("IOR",), 1.52)
    common.set_input(bsdf, ("Coat Weight", "Clearcoat"), 1.0)
    common.set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.015)

    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-860, -80)

    # Macro puddle swell ripples
    n_macro = nt.nodes.new("ShaderNodeTexNoise")
    n_macro.location = (-600, 60)
    n_macro.inputs["Scale"].default_value = 2.6
    n_macro.inputs["Detail"].default_value = 4.5
    n_macro.inputs["Roughness"].default_value = 0.55
    nt.links.new(tc.outputs["Object"], n_macro.inputs["Vector"])

    # Fine rain-stippled asphalt micro-ripples
    n_micro = nt.nodes.new("ShaderNodeTexNoise")
    n_micro.location = (-600, -220)
    n_micro.inputs["Scale"].default_value = 26.0
    n_micro.inputs["Detail"].default_value = 8.0
    n_micro.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], n_micro.inputs["Vector"])

    # Blend macro (0.68) + micro (0.32) heights
    mul_micro = nt.nodes.new("ShaderNodeMath")
    mul_micro.location = (-340, -220)
    mul_micro.operation = "MULTIPLY"
    mul_micro.inputs[1].default_value = 0.32
    nt.links.new(n_micro.outputs["Fac"], mul_micro.inputs[0])

    blend = nt.nodes.new("ShaderNodeMath")
    blend.location = (-140, -140)
    blend.operation = "MULTIPLY_ADD"
    blend.inputs[1].default_value = 0.68
    nt.links.new(n_macro.outputs["Fac"], blend.inputs[0])
    nt.links.new(mul_micro.outputs["Value"], blend.inputs[2])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (80, -200)
    bump.inputs["Strength"].default_value = 0.075
    bump.inputs["Distance"].default_value = 0.025
    nt.links.new(blend.outputs["Value"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Slight roughness smear driven by macro puddles (slicker in low troughs)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (40, 40)
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.28
    mr.inputs["From Max"].default_value = 0.72
    mr.inputs["To Min"].default_value = 0.032
    mr.inputs["To Max"].default_value = 0.092
    nt.links.new(n_macro.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    return mat


def _make_rain_material(name: str = "RainStreak") -> bpy.types.Material:
    """Soft low-alpha translucent blue-white rain streak material."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (460, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (120, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    common.set_input(bsdf, ("Base Color",), (0.72, 0.86, 1.0, 1.0))
    common.set_input(bsdf, ("Roughness",), 0.04)
    common.set_input(bsdf, ("IOR",), 1.333)
    common.set_input(bsdf, ("Transmission Weight", "Transmission"), 0.55)
    common.set_input(bsdf, ("Alpha",), 0.28)
    common.set_input(bsdf, ("Emission Color", "Emission"), (0.52, 0.78, 1.0, 1.0))
    common.set_input(bsdf, ("Emission Strength",), 1.45)
    return mat


def _build_stealth_drone_meshes(mat_body, mat_visor, mat_cyan, mat_amber) -> dict[str, bpy.types.Mesh]:
    """Build shared angular faceted stealth-interceptor bmesh datablocks."""
    # --- 1. Chiseled wedge fuselage + swept delta wings (14° dihedral) + twin fins + nacelles ---
    bm = bmesh.new()

    # Cross-section stations along Y (nose at +1.18, tail at -1.04)
    # Vertex order CCW around Y axis looking from +Y -> -Y:
    # top_ridge, top_r, chine_r, bot_r, keel, bot_l, chine_l, top_l
    stations = [
        # (y, ridge_z, shoulder_x, shoulder_z, chine_x, chine_z, bot_x, bot_z, keel_z)
        (1.16, -0.012, 0.018, -0.014, 0.036, -0.022, 0.018, -0.030, -0.034),
        (0.84,  0.072, 0.140,  0.044, 0.235, -0.008, 0.155, -0.064, -0.076),
        (0.42,  0.148, 0.225,  0.098, 0.380, -0.002, 0.275, -0.092, -0.104),
        (-0.08, 0.156, 0.290,  0.108, 0.440,  0.006, 0.340, -0.096, -0.108),
        (-0.56, 0.132, 0.315,  0.092, 0.425,  0.004, 0.320, -0.088, -0.096),
        (-1.02, 0.074, 0.260,  0.056, 0.345, -0.002, 0.250, -0.068, -0.074),
    ]
    rings = []
    for y, rz, sx, sz, cx, cz, bx, bz, kz in stations:
        pts = [
            (0.0, y, rz),
            (sx, y, sz),
            (cx, y, cz),
            (bx, y, bz),
            (0.0, y, kz),
            (-bx, y, bz),
            (-cx, y, cz),
            (-sx, y, sz),
        ]
        rings.append([bm.verts.new(p) for p in pts])
    _loft_closed_rings(bm, rings, cap_start=True, cap_end=True)

    # Swept razor delta wings with 14° dihedral
    # atan2(0.256, 1.03) ≈ 13.96°
    for side in (-1.0, 1.0):
        # Root airfoil (diamond, CCW when viewed from +X)
        root_pts = [
            (side * 0.33,  0.34,  0.004),  # leading edge
            (side * 0.35, -0.08,  0.048),  # upper crest
            (side * 0.38, -0.76,  0.014),  # trailing edge
            (side * 0.35, -0.12, -0.046),  # lower crest
        ]
        # Mid wing break for crisp faceted stealth planform
        mid_pts = [
            (side * 0.86, -0.12,  0.136),
            (side * 0.88, -0.34,  0.158),
            (side * 0.90, -0.68,  0.144),
            (side * 0.88, -0.36,  0.118),
        ]
        # Razor wingtip
        tip_pts = [
            (side * 1.36, -0.56,  0.258),
            (side * 1.37, -0.68,  0.266),
            (side * 1.36, -0.84,  0.258),
            (side * 1.37, -0.69,  0.246),
        ]
        if side < 0:
            root_pts = list(reversed(root_pts))
            mid_pts = list(reversed(mid_pts))
            tip_pts = list(reversed(tip_pts))
        w_rings = [[bm.verts.new(p) for p in sec] for sec in (root_pts, mid_pts, tip_pts)]
        _loft_closed_rings(bm, w_rings, cap_start=True, cap_end=True)

        # Twin canted vertical tail fins (~27° outward cant)
        f_root = [
            (side * 0.25, -0.44, 0.082),
            (side * 0.28, -0.68, 0.086),
            (side * 0.25, -0.96, 0.068),
            (side * 0.22, -0.68, 0.082),
        ]
        f_tip = [
            (side * 0.45, -0.80, 0.440),
            (side * 0.47, -0.94, 0.442),
            (side * 0.46, -1.08, 0.432),
            (side * 0.44, -0.94, 0.440),
        ]
        if side < 0:
            f_root = list(reversed(f_root))
            f_tip = list(reversed(f_tip))
        _loft_closed_rings(bm, [[bm.verts.new(p) for p in f_root], [bm.verts.new(p) for p in f_tip]], cap_start=True, cap_end=True)

        # Sculpted hexagonal recessed thruster nacelle shroud
        n_cx = side * 0.24
        n_cz = -0.014
        outer_r = [(0.115, 0.0), (0.068, 0.074), (-0.068, 0.074), (-0.115, 0.0), (-0.068, -0.072), (0.068, -0.072)]
        inner_r = [(0.082, 0.0), (0.048, 0.050), (-0.048, 0.050), (-0.082, 0.0), (-0.048, -0.048), (0.048, -0.048)]
        r_front = [bm.verts.new((n_cx + dx, -0.48, n_cz + dz)) for dx, dz in outer_r]
        r_aft_out = [bm.verts.new((n_cx + dx * 0.92, -1.08, n_cz + dz * 0.92)) for dx, dz in outer_r]
        r_aft_in = [bm.verts.new((n_cx + dx * 0.92, -1.08, n_cz + dz * 0.92)) for dx, dz in inner_r]
        r_deep_in = [bm.verts.new((n_cx + dx * 0.72, -0.76, n_cz + dz * 0.72)) for dx, dz in inner_r]
        _loft_closed_rings(bm, [r_front, r_aft_out, r_aft_in, r_deep_in], cap_start=True, cap_end=True)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    body_mesh = bpy.data.meshes.new("StealthDroneBodyMesh")
    bm.to_mesh(body_mesh)
    bm.free()
    _set_flat_shaded(body_mesh)
    body_mesh.materials.append(mat_body)

    # --- 2. Dark recessed cockpit visor seam ---
    bm = bmesh.new()
    v_stations = [
        (0.82, 0.076, 0.040, 0.068),
        (0.62, 0.128, 0.128, 0.100),
        (0.32, 0.164, 0.168, 0.126),
        (0.06, 0.158, 0.130, 0.130),
    ]
    v_rings = []
    for y, top_z, hw, side_z in v_stations:
        pts = [
            (0.0, y, top_z),
            (hw, y, side_z),
            (hw * 0.85, y, side_z - 0.024),
            (-hw * 0.85, y, side_z - 0.024),
            (-hw, y, side_z),
        ]
        v_rings.append([bm.verts.new(p) for p in pts])
    _loft_closed_rings(bm, v_rings, cap_start=True, cap_end=True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    visor_mesh = bpy.data.meshes.new("StealthDroneVisorMesh")
    bm.to_mesh(visor_mesh)
    bm.free()
    _set_flat_shaded(visor_mesh)
    visor_mesh.materials.append(mat_visor)

    # --- 3. Crisp cyan forward scanner slit + wingtip micro strobes ---
    bm = bmesh.new()
    _add_prism_box(bm, -0.155, 0.155, 0.86, 1.02, -0.028, -0.008, chamfer=0.006)
    for side in (-1.0, 1.0):
        # Forward stealth cheek intake tick
        _add_prism_box(bm, side * 0.25 if side > 0 else side * 0.34, side * 0.34 if side > 0 else side * 0.25, 0.44, 0.56, -0.018, -0.004, chamfer=0.002)
        # Razor wingtip marker sliver
        _add_prism_box(bm, side * 1.31 if side > 0 else side * 1.38, side * 1.38 if side > 0 else side * 1.31, -0.78, -0.58, 0.250, 0.264, chamfer=0.002)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    scanner_mesh = bpy.data.meshes.new("StealthDroneScannerMesh")
    bm.to_mesh(scanner_mesh)
    bm.free()
    _set_smooth_shaded(scanner_mesh)
    scanner_mesh.materials.append(mat_cyan)

    # --- 4. Glowing deep-amber recessed inner plasma cones ---
    bm = bmesh.new()
    for side in (-1.0, 1.0):
        cx = side * 0.24
        cz = -0.014
        segs = 12
        r_lip = []
        r_mid = []
        for i in range(segs):
            a = (i / segs) * math.tau
            r_lip.append(bm.verts.new((cx + math.cos(a) * 0.068, -1.045, cz + math.sin(a) * 0.041)))
            r_mid.append(bm.verts.new((cx + math.cos(a) * 0.056, -0.82, cz + math.sin(a) * 0.034)))
        apex = bm.verts.new((cx, -1.18, cz))
        _loft_closed_rings(bm, [r_mid, r_lip], cap_start=True, cap_end=False)
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r_lip[i], r_lip[ni], apex))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    thruster_mesh = bpy.data.meshes.new("StealthDroneThrusterMesh")
    bm.to_mesh(thruster_mesh)
    bm.free()
    _set_smooth_shaded(thruster_mesh)
    thruster_mesh.materials.append(mat_amber)

    return {
        "body": body_mesh,
        "visor": visor_mesh,
        "scanner": scanner_mesh,
        "thruster": thruster_mesh,
    }


def _create_stealth_drone(name: str, meshes: dict[str, bpy.types.Mesh], spot_energy: float = 220.0) -> bpy.types.Object:
    root = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(root)

    _link_mesh_object(f"{name}_Body", meshes["body"], parent=root)
    _link_mesh_object(f"{name}_Visor", meshes["visor"], parent=root)
    _link_mesh_object(f"{name}_Scanner", meshes["scanner"], parent=root)
    _link_mesh_object(f"{name}_Thruster", meshes["thruster"], parent=root)

    # Cool cyan-blue forward volumetric spot cone
    ldata = bpy.data.lights.new(f"{name}_Spot", type="SPOT")
    ldata.energy = spot_energy
    ldata.color = (0.24, 0.78, 1.0)
    ldata.spot_size = math.radians(26.0)
    ldata.spot_blend = 0.55
    ldata.shadow_soft_size = 0.04
    spot = bpy.data.objects.new(f"{name}_Spot", ldata)
    bpy.context.collection.objects.link(spot)
    spot.parent = root
    spot.location = (0.0, 1.08, -0.015)
    # Aim forward (+Y) and slightly downward (-6 deg) toward wet asphalt mirror
    spot.rotation_euler = (math.pi * 0.5 - math.radians(6.0), 0.0, 0.0)
    return root


def _build_skyline_pylons(rng: random.Random, mat_pylon, mat_slit_cyan, mat_slit_amber):
    """Distant brutalist monolith skyline pylons with subtle emissive horizontal slit bands."""
    bm_unit = bmesh.new()
    _add_prism_box(bm_unit, -0.5, 0.5, -0.5, 0.5, 0.0, 1.0, chamfer=0.025)
    bmesh.ops.recalc_face_normals(bm_unit, faces=bm_unit.faces)
    pylon_mesh = bpy.data.meshes.new("SkylinePylonMesh")
    bm_unit.to_mesh(pylon_mesh)
    bm_unit.free()
    _set_flat_shaded(pylon_mesh)
    pylon_mesh.materials.append(mat_pylon)

    bm_slit = bmesh.new()
    _add_prism_box(bm_slit, -0.506, 0.506, -0.506, 0.506, -0.5, 0.5)
    bmesh.ops.recalc_face_normals(bm_slit, faces=bm_slit.faces)
    slit_cyan_mesh = bpy.data.meshes.new("SkylineSlitCyanMesh")
    bm_slit.to_mesh(slit_cyan_mesh)
    slit_amber_mesh = slit_cyan_mesh.copy()
    bm_slit.free()
    slit_cyan_mesh.materials.append(mat_slit_cyan)
    slit_amber_mesh.materials.append(mat_slit_amber)

    specs: list[tuple[float, float, float, float, float]] = []
    # Corridor flanking towers along both sides of flight path
    for i in range(20):
        side = -1.0 if i % 2 == 0 else 1.0
        px = side * rng.uniform(11.0, 32.0)
        py = rng.uniform(-58.0, 68.0)
        pw = rng.uniform(2.6, 6.2)
        pd = rng.uniform(3.0, 7.0)
        ph = rng.uniform(12.0, 38.0)
        specs.append((px, py, pw, pd, ph))

    # Distant monumental backdrop skyline behind -Y horizon (leave centerline canyon open for amber rim sheen)
    for px in (-28.0, -19.5, -12.0, 12.2, 20.5, 29.0):
        pw = rng.uniform(5.0, 7.8)
        pd = rng.uniform(4.5, 7.5)
        ph = rng.uniform(22.0, 44.0)
        py = rng.uniform(-86.0, -68.0)
        specs.append((px, py, pw, pd, ph))

    for idx, (px, py, pw, pd, ph) in enumerate(specs):
        _link_mesh_object(f"Pylon_{idx}", pylon_mesh, location=(px, py, 0.0), scale=(pw, pd, ph))
        # Subtle architectural slit bands facing corridor / camera reflections
        band_count = rng.randint(1, 3)
        for b in range(band_count):
            bz = rng.uniform(2.2, min(18.0, ph * 0.72))
            smesh = slit_cyan_mesh if (idx + b) % 3 != 0 else slit_amber_mesh
            _link_mesh_object(
                f"Pylon_{idx}_Slit_{b}",
                smesh,
                location=(px, py, bz),
                scale=(pw, pd, rng.uniform(0.08, 0.14)),
            )


def _create_flat_plane(name: str, size: float, z: float, mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    h = size * 0.5
    v0 = bm.verts.new((-h, -h, z))
    v1 = bm.verts.new((h, -h, z))
    v2 = bm.verts.new((h, h, z))
    v3 = bm.verts.new((-h, h, z))
    bm.faces.new((v0, v1, v2, v3))
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    return _link_mesh_object(name, mesh)


# ---------------------------------------------------------------------------
# Shot 04: Parallel /swarm in Rain
# ---------------------------------------------------------------------------

def build_shot_04(scene, shot):
    """04 · Parallel /swarm in Rain: 8 sleek angular stealth interceptors skimming wet sapphire mirror."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    rng = random.Random(404)

    # Stormy midnight sapphire atmosphere (clean, crisp, zero beige haze)
    common.setup_world(
        scene,
        bg_color=(0.002, 0.005, 0.015),
        strength=0.25,
        volume_density=0.0024,
        volume_anisotropy=0.78,
    )

    mat_wet = _make_wet_mirror_material("WetMirror")
    mat_body = common.make_pbr_material(
        "StealthCarbon",
        (0.032, 0.039, 0.056),
        metallic=0.82,
        roughness=0.22,
        coat_weight=0.90,
        coat_roughness=0.05,
        noise_scale=75.0,
        bump_strength=0.025,
        roughness_var=0.05,
    )
    mat_pylon = common.make_pbr_material(
        "MonolithSlate",
        (0.018, 0.024, 0.038),
        metallic=0.52,
        roughness=0.34,
        noise_scale=18.0,
        bump_strength=0.04,
    )
    mat_visor = common.make_pbr_material(
        "StealthVisor",
        (0.010, 0.025, 0.048),
        metallic=0.35,
        roughness=0.025,
        coat_weight=1.0,
        coat_roughness=0.015,
    )
    mat_cyan = common.make_fresnel_glow_material(
        "DroneCyanScanner",
        core_color=(0.06, 0.42, 0.78),
        rim_color=(0.24, 0.94, 1.0),
        core_strength=3.2,
        rim_strength=15.0,
        power=2.4,
        roughness=0.08,
        metallic=0.10,
    )
    mat_amber = common.make_fresnel_glow_material(
        "DroneAmberPlasma",
        core_color=(1.0, 0.34, 0.04),
        rim_color=(1.0, 0.64, 0.14),
        core_strength=5.0,
        rim_strength=18.0,
        power=2.2,
        roughness=0.08,
        metallic=0.05,
    )
    mat_slit_cyan = common.make_fresnel_glow_material(
        "SkylineSlitCyan",
        core_color=(0.03, 0.24, 0.48),
        rim_color=(0.14, 0.72, 1.0),
        core_strength=1.2,
        rim_strength=5.2,
        power=2.0,
        roughness=0.18,
    )
    mat_slit_amber = common.make_fresnel_glow_material(
        "SkylineSlitAmber",
        core_color=(0.55, 0.20, 0.04),
        rim_color=(1.0, 0.50, 0.14),
        core_strength=1.0,
        rim_strength=4.5,
        power=2.0,
        roughness=0.18,
    )
    mat_rain = _make_rain_material("RainStreak")

    _create_flat_plane("WetGround", size=320.0, z=0.0, mat=mat_wet)
    _build_skyline_pylons(rng, mat_pylon, mat_slit_cyan, mat_slit_amber)

    # 8 angular stealth interceptors in staggered V-chevron swarm flying along +Y
    drone_meshes = _build_stealth_drone_meshes(mat_body, mat_visor, mat_cyan, mat_amber)
    formations = [
        (0.00,  0.00, 1.48),   # 0 Hero lead
        (-2.10, -2.05, 1.18),  # 1 Inner L (low)
        (2.10,  -2.40, 1.62),  # 2 Inner R (slightly higher)
        (-2.90, -4.40, 1.96),  # 3 Mid L (tucked cleanly into frame)
        (3.90,  -4.85, 1.32),  # 4 Mid R
        (-0.95, -4.55, 0.86),  # 5 Low skimmer L
        (1.40,  -6.10, 2.25),  # 6 High R
        (-2.25, -7.20, 2.48),  # 7 Rear overwatch L
    ]
    lead_y0 = -6.0
    lead_y1 = 46.0
    lead_ymid = 0.5 * (lead_y0 + lead_y1)
    fmid = (f0 + f1) // 2

    lead_drone = None
    for idx, (ox, oy, oz) in enumerate(formations):
        d = _create_stealth_drone(f"Drone_{idx}", drone_meshes, spot_energy=220.0)
        if idx == 0:
            lead_drone = d
        y0 = oy + lead_y0
        y1 = oy + lead_y1
        ymid = oy + lead_ymid
        x_sway = 0.0 if idx == 0 else rng.uniform(-0.32, 0.32)
        z_bob = 0.08 if idx == 0 else rng.uniform(-0.14, 0.18)
        bank = -0.09 if idx == 0 else rng.uniform(-0.14, 0.14)

        common.key_linear_or_bezier(d, "location", f0, (ox, y0, oz), "BEZIER")
        common.key_linear_or_bezier(d, "location", fmid, (ox + x_sway, ymid, oz + z_bob), "BEZIER")
        common.key_linear_or_bezier(d, "location", f1, (ox * 1.06, y1, oz + 0.05), "BEZIER")

        common.key_linear_or_bezier(d, "rotation_euler", f0, (0.03, bank, 0.0), "BEZIER")
        common.key_linear_or_bezier(d, "rotation_euler", fmid, (0.025, bank * 0.65, 0.0), "BEZIER")
        common.key_linear_or_bezier(d, "rotation_euler", f1, (0.02, -bank * 0.5, 0.0), "BEZIER")

    # 650 ultra-fine angled rain streaks (shared slim diamond-needle mesh)
    bm_rain = bmesh.new()
    r = 0.0035
    r_bot = [bm_rain.verts.new((r, 0.0, -0.5)), bm_rain.verts.new((0.0, r, -0.5)), bm_rain.verts.new((-r, 0.0, -0.5)), bm_rain.verts.new((0.0, -r, -0.5))]
    r_top = [bm_rain.verts.new((r, 0.0,  0.5)), bm_rain.verts.new((0.0, r,  0.5)), bm_rain.verts.new((-r, 0.0,  0.5)), bm_rain.verts.new((0.0, -r,  0.5))]
    _loft_closed_rings(bm_rain, [r_bot, r_top], cap_start=True, cap_end=True)
    bmesh.ops.recalc_face_normals(bm_rain, faces=bm_rain.faces)
    rain_mesh = bpy.data.meshes.new("RainStreakMesh")
    bm_rain.to_mesh(rain_mesh)
    bm_rain.free()
    rain_mesh.materials.append(mat_rain)

    for i in range(650):
        rx = rng.uniform(-11.5, 11.5)
        ry = rng.uniform(-14.0, 62.0)
        rz = rng.uniform(0.25, 10.5)
        length = rng.uniform(0.55, 1.35)
        r_obj = _link_mesh_object(
            f"Rain_{i}",
            rain_mesh,
            rotation=(0.24, 0.14, 0.0),
            scale=(1.0, 1.0, length),
        )
        # Continuous angled fall for crisp motion-blurred storm streaks
        common.key_linear_or_bezier(r_obj, "location", f0, (rx + 1.2, ry + 3.2, rz + 7.5), "LINEAR")
        common.key_linear_or_bezier(r_obj, "location", f1, (rx - 1.4, ry - 4.0, rz - 9.5), "LINEAR")

    # Lighting: ALL visible_camera=False! Cool slate-blue sky strip + distant amber horizon rim behind skyline
    common.add_area_light(
        "SkyStrip",
        (0.0, 20.0, 19.0),
        (0.0, 20.0, 0.0),
        1400.0,
        (0.24, 0.54, 1.0),
        size=34.0,
        size_y=7.5,
        visible_camera=False,
        spread=70,
    )
    warm = common.add_area_light(
        "WarmHorizon",
        (0.0, -108.0, 9.5),
        (0.0, 26.0, 1.2),
        1250.0,
        (1.0, 0.48, 0.14),
        size=42.0,
        size_y=8.0,
        visible_camera=False,
        spread=60,
    )
    try:
        warm.visible_glossy = False
        warm.visible_transmission = False
    except Exception:
        pass
    common.add_area_light(
        "ChaseRimCyan",
        (-10.5, 4.0, 5.2),
        (0.0, -2.0, 1.6),
        850.0,
        (0.32, 0.78, 1.0),
        size=9.0,
        size_y=3.0,
        visible_camera=False,
        spread=55,
    )

    # Tight dynamic low-angle front-3/4 chase camera (forward-scattered cyan beams + distant amber reflection)
    cam_0 = (-3.1, lead_y0 + 6.0, 0.74)
    cam_1 = (-1.1, lead_y1 + 5.3, 0.60)
    tgt_0 = (0.65, lead_y0 - 1.8, 1.32)
    tgt_1 = (0.95, lead_y1 - 2.0, 1.28)
    cam, tgt = common.make_camera("Cam04", cam_0, tgt_0, lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    if lead_drone is not None:
        cam.data.dof.focus_object = lead_drone

    common.key_linear_or_bezier(cam, "location", f0, cam_0, "LINEAR")
    common.key_linear_or_bezier(cam, "location", f1, cam_1, "LINEAR")
    common.key_linear_or_bezier(tgt, "location", f0, tgt_0, "LINEAR")
    common.key_linear_or_bezier(tgt, "location", f1, tgt_1, "LINEAR")


# ---------------------------------------------------------------------------
# Shot 05: Code-to-Silicon Forge (multi-tier die packages + Fresnel cyan)
# ---------------------------------------------------------------------------

def _create_tiered_die_mesh(name: str, mat_body, mat_collar, mat_cap, mat_pad) -> bpy.types.Mesh:
    """Multi-tier silicon package mesh: chamfered tower + perimeter busbar collar + stepped cap + recessed pad.

    Base tower extends z=-1.5..0.0 so rigid upward animation preserves razor-sharp macro bevel proportions.
    """
    bm = bmesh.new()

    # Slot 0: main chamfered die tower
    _add_prism_box(bm, -0.48, 0.48, -0.48, 0.48, -1.50, 0.00, chamfer=0.055, mat_index=0)

    # Slot 1: slim perimeter copper/gold busbar trace collar (4 crisp chamfered rail segments + corner pads)
    rail_z0, rail_z1 = 0.00, 0.042
    _add_prism_box(bm, -0.44, 0.44,  0.37, 0.44, rail_z0, rail_z1, chamfer=0.014, mat_index=1)
    _add_prism_box(bm, -0.44, 0.44, -0.44, -0.37, rail_z0, rail_z1, chamfer=0.014, mat_index=1)
    _add_prism_box(bm,  0.37, 0.44, -0.37,  0.37, rail_z0, rail_z1, chamfer=0.008, mat_index=1)
    _add_prism_box(bm, -0.44, -0.37, -0.37,  0.37, rail_z0, rail_z1, chamfer=0.008, mat_index=1)
    # 4 tiny raised busbar contact micro-tabs along outer collar edges
    for side in (-1.0, 1.0):
        _add_prism_box(bm, side * 0.16 - 0.035, side * 0.16 + 0.035,  0.415, 0.455, 0.00, 0.052, chamfer=0.005, mat_index=1)
        _add_prism_box(bm, side * 0.16 - 0.035, side * 0.16 + 0.035, -0.455, -0.415, 0.00, 0.052, chamfer=0.005, mat_index=1)

    # Slot 2: stepped inner silicon cap framing a recessed dark center pad
    cap_z0, cap_z1 = 0.00, 0.072
    _add_prism_box(bm, -0.33, 0.33,  0.19, 0.33, cap_z0, cap_z1, chamfer=0.018, mat_index=2)
    _add_prism_box(bm, -0.33, 0.33, -0.33, -0.19, cap_z0, cap_z1, chamfer=0.018, mat_index=2)
    _add_prism_box(bm,  0.19, 0.33, -0.19,  0.19, cap_z0, cap_z1, chamfer=0.006, mat_index=2)
    _add_prism_box(bm, -0.33, -0.19, -0.19,  0.19, cap_z0, cap_z1, chamfer=0.006, mat_index=2)

    # Slot 3: recessed dark center pad inside the cap well
    _add_prism_box(bm, -0.19, 0.19, -0.19, 0.19, 0.00, 0.030, chamfer=0.010, mat_index=3)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_flat_shaded(mesh)
    mesh.materials.append(mat_body)
    mesh.materials.append(mat_collar)
    mesh.materials.append(mat_cap)
    mesh.materials.append(mat_pad)
    return mesh


def _create_wafer_disc(name: str, radius: float, depth: float, mat_wafer, mat_ring) -> bpy.types.Object:
    """Silicon wafer carrier disc with subtle beveled perimeter rings (top sits cleanly at z=0.0)."""
    bm = bmesh.new()
    segs = 96
    r_bot = []
    r_mid = []
    r_top = []
    for i in range(segs):
        a = (i / segs) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        r_bot.append(bm.verts.new((ca * radius, sa * radius, -depth)))
        r_mid.append(bm.verts.new((ca * radius, sa * radius, -0.04)))
        r_top.append(bm.verts.new((ca * (radius - 0.04), sa * (radius - 0.04), 0.0)))
    _loft_closed_rings(bm, [r_bot, r_mid, r_top], cap_start=True, cap_end=True, mat_index=0)

    # Subtle outer concentric gold scribe ring framing the die array
    for r_in, r_out, rz in ((4.42, 4.46, 0.014), (4.62, 4.65, 0.009)):
        ro0 = [bm.verts.new((math.cos(i / segs * math.tau) * r_out, math.sin(i / segs * math.tau) * r_out, -0.002)) for i in range(segs)]
        ro1 = [bm.verts.new((math.cos(i / segs * math.tau) * r_out, math.sin(i / segs * math.tau) * r_out, rz)) for i in range(segs)]
        ri1 = [bm.verts.new((math.cos(i / segs * math.tau) * r_in, math.sin(i / segs * math.tau) * r_in, rz)) for i in range(segs)]
        ri0 = [bm.verts.new((math.cos(i / segs * math.tau) * r_in, math.sin(i / segs * math.tau) * r_in, -0.002)) for i in range(segs)]
        _loft_closed_rings(bm, [ro0, ro1, ri1, ri0, ro0], cap_start=False, cap_end=False, mat_index=1)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"{name}Mesh")
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth_shaded(mesh)
    mesh.materials.append(mat_wafer)
    mesh.materials.append(mat_ring)
    return _link_mesh_object(name, mesh)


def build_shot_05(scene, shot):
    """05 · Code-to-Silicon Forge: Macro optical wafer & multi-tier gold/copper/Fresnel-cyan RISC dies."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    rng = random.Random(505)
    common.setup_world(scene, bg_color=(0.005, 0.008, 0.015), strength=0.45, volume_density=0.006)

    mat_si = common.make_pbr_material(
        "SiliconWafer",
        (0.050, 0.078, 0.132),
        metallic=0.90,
        roughness=0.13,
        coat_weight=0.92,
        coat_roughness=0.025,
    )
    mat_cap = common.make_pbr_material(
        "DieAnodizedCap",
        (0.024, 0.034, 0.055),
        metallic=0.72,
        roughness=0.20,
        coat_weight=0.65,
        coat_roughness=0.06,
    )
    mat_pad = common.make_pbr_material(
        "DieRecessedPad",
        (0.009, 0.012, 0.020),
        metallic=0.30,
        roughness=0.38,
    )
    mat_gold = common.make_pbr_material(
        "GoldTrace",
        (0.96, 0.74, 0.28),
        metallic=1.0,
        roughness=0.17,
        noise_scale=52.0,
        bump_strength=0.025,
    )
    mat_copper = common.make_pbr_material(
        "CopperVia",
        (0.86, 0.44, 0.22),
        metallic=1.0,
        roughness=0.20,
        noise_scale=60.0,
        bump_strength=0.02,
    )
    # Fresnel-rimmed cyan logic blocks — zero white clipping!
    mat_cyan = common.make_fresnel_glow_material(
        "LogicPulse",
        core_color=(0.04, 0.30, 0.55),
        rim_color=(0.14, 0.88, 1.0),
        core_strength=1.8,
        rim_strength=7.5,
        power=2.2,
        roughness=0.10,
        metallic=0.15,
    )

    _create_wafer_disc("SiliconWafer", radius=7.5, depth=1.8, mat_wafer=mat_si, mat_ring=mat_gold)

    # 4 shared multi-tier die-package meshes (copper collar on si/gold/cyan, gold collar on copper)
    blk_mesh_si = _create_tiered_die_mesh("DieBlockSi", mat_si, mat_copper, mat_cap, mat_pad)
    blk_mesh_gold = _create_tiered_die_mesh("DieBlockGold", mat_gold, mat_copper, mat_cap, mat_pad)
    blk_mesh_cu = _create_tiered_die_mesh("DieBlockCopper", mat_copper, mat_gold, mat_cap, mat_pad)
    blk_mesh_cy = _create_tiered_die_mesh("DieBlockCyan", mat_cyan, mat_gold, mat_cap, mat_pad)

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
            if rval < 0.095:
                mesh = blk_mesh_cy
                h = rng.uniform(0.20, 0.36)
            elif rval < 0.35:
                mesh = blk_mesh_gold
                h = rng.uniform(0.26, 0.86)
            elif rval < 0.58:
                mesh = blk_mesh_cu
                h = rng.uniform(0.16, 0.58)
            else:
                mesh = blk_mesh_si
                h = rng.uniform(0.24, 1.15)

            w = rng.uniform(0.36, 0.50)
            blk = _link_mesh_object(f"Die_{gx}_{gy}", mesh, location=(x, y, -0.08), scale=(w, w, 1.0))

            # Rigid upward emergence preserves exact bevel/collar proportions
            t_start = f0 + int(dist * 15.0)
            t_end = min(f1 - 24, t_start + 42)
            common.key_linear_or_bezier(blk, "location", f0, (x, y, -0.08), "BEZIER")
            common.key_linear_or_bezier(blk, "location", t_start, (x, y, -0.08), "BEZIER")
            common.key_linear_or_bezier(blk, "location", t_end, (x, y, h), "BEZIER")

    # Moody cleanroom strip lighting (all visible_camera=False, spread=60)
    common.add_area_light(
        "StripA",
        (-3.5, -2.5, 4.8),
        (0.0, 0.0, 0.2),
        260.0,
        (0.86, 0.94, 1.0),
        size=6.0,
        size_y=0.7,
        visible_camera=False,
        spread=60,
    )
    common.add_area_light(
        "StripB",
        (3.8, 2.2, 3.6),
        (0.0, 0.0, 0.2),
        220.0,
        (1.0, 0.80, 0.46),
        size=5.5,
        size_y=0.65,
        visible_camera=False,
        spread=60,
    )
    common.add_area_light(
        "RimLow",
        (-4.2, 3.5, 1.2),
        (0.0, 0.0, 0.3),
        180.0,
        (0.20, 0.78, 1.0),
        size=4.0,
        size_y=0.5,
        visible_camera=False,
        spread=60,
    )

    # Slightly lower heroic macro camera sweep
    cam, _ = common.make_camera("Cam05", (6.0, -5.6, 3.6), (0.0, 0.0, 0.35), lens_mm=shot["lens_mm"], fstop=shot["fstop"])
    common.key_linear_or_bezier(cam, "location", f0, (6.0, -5.6, 3.6), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (2.0, -6.2, 2.1), "BEZIER")
