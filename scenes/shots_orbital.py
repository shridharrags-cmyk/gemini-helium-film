"""Upgraded Blender 4.3+ / 5.x Cycles builders for Shots 01-03 (Orbital & Prism).

Exports:
  - build_shot_01(scene, shot)
  - build_shot_02(scene, shot)
  - build_shot_03(scene, shot)

All meshes are built deterministically via bmesh (zero bpy.data.active_object /
context-dependent primitive ops) and zero circular imports from build_film.py.
"""
from __future__ import annotations

import inspect
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

import common


# ---------------------------------------------------------------------------
# Defensive compatibility shims for helpers being added to common.py
# ---------------------------------------------------------------------------

def _has_param(fn, param_name: str) -> bool:
    try:
        return param_name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def _set_visible_camera(obj: bpy.types.Object, visible: bool) -> None:
    if hasattr(obj, "visible_camera"):
        try:
            obj.visible_camera = visible
        except Exception:
            pass


def _add_area_light(
    name: str,
    location,
    target,
    energy: float,
    color=(1.0, 1.0, 1.0),
    size: float = 2.0,
    shape: str = "RECTANGLE",
    size_y: float = 1.0,
    visible_camera: bool = False,
    spread: float | None = None,
) -> bpy.types.Object:
    fn = common.add_area_light
    kwargs = {
        "size": size,
        "shape": shape,
        "size_y": size_y,
    }
    pass_vis = _has_param(fn, "visible_camera")
    pass_spread = _has_param(fn, "spread")
    if pass_vis:
        kwargs["visible_camera"] = visible_camera
    if pass_spread and spread is not None:
        kwargs["spread"] = spread

    obj = fn(name, location, target, energy, color, **kwargs)
    if not pass_vis:
        _set_visible_camera(obj, visible_camera)
    if not pass_spread and spread is not None and obj.data is not None and hasattr(obj.data, "spread"):
        try:
            obj.data.spread = math.radians(float(spread))
        except Exception:
            pass
    return obj


def _add_point_light(
    name: str,
    location,
    energy: float,
    color=(1.0, 1.0, 1.0),
    radius: float = 0.15,
    visible_camera: bool = False,
) -> bpy.types.Object:
    fn = getattr(common, "add_point_light", None)
    if fn is not None:
        kwargs = {"radius": radius}
        pass_vis = _has_param(fn, "visible_camera")
        if pass_vis:
            kwargs["visible_camera"] = visible_camera
        obj = fn(name, location, energy, color, **kwargs)
        if not pass_vis:
            _set_visible_camera(obj, visible_camera)
        return obj

    ldata = bpy.data.lights.new(name=name, type="POINT")
    ldata.energy = energy
    ldata.color = color[:3]
    ldata.shadow_soft_size = radius
    obj = bpy.data.objects.new(name=name, object_data=ldata)
    bpy.context.collection.objects.link(obj)
    obj.location = Vector(location)
    _set_visible_camera(obj, visible_camera)
    return obj


def _make_fresnel_glow_material(
    name: str,
    core_color,
    rim_color,
    core_strength: float = 1.5,
    rim_strength: float = 14.0,
    power: float = 2.8,
    roughness: float = 0.12,
    metallic: float = 0.1,
) -> bpy.types.Material:
    fn = getattr(common, "make_fresnel_glow_material", None)
    if fn is not None:
        return fn(
            name,
            core_color,
            rim_color,
            core_strength=core_strength,
            rim_strength=rim_strength,
            power=power,
            roughness=roughness,
            metallic=metallic,
        )

    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (700, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (340, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-560, 0)
    lw.inputs["Blend"].default_value = 0.5

    pwr = nt.nodes.new("ShaderNodeMath")
    pwr.location = (-320, 0)
    pwr.operation = "POWER"
    pwr.inputs[1].default_value = power
    nt.links.new(lw.outputs["Facing"], pwr.inputs[0])

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (-60, 120)
    mix_col.inputs["A"].default_value = (*core_color[:3], 1.0)
    mix_col.inputs["B"].default_value = (*rim_color[:3], 1.0)
    nt.links.new(pwr.outputs["Value"], mix_col.inputs["Factor"])

    mr_str = nt.nodes.new("ShaderNodeMapRange")
    mr_str.location = (-60, -140)
    mr_str.inputs["From Min"].default_value = 0.0
    mr_str.inputs["From Max"].default_value = 1.0
    mr_str.inputs["To Min"].default_value = core_strength
    mr_str.inputs["To Max"].default_value = rim_strength
    nt.links.new(pwr.outputs["Value"], mr_str.inputs["Value"])

    common.set_input(bsdf, ("Base Color",), (*core_color[:3], 1.0))
    common.set_input(bsdf, ("Metallic",), metallic)
    common.set_input(bsdf, ("Roughness",), roughness)

    em_col_sock = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
    if em_col_sock is not None:
        nt.links.new(mix_col.outputs["Result"], em_col_sock)
    em_str_sock = bsdf.inputs.get("Emission Strength")
    if em_str_sock is not None:
        nt.links.new(mr_str.outputs["Result"], em_str_sock)
    return mat


def _make_dichroic_crystal_material(
    name: str,
    base_color=(0.14, 0.28, 0.58),
    edge_color=(0.25, 0.85, 1.0),
    secondary_color=(0.56, 0.34, 1.0),
    ior: float = 1.62,
    edge_emission: float = 4.5,
    roughness: float = 0.03,
) -> bpy.types.Material:
    fn = getattr(common, "make_dichroic_crystal_material", None)
    if fn is not None:
        return fn(
            name,
            base_color=base_color,
            edge_color=edge_color,
            secondary_color=secondary_color,
            ior=ior,
            edge_emission=edge_emission,
            roughness=roughness,
        )

    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (400, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-560, 60)
    lw.inputs["Blend"].default_value = 0.42

    mix_edge = nt.nodes.new("ShaderNodeMix")
    mix_edge.data_type = "RGBA"
    mix_edge.location = (-220, 140)
    mix_edge.inputs["A"].default_value = (*secondary_color[:3], 1.0)
    mix_edge.inputs["B"].default_value = (*edge_color[:3], 1.0)
    nt.links.new(lw.outputs["Fresnel"], mix_edge.inputs["Factor"])

    pwr = nt.nodes.new("ShaderNodeMath")
    pwr.location = (-260, -140)
    pwr.operation = "POWER"
    pwr.inputs[1].default_value = 2.6
    nt.links.new(lw.outputs["Facing"], pwr.inputs[0])

    mult = nt.nodes.new("ShaderNodeMath")
    mult.location = (40, -140)
    mult.operation = "MULTIPLY"
    mult.inputs[1].default_value = edge_emission
    nt.links.new(pwr.outputs["Value"], mult.inputs[0])

    common.set_input(bsdf, ("Base Color",), (*base_color[:3], 1.0))
    common.set_input(bsdf, ("Metallic",), 0.04)
    common.set_input(bsdf, ("Roughness",), roughness)
    common.set_input(bsdf, ("IOR",), ior)
    common.set_input(bsdf, ("Transmission Weight", "Transmission"), 0.96)
    common.set_input(bsdf, ("Coat Weight", "Clearcoat"), 1.0)
    common.set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.02)

    em_col_sock = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
    if em_col_sock is not None:
        nt.links.new(mix_edge.outputs["Result"], em_col_sock)
    em_str_sock = bsdf.inputs.get("Emission Strength")
    if em_str_sock is not None:
        nt.links.new(mult.outputs["Value"], em_str_sock)
    return mat


# ---------------------------------------------------------------------------
# Local deterministic bmesh geometry helpers (zero circular imports)
# ---------------------------------------------------------------------------

def _link_mesh(name: str, bm: bmesh.types.BMesh, mat=None, smooth: bool = True) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if smooth:
        common.smooth_shade(obj)
    else:
        mesh.polygons.foreach_set("use_smooth", [False] * len(mesh.polygons))
        mesh.update()
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def _build_torus_bmesh(
    bm: bmesh.types.BMesh,
    major_radius: float,
    minor_radius: float,
    major_segments: int = 96,
    minor_segments: int = 24,
    mat_index: int = 0,
    x_scale: float = 1.0,
    z_scale: float = 1.0,
) -> None:
    rings = []
    for i in range(major_segments):
        theta = (i / major_segments) * math.tau
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_segments):
            phi = (j / minor_segments) * math.tau
            cp, sp = math.cos(phi), math.sin(phi)
            r = major_radius + minor_radius * cp * x_scale
            v = bm.verts.new((r * ct, r * st, minor_radius * sp * z_scale))
            ring.append(v)
        rings.append(ring)

    for i in range(major_segments):
        ni = (i + 1) % major_segments
        r0, r1 = rings[i], rings[ni]
        for j in range(minor_segments):
            nj = (j + 1) % minor_segments
            f = bm.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
            f.material_index = mat_index


def _create_uv_sphere(
    name: str,
    radius: float,
    segments: int = 32,
    rings: int = 20,
    location=(0.0, 0.0, 0.0),
    mat=None,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=radius)
    obj = _link_mesh(name, bm, mat=mat, smooth=True)
    obj.location = Vector(location)
    return obj


def _create_cylinder(
    name: str,
    radius: float,
    depth: float,
    vertices: int = 32,
    location=(0.0, 0.0, 0.0),
    mat=None,
    bevel_width: float = 0.0,
    bevel_segments: int = 2,
    smooth: bool = True,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=vertices,
        radius1=radius,
        radius2=radius,
        depth=depth,
    )
    if bevel_width > 0.0:
        cap_edges = [
            e for e in bm.edges
            if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-4
        ]
        if cap_edges:
            bmesh.ops.bevel(
                bm,
                geom=cap_edges,
                offset=bevel_width,
                segments=bevel_segments,
                affect="EDGES",
                clamp_overlap=True,
            )
    obj = _link_mesh(name, bm, mat=mat, smooth=smooth)
    obj.location = Vector(location)
    return obj


def _create_icosphere(
    name: str,
    radius: float,
    subdivisions: int = 1,
    mat=None,
    smooth: bool = False,
    bevel_width: float = 0.0,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius)
    if bevel_width > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel_width,
            segments=2,
            affect="EDGES",
            clamp_overlap=True,
        )
    return _link_mesh(name, bm, mat=mat, smooth=smooth)


def _create_wire_icosahedron(
    name: str,
    radius: float,
    strut_radius: float = 0.012,
    subdivisions: int = 1,
    mat=None,
) -> bpy.types.Object:
    src = bmesh.new()
    bmesh.ops.create_icosphere(src, subdivisions=subdivisions, radius=radius)
    edge_pairs = [(e.verts[0].co.copy(), e.verts[1].co.copy()) for e in src.edges]
    src.free()

    bm = bmesh.new()
    for p0, p1 in edge_pairs:
        vec = p1 - p0
        length = vec.length
        if length < 1e-5:
            continue
        mid = (p0 + p1) * 0.5
        rot = vec.normalized().to_track_quat("Z", "X").to_matrix().to_4x4()
        xform = Matrix.Translation(mid) @ rot
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=8,
            radius1=strut_radius,
            radius2=strut_radius,
            depth=length,
            matrix=xform,
        )
    return _link_mesh(name, bm, mat=mat, smooth=True)


def create_gimbal_ring(
    name: str,
    major_radius: float,
    minor_radius: float,
    segments: int = 96,
    mat=None,
    notch_count: int = 0,
    notch_mat=None,
    collar_count: int = 0,
    collar_mat=None,
    accent_mat=None,
) -> bpy.types.Object:
    """Create a precision machined gimbal ring with optional chamfered lugs & collar clamps."""
    bm = bmesh.new()
    _build_torus_bmesh(bm, major_radius, minor_radius, major_segments=segments, minor_segments=28)
    ring = _link_mesh(name, bm, mat=mat, smooth=True)

    # Machined recessed lugs
    if notch_count > 0:
        bm_lug = bmesh.new()
        for i in range(notch_count):
            a = (i / notch_count) * math.tau
            rot = Matrix.Rotation(a, 4, "Z")
            pos = Vector((math.cos(a) * major_radius, math.sin(a) * major_radius, 0.0))
            sx, sy, sz = minor_radius * 2.25, minor_radius * 0.78, minor_radius * 2.35
            xf = Matrix.Translation(pos) @ rot @ Matrix.Diagonal((sx, sy, sz, 1.0))
            bmesh.ops.create_cube(bm_lug, size=1.0, matrix=xf)
        bmesh.ops.bevel(
            bm_lug,
            geom=list(bm_lug.edges),
            offset=minor_radius * 0.14,
            segments=2,
            affect="EDGES",
            clamp_overlap=True,
        )
        lugs = _link_mesh(f"{name}_Lugs", bm_lug, mat=notch_mat or mat, smooth=True)
        lugs.parent = ring

    # Heavy chamfered collar clamps with subtle glowing index pins
    if collar_count > 0:
        bm_col = bmesh.new()
        bm_pin = bmesh.new() if accent_mat is not None else None
        for i in range(collar_count):
            a = (i / collar_count) * math.tau + math.pi / collar_count
            rot = Matrix.Rotation(a, 4, "Z")
            pos = Vector((math.cos(a) * major_radius, math.sin(a) * major_radius, 0.0))
            xf = Matrix.Translation(pos) @ rot @ Matrix.Diagonal(
                (minor_radius * 3.15, minor_radius * 2.2, minor_radius * 3.05, 1.0)
            )
            bmesh.ops.create_cube(bm_col, size=1.0, matrix=xf)
            if bm_pin is not None:
                p_out = Vector((math.cos(a) * (major_radius + minor_radius * 1.56), math.sin(a) * (major_radius + minor_radius * 1.56), 0.0))
                pxf = Matrix.Translation(p_out) @ rot @ Matrix.Diagonal(
                    (minor_radius * 0.35, minor_radius * 1.15, minor_radius * 0.72, 1.0)
                )
                bmesh.ops.create_cube(bm_pin, size=1.0, matrix=pxf)

        bmesh.ops.bevel(
            bm_col,
            geom=list(bm_col.edges),
            offset=minor_radius * 0.24,
            segments=3,
            affect="EDGES",
            clamp_overlap=True,
        )
        collars = _link_mesh(f"{name}_Collars", bm_col, mat=collar_mat or notch_mat or mat, smooth=True)
        collars.parent = ring
        if bm_pin is not None:
            pins = _link_mesh(f"{name}_CollarPins", bm_pin, mat=accent_mat, smooth=True)
            pins.parent = ring

    return ring


def create_dark_floor(name: str = "ObsidianFloor", size: float = 120.0, z: float = -2.6, mat=None) -> bpy.types.Object:
    bm = bmesh.new()
    hs = size * 0.5
    v0 = bm.verts.new((-hs, -hs, 0.0))
    v1 = bm.verts.new((hs, -hs, 0.0))
    v2 = bm.verts.new((hs, hs, 0.0))
    v3 = bm.verts.new((-hs, hs, 0.0))
    bm.faces.new((v0, v1, v2, v3))
    obj = _link_mesh(name, bm, mat=mat, smooth=False)
    obj.location = Vector((0.0, 0.0, z))
    return obj


def _create_bipyramid_prism_mesh(
    name: str,
    sides: int = 6,
    radius: float = 1.02,
    half_height: float = 1.48,
    bevel_width: float = 0.028,
    mat=None,
) -> bpy.types.Object:
    """Single closed hexagonal bipyramid crystal with beveled crisp facets (no center seam)."""
    bm = bmesh.new()
    eq = []
    for i in range(sides):
        a = (i / sides) * math.tau
        eq.append(bm.verts.new((math.cos(a) * radius, math.sin(a) * radius, 0.0)))
    v_top = bm.verts.new((0.0, 0.0, half_height))
    v_bot = bm.verts.new((0.0, 0.0, -half_height))

    for i in range(sides):
        ni = (i + 1) % sides
        bm.faces.new((eq[i], eq[ni], v_top))
        bm.faces.new((eq[ni], eq[i], v_bot))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bevel_width > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel_width,
            segments=2,
            affect="EDGES",
            clamp_overlap=True,
        )
    # Flat shading preserves crisp dichroic facet breaks
    return _link_mesh(name, bm, mat=mat, smooth=False)


# ---------------------------------------------------------------------------
# Shot 01: Genesis Orbital
# ---------------------------------------------------------------------------

def build_shot_01(scene, shot):
    """01 · Genesis Orbital: Obsidian void, Fresnel sapphire/cyan nucleons, machined collar gimbal."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    common.setup_world(
        scene,
        bg_color=(0.002, 0.004, 0.010),
        strength=0.22,
        volume_density=0.0045,
        volume_anisotropy=0.72,
    )

    mat_ti = common.make_pbr_material(
        "Titanium",
        (0.24, 0.28, 0.36),
        metallic=0.95,
        roughness=0.20,
        noise_scale=30.0,
        bump_strength=0.04,
        roughness_var=0.07,
    )
    mat_dark_ti = common.make_pbr_material(
        "AnodizedTi",
        (0.055, 0.070, 0.105),
        metallic=0.90,
        roughness=0.28,
        noise_scale=42.0,
        bump_strength=0.03,
        roughness_var=0.05,
    )
    mat_glass = common.make_pbr_material(
        "ContainmentGlass",
        (0.76, 0.90, 1.0),
        metallic=0.0,
        roughness=0.025,
        transmission=0.96,
        ior=1.52,
        coat_weight=1.0,
        coat_roughness=0.015,
    )
    mat_nucleon_cyan = _make_fresnel_glow_material(
        "NucleonCyan",
        core_color=(0.04, 0.16, 0.55),
        rim_color=(0.18, 0.90, 1.0),
        core_strength=1.6,
        rim_strength=11.0,
        power=2.6,
        roughness=0.10,
        metallic=0.12,
    )
    mat_nucleon_iris = _make_fresnel_glow_material(
        "NucleonIris",
        core_color=(0.08, 0.08, 0.42),
        rim_color=(0.50, 0.38, 1.0),
        core_strength=1.4,
        rim_strength=10.0,
        power=2.6,
        roughness=0.12,
        metallic=0.12,
    )
    mat_track_cyan = common.make_pbr_material(
        "TrackCyan",
        (0.14, 0.78, 1.0),
        emission_color=(0.16, 0.84, 1.0),
        emission_strength=6.5,
        roughness=0.12,
    )
    mat_track_iris = common.make_pbr_material(
        "TrackIris",
        (0.46, 0.36, 1.0),
        emission_color=(0.50, 0.38, 1.0),
        emission_strength=6.5,
        roughness=0.12,
    )
    mat_rib_glow = common.make_pbr_material(
        "InnerWireRib",
        (0.28, 0.34, 0.46),
        metallic=0.92,
        roughness=0.18,
        emission_color=(0.24, 0.62, 1.0),
        emission_strength=1.4,
    )
    mat_electron = common.make_pbr_material(
        "ElectronCore",
        (0.88, 0.96, 1.0),
        emission_color=(0.30, 0.88, 1.0),
        emission_strength=16.0,
        roughness=0.05,
    )
    mat_pin_gold = common.make_pbr_material(
        "CollarGoldPin",
        (0.95, 0.72, 0.28),
        emission_color=(1.0, 0.72, 0.24),
        emission_strength=6.0,
    )
    mat_floor = common.make_pbr_material(
        "ObsidianFloor",
        (0.008, 0.011, 0.019),
        metallic=0.18,
        roughness=0.09,
        coat_weight=0.88,
        coat_roughness=0.035,
        noise_scale=14.0,
        bump_strength=0.018,
        roughness_var=0.04,
    )

    create_dark_floor(z=-2.74, mat=mat_floor)

    # Sized to stay fully inside 16:9 action-safe at qa_frame=110 with 35mm lens
    g_outer = create_gimbal_ring(
        "GimbalOuter",
        2.06,
        0.078,
        mat=mat_ti,
        notch_count=24,
        notch_mat=mat_dark_ti,
        collar_count=4,
        collar_mat=mat_dark_ti,
        accent_mat=mat_pin_gold,
    )
    g_mid = create_gimbal_ring(
        "GimbalMid",
        1.58,
        0.056,
        mat=mat_dark_ti,
        notch_count=16,
        notch_mat=mat_ti,
        collar_count=4,
        collar_mat=mat_ti,
        accent_mat=mat_track_cyan,
    )
    g_inner = create_gimbal_ring(
        "GimbalInner",
        1.14,
        0.028,
        mat=mat_rib_glow,
        collar_count=4,
        collar_mat=mat_dark_ti,
    )

    # Delicate orthogonal inner containment wire ribs around the glass shell
    rib_root = bpy.data.objects.new("ContainmentRibs", None)
    bpy.context.collection.objects.link(rib_root)
    for idx, rot in enumerate((
        (0.0, 0.0, 0.0),
        (math.pi * 0.5, 0.0, 0.0),
        (0.0, math.pi * 0.5, 0.0),
        (math.pi * 0.25, math.pi * 0.25, 0.0),
    )):
        rib = create_gimbal_ring(f"WireRib_{idx}", 0.84, 0.0085, segments=72, mat=mat_rib_glow)
        rib.rotation_euler = rot
        rib.parent = rib_root

    # Twin Helium electron tracks & spheres
    r_track = 2.48
    e_orb_a = create_gimbal_ring("ElectronTrackA", r_track, 0.0085, segments=128, mat=mat_track_cyan)
    e_orb_b = create_gimbal_ring("ElectronTrackB", r_track, 0.0085, segments=128, mat=mat_track_iris)
    for orb, ea_name, e_mat, ring_mat in (
        (e_orb_a, "ElectronA", mat_electron, mat_track_cyan),
        (e_orb_b, "ElectronB", mat_electron, mat_track_iris),
    ):
        el = _create_uv_sphere(ea_name, radius=0.086, segments=28, rings=18, location=(r_track, 0.0, 0.0), mat=e_mat)
        el.parent = orb
        # Fine equatorial stabilizer ring around each electron (never occludes bright core)
        e_halo = create_gimbal_ring(f"{ea_name}_Ring", 0.145, 0.0065, segments=48, mat=ring_mat)
        e_halo.location = (r_track, 0.0, 0.0)
        e_halo.rotation_euler = (math.pi * 0.32, 0.18, 0.0)
        e_halo.parent = orb

    # Thin refractive glass containment shell
    _create_uv_sphere("GlassShell", radius=0.72, segments=64, rings=32, location=(0.0, 0.0, 0.0), mat=mat_glass)

    # Central Fresnel-sculpted twin-proton / twin-neutron Helium-4 core
    core_root = bpy.data.objects.new("CoreRoot", None)
    bpy.context.collection.objects.link(core_root)
    nucleon_offsets = (
        Vector((-0.17, 0.06, 0.02)),
        Vector((0.17, -0.06, 0.04)),
        Vector((0.02, 0.14, -0.14)),
        Vector((-0.02, -0.14, 0.13)),
    )
    for i, off in enumerate(nucleon_offsets):
        n_obj = _create_uv_sphere(
            f"Nucleon_{i}",
            radius=0.20,
            segments=36,
            rings=24,
            location=off,
            mat=mat_nucleon_cyan if i % 2 == 0 else mat_nucleon_iris,
        )
        n_obj.parent = core_root

    # Subtle internal core fill so titanium inner bezels catch sapphire light without blowing out nucleons
    _add_point_light("CoreFill", (0.0, 0.0, 0.0), 38.0, (0.20, 0.72, 1.0), radius=0.18, visible_camera=False)

    # Tight-spread chiaroscuro lighting (visible_camera=False)
    _add_area_light("KeySoft", (6.2, -5.8, 4.6), (0.0, 0.0, 0.0), 310.0, (0.76, 0.90, 1.0), size=2.8, size_y=1.2, visible_camera=False, spread=62)
    _add_area_light("RimCyan", (-6.2, 4.2, 2.6), (0.0, 0.0, 0.0), 460.0, (0.14, 0.78, 1.0), size=3.8, size_y=0.75, visible_camera=False, spread=55)
    _add_area_light("RimViolet", (5.2, 5.2, -0.4), (0.0, 0.0, 0.0), 340.0, (0.56, 0.34, 1.0), size=3.4, size_y=0.75, visible_camera=False, spread=55)
    _add_area_light("WarmUnder", (0.0, -2.4, -2.35), (0.0, 0.0, 0.0), 65.0, (1.0, 0.72, 0.36), size=2.0, size_y=0.9, visible_camera=False, spread=70)

    # 35mm lens at pulled-back distance keeps full gimbal + both electrons inside 16:9 action-safe at qa_frame=110
    cam, _ = common.make_camera(
        "Cam01",
        (0.5, -12.6, 1.85),
        (0.0, 0.0, 0.0),
        lens_mm=35.0,
        fstop=2.8,
    )

    # Deterministic choreography (ElectronA upper-left front, ElectronB lower-right front at f=110)
    for obj, r0, r1 in (
        (g_outer, (0.34, 0.14, 0.0), (0.86, 0.42, 2.25)),
        (g_mid, (0.88, -0.42, 0.18), (-0.42, 1.75, -1.55)),
        (g_inner, (-0.48, 0.62, 0.0), (2.25, -1.35, 1.85)),
        (rib_root, (0.20, -0.15, 0.0), (-1.40, 1.80, 2.10)),
        (e_orb_a, (-0.55, 0.0, 1.87), (-0.55, 0.0, -5.53)),
        (e_orb_b, (0.58, 0.0, -5.10), (0.58, 0.0, 2.40)),
        (core_root, (0.0, 0.0, 0.0), (1.5, 2.2, 3.0)),
    ):
        common.key_linear_or_bezier(obj, "rotation_euler", f0, r0, "LINEAR")
        common.key_linear_or_bezier(obj, "rotation_euler", f1, r1, "LINEAR")

    common.key_linear_or_bezier(cam, "location", f0, (0.5, -12.6, 1.85), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (-0.3, -8.4, 0.9), "BEZIER")


# ---------------------------------------------------------------------------
# Shot 02: 1M Context Lattice Tunnel
# ---------------------------------------------------------------------------

def _create_framed_slab_mesh(
    name: str,
    mat_glass,
    mat_frame,
    mat_edge=None,
) -> bpy.types.Mesh:
    """Create a dark obsidian glass slab with beveled metallic border & optional thin edge trim."""
    bm = bmesh.new()
    # Outer metallic frame box (unit slab)
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.bevel(
        bm,
        geom=list(bm.edges),
        offset=0.035,
        segments=2,
        affect="EDGES",
        clamp_overlap=True,
    )
    # Assign slot 0 (glass) to the broad front/back faces (+Y/-Y) and slot 1 (frame) to perimeter
    for f in bm.faces:
        if abs(f.normal.y) > 0.72:
            f.material_index = 0
        elif mat_edge is not None and abs(f.normal.x) > 0.85:
            f.material_index = 2
        else:
            f.material_index = 1

    # Add crisp protruding metallic border rails along top/bottom (+Z/-Z) and sides (+X/-X)
    rail_defs = (
        ((0.0, 0.0, 0.495), (1.03, 1.18, 0.045)),
        ((0.0, 0.0, -0.495), (1.03, 1.18, 0.045)),
        ((0.495, 0.0, 0.0), (0.045, 1.18, 1.03)),
        ((-0.495, 0.0, 0.0), (0.045, 1.18, 1.03)),
    )
    for pos, scl in rail_defs:
        xf = Matrix.Translation(Vector(pos)) @ Matrix.Diagonal((scl[0], scl[1], scl[2], 1.0))
        res = bmesh.ops.create_cube(bm, size=1.0, matrix=xf)
        verts_set = set(res["verts"])
        for f in bm.faces:
            if all(v in verts_set for v in f.verts):
                if mat_edge is not None and abs(pos[0]) > 0.4 and abs(f.normal.y) > 0.5:
                    f.material_index = 2
                else:
                    f.material_index = 1

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_glass)
    mesh.materials.append(mat_frame)
    if mat_edge is not None:
        mesh.materials.append(mat_edge)
    mesh.polygons.foreach_set("use_smooth", [False] * len(mesh.polygons))
    mesh.update()
    return mesh


def build_shot_02(scene, shot):
    """02 · 1M Context Lattice: Deep midnight sapphire tunnel, obsidian monolith slabs, warm gold accents."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    rng = random.Random(2026)

    common.setup_world(
        scene,
        bg_color=(0.001, 0.003, 0.009),
        strength=0.18,
        volume_density=0.0055,
        volume_anisotropy=0.78,
    )

    mat_slab = common.make_pbr_material(
        "ObsidianGlassSlab",
        (0.018, 0.036, 0.085),
        metallic=0.22,
        roughness=0.10,
        transmission=0.52,
        ior=1.54,
        coat_weight=0.92,
        coat_roughness=0.03,
        noise_scale=18.0,
        bump_strength=0.015,
        roughness_var=0.04,
    )
    mat_frame = common.make_pbr_material(
        "FrameAlloy",
        (0.09, 0.115, 0.165),
        metallic=0.94,
        roughness=0.22,
        noise_scale=36.0,
        bump_strength=0.03,
        roughness_var=0.06,
    )
    mat_cyan = common.make_pbr_material(
        "DataCyan",
        (0.12, 0.80, 1.0),
        emission_color=(0.14, 0.84, 1.0),
        emission_strength=7.5,
    )
    mat_iris = common.make_pbr_material(
        "DataIris",
        (0.48, 0.34, 1.0),
        emission_color=(0.50, 0.36, 1.0),
        emission_strength=6.5,
    )
    mat_gold = common.make_pbr_material(
        "DataGold",
        (1.0, 0.72, 0.22),
        emission_color=(1.0, 0.72, 0.22),
        emission_strength=10.5,
    )
    mat_beacon = _make_fresnel_glow_material(
        "HorizonPortal",
        core_color=(0.01, 0.05, 0.18),
        rim_color=(0.20, 0.86, 1.0),
        core_strength=1.2,
        rim_strength=8.5,
        power=2.4,
    )

    # Three instanced monolith slab variants for rich visual rhythm with minimal memory
    slab_plain = _create_framed_slab_mesh("TokenSlabPlain", mat_slab, mat_frame, mat_edge=None)
    slab_cyan = _create_framed_slab_mesh("TokenSlabCyan", mat_slab, mat_frame, mat_edge=mat_cyan)
    slab_iris = _create_framed_slab_mesh("TokenSlabIris", mat_slab, mat_frame, mat_edge=mat_iris)
    slab_gold = _create_framed_slab_mesh("TokenSlabGold", mat_slab, mat_frame, mat_edge=mat_gold)

    tunnel_len = 110.0
    for z_idx in range(28):
        z = z_idx * 4.0
        for ring_i in range(14):
            a = (ring_i / 14) * math.tau + z_idx * 0.08
            rad = 4.65 + rng.uniform(-0.35, 1.85)
            pick = rng.random()
            if pick < 0.12:
                mesh = slab_gold
            elif pick < 0.36:
                mesh = slab_cyan
            elif pick < 0.56:
                mesh = slab_iris
            else:
                mesh = slab_plain
            obj = bpy.data.objects.new(f"Slab_{z_idx}_{ring_i}", mesh)
            bpy.context.collection.objects.link(obj)
            obj.location = (math.cos(a) * rad, math.sin(a) * rad, z)
            obj.rotation_euler = (0.0, 0.0, a + math.pi * 0.5)
            obj.scale = (rng.uniform(0.68, 1.48), rng.uniform(0.08, 0.20), rng.uniform(1.65, 3.15))

    # Periodic dark architectural ribs framing depth every 16m
    bm_arch = bmesh.new()
    _build_torus_bmesh(bm_arch, major_radius=6.35, minor_radius=0.14, major_segments=64, minor_segments=14)
    arch_mesh = bpy.data.meshes.new("TunnelArchMesh")
    bm_arch.to_mesh(arch_mesh)
    bm_arch.free()
    arch_mesh.materials.append(mat_frame)
    for k in range(7):
        arch = bpy.data.objects.new(f"TunnelArch_{k}", arch_mesh)
        bpy.context.collection.objects.link(arch)
        arch.location = (0.0, 0.0, 8.0 + k * 16.0)
        common.smooth_shade(arch)

    # Longitudinal fiber-optic conduits + racing gold data packets
    bm_pkt = bmesh.new()
    bmesh.ops.create_cube(bm_pkt, size=1.0)
    bmesh.ops.bevel(bm_pkt, geom=list(bm_pkt.edges), offset=0.06, segments=1, affect="EDGES", clamp_overlap=True)
    packet_mesh = bpy.data.meshes.new("PacketMesh")
    bm_pkt.to_mesh(packet_mesh)
    bm_pkt.free()
    packet_mesh.materials.append(mat_gold)

    for i in range(20):
        a = (i / 20) * math.tau
        rad = 3.88 if i % 2 == 0 else 5.42
        c_mat = mat_cyan if i % 3 == 0 else (mat_iris if i % 2 == 0 else mat_frame)
        _create_cylinder(
            f"Conduit_{i}",
            radius=0.024,
            depth=tunnel_len,
            vertices=10,
            location=(math.cos(a) * rad, math.sin(a) * rad, tunnel_len * 0.5),
            mat=c_mat,
            smooth=True,
        )

        pkt = bpy.data.objects.new(f"Packet_{i}", packet_mesh)
        bpy.context.collection.objects.link(pkt)
        pkt.scale = (0.085, 0.085, rng.uniform(2.2, 4.8))
        z_start = rng.uniform(2.0, 35.0)
        z_end = z_start + rng.uniform(55.0, 82.0)
        common.key_linear_or_bezier(pkt, "location", f0, (math.cos(a) * rad, math.sin(a) * rad, z_start), "LINEAR")
        common.key_linear_or_bezier(pkt, "location", f1, (math.cos(a) * rad, math.sin(a) * rad, z_end), "LINEAR")

    # Subtle vanishing Fresnel horizon portal
    _create_uv_sphere(
        "HorizonBeacon",
        radius=2.25,
        segments=36,
        rings=24,
        location=(0.0, 0.0, tunnel_len + 8.0),
        mat=mat_beacon,
    )

    # Restrained chiaroscuro tunnel lights (no washout)
    _add_area_light(
        "BackFlare",
        (0.0, 0.0, tunnel_len + 2.0),
        (0.0, 0.0, 0.0),
        4200.0,
        (0.28, 0.78, 1.0),
        size=7.5,
        size_y=7.5,
        visible_camera=False,
        spread=68,
    )
    _add_area_light(
        "GoldStripRight",
        (4.8, 1.4, 34.0),
        (-1.2, 0.0, 48.0),
        1150.0,
        (1.0, 0.70, 0.26),
        size=5.8,
        size_y=0.65,
        visible_camera=False,
        spread=60,
    )
    _add_area_light(
        "GoldStripLeft",
        (-4.8, -1.6, 58.0),
        (1.2, 0.0, 74.0),
        980.0,
        (1.0, 0.72, 0.28),
        size=5.8,
        size_y=0.65,
        visible_camera=False,
        spread=60,
    )
    _add_area_light(
        "IrisAccentMid",
        (-3.2, 3.8, 22.0),
        (0.5, -0.5, 34.0),
        680.0,
        (0.52, 0.34, 1.0),
        size=4.2,
        size_y=0.8,
        visible_camera=False,
        spread=60,
    )

    cam, tgt = common.make_camera(
        "Cam02",
        (0.0, -0.3, -1.0),
        (0.0, 0.0, 22.0),
        lens_mm=shot["lens_mm"],
        fstop=shot["fstop"],
    )
    common.key_linear_or_bezier(cam, "location", f0, (0.0, -0.3, -1.0), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (0.35, 0.25, 62.0), "BEZIER")
    common.key_linear_or_bezier(tgt, "location", f0, (0.0, 0.0, 22.0), "BEZIER")
    common.key_linear_or_bezier(tgt, "location", f1, (0.0, 0.0, 108.0), "BEZIER")


# ---------------------------------------------------------------------------
# Shot 03: Thinking Resonance
# ---------------------------------------------------------------------------

def build_shot_03(scene, shot):
    """03 · Thinking Resonance: Dichroic bipyramid prism + nested double-icosahedron core + 4 clear rings."""
    f0, f1 = shot["start_frame"], shot["end_frame"]
    common.setup_world(
        scene,
        bg_color=(0.002, 0.004, 0.009),
        strength=0.22,
        volume_density=0.004,
        volume_anisotropy=0.70,
    )

    mat_obsidian = common.make_pbr_material(
        "ObsidianStage",
        (0.010, 0.014, 0.023),
        metallic=0.20,
        roughness=0.075,
        coat_weight=0.95,
        coat_roughness=0.03,
        noise_scale=16.0,
        bump_strength=0.02,
        roughness_var=0.035,
    )
    mat_brushed = common.make_pbr_material(
        "BrushedAlu",
        (0.58, 0.63, 0.72),
        metallic=0.96,
        roughness=0.20,
        noise_scale=64.0,
        bump_strength=0.03,
        roughness_var=0.05,
    )
    mat_dark_metal = common.make_pbr_material(
        "ChronoAnodized",
        (0.06, 0.075, 0.11),
        metallic=0.92,
        roughness=0.26,
        noise_scale=48.0,
        bump_strength=0.025,
    )
    mat_dichroic = _make_dichroic_crystal_material(
        "DichroicPrism",
        base_color=(0.12, 0.24, 0.56),
        edge_color=(0.24, 0.86, 1.0),
        secondary_color=(0.56, 0.34, 1.0),
        ior=1.64,
        edge_emission=3.8,
        roughness=0.025,
    )
    mat_core_outer = _make_fresnel_glow_material(
        "CoreIcoOuter",
        core_color=(0.06, 0.05, 0.28),
        rim_color=(0.24, 0.90, 1.0),
        core_strength=1.2,
        rim_strength=10.5,
        power=2.4,
        roughness=0.08,
        metallic=0.20,
    )
    mat_core_inner = _make_fresnel_glow_material(
        "CoreIcoInner",
        core_color=(0.24, 0.08, 0.42),
        rim_color=(1.0, 0.78, 0.28),
        core_strength=1.5,
        rim_strength=13.0,
        power=2.5,
        roughness=0.08,
        metallic=0.25,
    )
    mat_cyan = common.make_pbr_material(
        "RingCyan",
        (0.14, 0.84, 1.0),
        emission_color=(0.14, 0.84, 1.0),
        emission_strength=7.5,
        roughness=0.14,
    )
    mat_gold = common.make_pbr_material(
        "RingGold",
        (1.0, 0.74, 0.26),
        emission_color=(1.0, 0.74, 0.26),
        emission_strength=9.0,
        roughness=0.14,
    )
    mat_iris = common.make_pbr_material(
        "RingIris",
        (0.50, 0.36, 1.0),
        emission_color=(0.50, 0.36, 1.0),
        emission_strength=6.8,
        roughness=0.14,
    )

    floor_z = -2.55
    create_dark_floor(z=floor_z, mat=mat_obsidian)

    # Stepped luxury chronometer pedestal resting flush on floor_z (-2.55 .. -2.07)
    for idx, (r, h, z, m) in enumerate((
        (2.75, 0.16, -2.47, mat_obsidian),
        (2.18, 0.18, -2.30, mat_brushed),
        (1.62, 0.14, -2.14, mat_dark_metal),
    )):
        _create_cylinder(
            f"Pedestal_{idx}",
            radius=r,
            depth=h,
            vertices=72,
            location=(0.0, 0.0, z),
            mat=m,
            bevel_width=0.022,
            bevel_segments=3,
            smooth=True,
        )

    # Recessed glowing calibration rings inlaid atop pedestal tiers
    inlay_a = create_gimbal_ring("PedestalInlayA", 2.02, 0.014, segments=96, mat=mat_cyan)
    inlay_a.location = (0.0, 0.0, -2.208)
    inlay_b = create_gimbal_ring("PedestalInlayB", 1.46, 0.012, segments=96, mat=mat_gold)
    inlay_b.location = (0.0, 0.0, -2.068)

    # Hero assembly center elevated cleanly above pedestal top (-2.07)
    center_z = 0.25
    prism_root = bpy.data.objects.new("PrismRoot", None)
    bpy.context.collection.objects.link(prism_root)
    prism_root.location = (0.0, 0.0, center_z)

    # Single joined, cleanly beveled hexagonal dichroic bipyramid crystal
    prism = _create_bipyramid_prism_mesh(
        "DichroicPrism",
        sides=6,
        radius=0.98,
        half_height=1.42,
        bevel_width=0.028,
        mat=mat_dichroic,
    )
    prism.parent = prism_root

    # Subtle brushed equatorial collar around the crystal waist (clears beveled facets)
    waist = create_gimbal_ring(
        "PrismWaist",
        1.035,
        0.017,
        segments=6,
        mat=mat_brushed,
        notch_count=6,
        notch_mat=mat_dark_metal,
    )
    waist.parent = prism_root

    # Nested crystalline double-icosahedron inner core (replaces blown-out point light blobs)
    ico_cage = _create_wire_icosahedron(
        "CoreIcoCage",
        radius=0.52,
        strut_radius=0.013,
        subdivisions=1,
        mat=mat_brushed,
    )
    ico_cage.parent = prism_root

    ico_outer = _create_icosphere(
        "CoreIcoOuter",
        radius=0.45,
        subdivisions=1,
        mat=mat_core_outer,
        smooth=False,
        bevel_width=0.016,
    )
    ico_outer.parent = prism_root

    ico_inner = _create_icosphere(
        "CoreIcoInner",
        radius=0.25,
        subdivisions=1,
        mat=mat_core_inner,
        smooth=False,
        bevel_width=0.012,
    )
    ico_inner.rotation_euler = (0.65, 0.42, 0.28)
    ico_inner.parent = prism_root

    # 4 tiered resonance rings hovering cleanly above pedestal & fitting full 16:9 frame
    ring_specs = (
        (1.26, 0.030, mat_cyan, 8, mat_brushed),
        (1.58, 0.032, mat_brushed, 12, mat_dark_metal),
        (1.90, 0.028, mat_gold, 16, mat_brushed),
        (2.22, 0.024, mat_iris, 20, mat_brushed),
    )
    for i, (rad, thick, mat, notches, n_mat) in enumerate(ring_specs):
        r = create_gimbal_ring(
            f"ThinkingRing_{i}",
            rad,
            thick,
            segments=96,
            mat=mat,
            notch_count=notches,
            notch_mat=n_mat,
            collar_count=4 if i in (1, 2) else 0,
            collar_mat=mat_dark_metal,
            accent_mat=mat_gold if i == 2 else mat_cyan,
        )
        r.location = (0.0, 0.0, center_z)

        # Tighten stagger so ALL 4 rings are fully revealed by qa_frame=560
        t_in = f0 + int((f1 - f0) * (i * 0.18))
        if i > 0:
            common.key_linear_or_bezier(r, "scale", f0, (0.01, 0.01, 0.01), "BEZIER")
            common.key_linear_or_bezier(r, "scale", t_in, (0.01, 0.01, 0.01), "BEZIER")
            common.key_linear_or_bezier(r, "scale", min(f1, t_in + 26), (1.0, 1.0, 1.0), "BEZIER")
        else:
            common.key_linear_or_bezier(r, "scale", f0, (1.0, 1.0, 1.0), "BEZIER")

        sign = 1.0 if i % 2 == 0 else -1.0
        common.key_linear_or_bezier(r, "rotation_euler", f0, (0.28 * (i + 1), 0.18 * i, 0.0), "LINEAR")
        common.key_linear_or_bezier(r, "rotation_euler", f1, (0.28 * (i + 1) + 2.1 * sign, 2.5 * (-sign), 3.4 * sign), "LINEAR")

    # Independent counter-rotation on prism & nested double-icosahedron core
    common.key_linear_or_bezier(prism_root, "rotation_euler", f0, (0.0, 0.0, 0.0), "LINEAR")
    common.key_linear_or_bezier(prism_root, "rotation_euler", f1, (0.0, 0.0, 4.2), "LINEAR")
    common.key_linear_or_bezier(ico_outer, "rotation_euler", f0, (0.0, 0.0, 0.0), "LINEAR")
    common.key_linear_or_bezier(ico_outer, "rotation_euler", f1, (2.2, -3.1, -5.0), "LINEAR")
    common.key_linear_or_bezier(ico_inner, "rotation_euler", f0, (0.65, 0.42, 0.28), "LINEAR")
    common.key_linear_or_bezier(ico_inner, "rotation_euler", f1, (-3.4, 2.8, 6.2), "LINEAR")
    common.key_linear_or_bezier(ico_cage, "rotation_euler", f0, (0.0, 0.0, 0.0), "LINEAR")
    common.key_linear_or_bezier(ico_cage, "rotation_euler", f1, (-1.8, 2.4, 3.6), "LINEAR")

    # Restrained core burst point light (65W -> 380W, invisible to camera) — zero headlight blobs
    burst = _add_point_light(
        "CoreBurst",
        (0.0, 0.0, center_z),
        65.0,
        (0.42, 0.88, 1.0),
        radius=0.08,
        visible_camera=False,
    )
    burst.data.keyframe_insert(data_path="energy", frame=f0)
    burst.data.energy = 380.0
    burst.data.keyframe_insert(data_path="energy", frame=f1 - 24)

    # Tight-spread warm gold + cyan rim lights with glossy floor reflection
    _add_area_light("SweepKey", (5.8, -5.0, 4.4), (0.0, 0.0, center_z), 360.0, (0.78, 0.90, 1.0), size=3.2, size_y=0.95, visible_camera=False, spread=58)
    _add_area_light("WarmGoldRim", (-5.8, 3.6, 2.0), (0.0, 0.0, center_z), 480.0, (1.0, 0.72, 0.30), size=4.0, size_y=0.75, visible_camera=False, spread=50)
    _add_area_light("CyanBackRim", (5.0, 4.4, 1.1), (0.0, 0.0, center_z), 420.0, (0.16, 0.84, 1.0), size=3.8, size_y=0.75, visible_camera=False, spread=50)
    _add_area_light("PedestalBounce", (0.0, -3.6, -1.9), (0.0, 0.0, -1.4), 75.0, (0.28, 0.70, 1.0), size=2.4, size_y=0.65, visible_camera=False, spread=68)

    # Pulled-back camera with 32mm lens frames FULL stepped pedestal + all 4 rings cleanly at qa_frame=560
    cam, _ = common.make_camera(
        "Cam03",
        (2.6, -11.4, 2.55),
        (0.0, 0.0, 0.05),
        lens_mm=32.0,
        fstop=shot["fstop"],
    )
    common.key_linear_or_bezier(cam, "location", f0, (2.6, -11.4, 2.55), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (-2.0, -9.2, 1.85), "BEZIER")
