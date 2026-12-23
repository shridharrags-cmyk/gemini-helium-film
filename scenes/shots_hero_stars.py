"""Hero Gemini 4-point star shots (Shot 06: prism_reveal, Shot 07: title_outro).

CRITICAL ORIENTATION FIX (QA v1 -> v2):
The v1 `create_gemini_star_prism` built the star flat in the XY plane (normal +Z),
causing both Shots 06 and 07 to render edge-on like a thin puck/bowtie when viewed
along +Y. Every star and halo mesh here is constructed natively in the XZ plane
(front face normal along -Y, facing the camera directly), with X width == Z height
>> Y thickness.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Vector

import common


# ---------------------------------------------------------------------------
# Pure-Python profile & upright hero mesh builders (XZ plane, facing -Y)
# ---------------------------------------------------------------------------

def gemini_star_profile_xz(
    radius: float,
    segs: int = 128,
    waist_ctrl: float = 0.36,
    tip_flare: float = 0.09,
) -> list[tuple[float, float]]:
    """Return an arc-length-uniform, 4-fold symmetric Gemini star contour in (x, z).

    Uses a symmetric cubic Bezier quadrant (`p0=(1,0) -> p1=(waist_ctrl, tip_flare)
    -> p2=(tip_flare, waist_ctrl) -> p3=(0,1)`) so the 4 cardinal tips stay razor-sharp
    (~17.1 deg included angle, never collapsing into 0-width spikes) with waist r/R ~ 0.415.
    """
    if segs % 4 != 0 or segs < 16:
        raise ValueError(f"segs must be a multiple of 4 and >= 16, got {segs}")

    p0 = (1.0, 0.0)
    p1 = (waist_ctrl, tip_flare)
    p2 = (tip_flare, waist_ctrl)
    p3 = (0.0, 1.0)

    dense_n = 1024
    dense_pts: list[tuple[float, float]] = []
    for i in range(dense_n + 1):
        t = i / dense_n
        mt = 1.0 - t
        x = (
            mt * mt * mt * p0[0]
            + 3.0 * mt * mt * t * p1[0]
            + 3.0 * mt * t * t * p2[0]
            + t * t * t * p3[0]
        )
        z = (
            mt * mt * mt * p0[1]
            + 3.0 * mt * mt * t * p1[1]
            + 3.0 * mt * t * t * p2[1]
            + t * t * t * p3[1]
        )
        dense_pts.append((x * radius, z * radius))

    cum = [0.0]
    for i in range(1, len(dense_pts)):
        dx = dense_pts[i][0] - dense_pts[i - 1][0]
        dz = dense_pts[i][1] - dense_pts[i - 1][1]
        cum.append(cum[-1] + math.hypot(dx, dz))
    total = cum[-1]

    q = segs // 4
    quad: list[tuple[float, float]] = []
    j = 0
    for k in range(q):
        target = (k / q) * total
        while j < dense_n - 1 and cum[j + 1] < target:
            j += 1
        seg_len = cum[j + 1] - cum[j]
        u = 0.0 if seg_len == 0.0 else (target - cum[j]) / seg_len
        x = dense_pts[j][0] + (dense_pts[j + 1][0] - dense_pts[j][0]) * u
        z = dense_pts[j][1] + (dense_pts[j + 1][1] - dense_pts[j][1]) * u
        quad.append((x, z))

    # Mirror into all 4 quadrants in exact CCW order around +Y (tip 0 at +X, q at +Z, 2q at -X, 3q at -Z)
    ring: list[tuple[float, float]] = []
    for x, z in quad:
        ring.append((x, z))
    for i in range(q):
        x, z = (0.0, radius) if i == 0 else quad[q - i]
        ring.append((-x, z))
    for x, z in quad:
        ring.append((-x, -z))
    for i in range(q):
        x, z = (0.0, radius) if i == 0 else quad[q - i]
        ring.append((x, -z))
    return ring


def create_hero_gemini_star(
    name: str,
    radius: float = 1.45,
    apex_depth: float | None = None,
    segs: int = 128,
    mat=None,
    sharp_spines: bool = True,
) -> bpy.types.Object:
    """Create a multi-beveled, diamond-ridged 4-point Gemini star natively in the XZ plane.

    Front crown faces straight toward -Y (camera). Cross-section includes a sharp knife
    girdle, a micro-bevel rim flank, a wide jewel chamfer ribbon, and a sculpted 4-ridge
    diamond crown terminating at front/back apexes `(0, ±apex_depth, 0)`.
    """
    if apex_depth is None:
        apex_depth = radius * 0.23
    profile = gemini_star_profile_xz(radius, segs=segs)
    q = segs // 4

    # Concentric (xy_scale, y_fraction_of_apex) cross-section loops from equator outward -> inward.
    # Baked directly in bmesh for guaranteed quad topology and zero modifier tip collapse.
    levels = [
        (0.865, 0.355),  # Inner chamfer crown break (crisp specular frame)
        (0.915, 0.255),  # Mid jewel chamfer shoulder
        (0.970, 0.125),  # Outer girdle bevel shoulder
        (0.992, 0.055),  # Razor micro-rim flank
    ]

    bm = bmesh.new()

    eq_verts = [bm.verts.new((x, 0.0, z)) for (x, z) in profile]
    front_rings: list[list[bmesh.types.BMVert]] = []
    back_rings: list[list[bmesh.types.BMVert]] = []

    for scale, y_frac in levels:
        yd = apex_depth * y_frac
        # Ordered from equator inward so front_rings[-1] is closest to equator,
        # front_rings[0] is the inner chamfer break connecting to the crown apex.
        front_rings.append([bm.verts.new((x * scale, -yd, z * scale)) for (x, z) in profile])
        back_rings.append([bm.verts.new((x * scale, yd, z * scale)) for (x, z) in profile])

    apex_f = bm.verts.new((0.0, -apex_depth, 0.0))
    apex_b = bm.verts.new((0.0, apex_depth, 0.0))

    # Build continuous quad strips from equator outward/inward on both faces
    front_chain = [eq_verts] + list(reversed(front_rings))
    back_chain = [eq_verts] + list(reversed(back_rings))

    for l_idx in range(len(front_chain) - 1):
        ra = front_chain[l_idx]
        rb = front_chain[l_idx + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))

    for l_idx in range(len(back_chain) - 1):
        ra = back_chain[l_idx]
        rb = back_chain[l_idx + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((ra[ni], ra[i], rb[i], rb[ni]))

    # Sculpted 4-wing diamond crowns connecting inner chamfer loop -> apexes
    inner_f = front_rings[0]
    inner_b = back_rings[0]
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((inner_f[i], inner_f[ni], apex_f))
        bm.faces.new((inner_b[ni], inner_b[i], apex_b))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Mark crisp sculptural creases (4 cardinal spines, inner chamfer break, equator knife edge)
    bm.edges.ensure_lookup_table()
    if sharp_spines:
        sharp_vert_pairs = set()
        for ring_set in (inner_f, inner_b):
            for i in range(segs):
                ni = (i + 1) % segs
                sharp_vert_pairs.add(frozenset((ring_set[i], ring_set[ni])))
        for i in range(segs):
            ni = (i + 1) % segs
            sharp_vert_pairs.add(frozenset((eq_verts[i], eq_verts[ni])))
            if i % q == 0:
                # 4 razor cardinal spine ridges from apex straight to tips
                sharp_vert_pairs.add(frozenset((inner_f[i], apex_f)))
                sharp_vert_pairs.add(frozenset((inner_b[i], apex_b)))
                for l_idx in range(len(front_chain) - 1):
                    sharp_vert_pairs.add(frozenset((front_chain[l_idx][i], front_chain[l_idx + 1][i])))
                    sharp_vert_pairs.add(frozenset((back_chain[l_idx][i], back_chain[l_idx + 1][i])))
        for e in bm.edges:
            if frozenset((e.verts[0], e.verts[1])) in sharp_vert_pairs:
                e.smooth = False

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    common.smooth_shade(obj)

    if sharp_spines:
        split = obj.modifiers.new("CrispFacets", "EDGE_SPLIT")
        split.use_edge_angle = False
        split.use_edge_sharp = True

    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def create_upright_ring(
    name: str,
    major_radius: float,
    minor_radius: float,
    major_segments: int = 128,
    minor_segments: int = 24,
    mat=None,
    tick_count: int = 0,
    tick_mat=None,
) -> bpy.types.Object:
    """Create a precision torus natively standing upright in the XZ plane (facing -Y)."""
    bm = bmesh.new()
    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(major_segments):
        u = (i / major_segments) * math.tau
        cu, su = math.cos(u), math.sin(u)
        loop = []
        for j in range(minor_segments):
            v = (j / minor_segments) * math.tau
            cv, sv = math.cos(v), math.sin(v)
            rr = major_radius + minor_radius * cv
            x = rr * cu
            y = minor_radius * sv
            z = rr * su
            loop.append(bm.verts.new((x, y, z)))
        rings.append(loop)

    for i in range(major_segments):
        ni = (i + 1) % major_segments
        for j in range(minor_segments):
            nj = (j + 1) % minor_segments
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    ring = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(ring)
    common.smooth_shade(ring)
    if mat is not None:
        ring.data.materials.append(mat)

    if tick_count > 0:
        tbm = bmesh.new()
        bmesh.ops.create_cube(tbm, size=1.0)
        tmesh = bpy.data.meshes.new(f"{name}_TickMesh")
        tbm.to_mesh(tmesh)
        tbm.free()
        if tick_mat is not None:
            tmesh.materials.append(tick_mat)
        for i in range(tick_count):
            a = (i / tick_count) * math.tau
            tick = bpy.data.objects.new(f"{name}_Tick_{i}", tmesh)
            bpy.context.collection.objects.link(tick)
            tick.location = (math.cos(a) * major_radius, 0.0, math.sin(a) * major_radius)
            tick.scale = (minor_radius * 2.8, minor_radius * 2.4, minor_radius * 0.95)
            tick.rotation_euler = (0.0, -a, 0.0)
            common.add_bevel(tick, width=0.06, segments=2)
            common.smooth_shade(tick)
            tick.parent = ring

    return ring


def create_obsidian_floor(name: str = "ObsidianMirrorFloor", size: float = 120.0, z: float = -2.1, mat=None):
    """Create a glossy obsidian reflection plane without bpy.ops state dependency."""
    bm = bmesh.new()
    h = size * 0.5
    v0 = bm.verts.new((-h, -h, 0.0))
    v1 = bm.verts.new((h, -h, 0.0))
    v2 = bm.verts.new((h, h, 0.0))
    v3 = bm.verts.new((-h, h, 0.0))
    bm.faces.new((v0, v1, v2, v3))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    fl = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(fl)
    fl.location = (0.0, 0.0, z)
    if mat is not None:
        fl.data.materials.append(mat)
    return fl


def _track_light_to_empty(light_obj: bpy.types.Object, target_empty: bpy.types.Object):
    """Keep a moving studio strip softbox aimed squarely at the hero star on every frame."""
    con = light_obj.constraints.new(type="TRACK_TO")
    con.target = target_empty
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    return con


def _make_dark_brushed_chrome(name: str = "DarkBrushedChrome") -> bpy.types.Material:
    """Luxury dark gunmetal brushed chrome with subtle cyan/iris Fresnel rim sheen."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (380, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    common.set_input(bsdf, ("Base Color",), (0.20, 0.24, 0.32, 1.0))
    common.set_input(bsdf, ("Metallic",), 1.0)
    common.set_input(bsdf, ("Roughness",), 0.14)
    common.set_input(bsdf, ("IOR",), 1.65)
    common.set_input(bsdf, ("Coat Weight", "Clearcoat"), 1.0)
    common.set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.025)
    common.set_input(bsdf, ("Coat Tint",), (0.62, 0.84, 1.0, 1.0))
    common.set_input(bsdf, ("Emission Strength",), 0.90)

    # Fine horizontal brushed metal grain (anisotropic feel without harsh banding)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-860, -180)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-660, -180)
    mapping.inputs["Scale"].default_value = (1.6, 1.6, 22.0)
    nt.links.new(tc.outputs["Object"], mapping.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-440, -180)
    noise.inputs["Scale"].default_value = 26.0
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-160, -90)
    mr.inputs["From Min"].default_value = 0.28
    mr.inputs["From Max"].default_value = 0.72
    mr.inputs["To Min"].default_value = 0.09
    mr.inputs["To Max"].default_value = 0.19
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (-100, -290)
    bump.inputs["Strength"].default_value = 0.025
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Delicate grazing cyan -> iris rim sheen (black on flat front facets, cool whisper on edges)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-440, 190)
    lw.inputs["Blend"].default_value = 0.28
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-120, 210)
    elems = ramp.color_ramp.elements
    elems[0].position = 0.42
    elems[0].color = (0.0, 0.0, 0.0, 1.0)
    elems[1].position = 0.96
    elems[1].color = (0.24, 0.80, 1.0, 1.0)
    mid = ramp.color_ramp.elements.new(0.76)
    mid.color = (0.38, 0.22, 0.78, 1.0)
    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])

    em_sock = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
    if em_sock is not None:
        nt.links.new(ramp.outputs["Color"], em_sock)

    return mat


# ---------------------------------------------------------------------------
# Shot 06 · prism_reveal (f=1105..1296, qa_frame=1210)
# ---------------------------------------------------------------------------

def build_shot_06(scene: bpy.types.Scene, shot: dict):
    """06 · Prism Convergence: Upright dichroic crystal Gemini star over obsidian mirror."""
    f0, f1 = shot["start_frame"], shot["end_frame"]

    common.setup_world(
        scene,
        bg_color=(0.002, 0.004, 0.011),
        strength=0.18,
        volume_density=0.0035,
        volume_anisotropy=0.62,
    )

    mat_obsidian = common.make_pbr_material(
        "ObsidianHeroFloor",
        (0.006, 0.009, 0.016),
        metallic=0.18,
        roughness=0.055,
        coat_weight=1.0,
        coat_roughness=0.02,
        noise_scale=6.0,
        bump_strength=0.006,
        roughness_var=0.015,
    )
    mat_star = common.make_dichroic_crystal_material(
        "GeminiStarDichroic",
        base_color=(0.14, 0.28, 0.58),
        edge_color=(0.25, 0.85, 1.0),
        secondary_color=(0.56, 0.34, 1.0),
        ior=1.62,
        edge_emission=4.5,
        roughness=0.03,
    )
    mat_core = common.make_fresnel_glow_material(
        "GeminiStarCoreHeart",
        core_color=(0.08, 0.22, 0.72),
        rim_color=(0.24, 0.88, 1.0),
        core_strength=0.45,
        rim_strength=4.2,
        power=2.6,
        roughness=0.10,
        metallic=0.05,
    )
    mat_titanium = common.make_pbr_material(
        "OrbitalTitaniumRing",
        (0.42, 0.48, 0.58),
        metallic=0.96,
        roughness=0.15,
        coat_weight=0.8,
        coat_roughness=0.04,
    )
    mat_ring_glow = common.make_fresnel_glow_material(
        "OrbitalGlowAccent",
        core_color=(0.52, 0.32, 1.0),
        rim_color=(0.24, 0.86, 1.0),
        core_strength=2.2,
        rim_strength=7.0,
        power=2.4,
        roughness=0.14,
        metallic=0.2,
    )

    create_obsidian_floor(name="ObsidianFloor06", size=120.0, z=-2.1, mat=mat_obsidian)

    star_pos = (0.0, 0.0, 0.55)
    star = create_hero_gemini_star(
        "GeminiStarHero",
        radius=1.38,
        apex_depth=0.32,
        segs=128,
        mat=mat_star,
        sharp_spines=True,
    )
    star.location = star_pos

    # Nested luminous heart star for deep internal optical refraction inside the sapphire prism
    core = create_hero_gemini_star(
        "GeminiStarCore",
        radius=0.56,
        apex_depth=0.14,
        segs=96,
        mat=mat_core,
        sharp_spines=True,
    )
    core.parent = star
    core.location = (0.0, 0.0, 0.0)

    # Graceful poised yaw sway around upright face-on orientation (never edge-on)
    common.key_linear_or_bezier(star, "rotation_euler", f0, (0.04, -0.05, -0.22), "BEZIER")
    common.key_linear_or_bezier(star, "rotation_euler", f1, (-0.03, 0.04, 0.18), "BEZIER")

    # 2 ultra-slender precision orbital rings BEHIND and around the star (never slicing across face)
    ring_a = create_upright_ring(
        "OrbitTitaniumA",
        major_radius=2.55,
        minor_radius=0.014,
        major_segments=128,
        minor_segments=24,
        mat=mat_titanium,
        tick_count=4,
        tick_mat=mat_titanium,
    )
    ring_a.location = (0.0, 1.05, 0.55)

    ring_b = create_upright_ring(
        "OrbitGlowB",
        major_radius=3.15,
        minor_radius=0.010,
        major_segments=144,
        minor_segments=20,
        mat=mat_ring_glow,
    )
    ring_b.location = (0.0, 1.55, 0.55)

    # Keep tilts gentle in XZ plane so projected radius stays > 1.3x star radius throughout shot
    common.key_linear_or_bezier(ring_a, "rotation_euler", f0, (math.radians(20), math.radians(-16), math.radians(-10)), "BEZIER")
    common.key_linear_or_bezier(ring_a, "rotation_euler", f1, (math.radians(12), math.radians(10), math.radians(38)), "BEZIER")
    common.key_linear_or_bezier(ring_a, "scale", f0, (1.14, 1.14, 1.14), "BEZIER")
    common.key_linear_or_bezier(ring_a, "scale", f1, (0.98, 0.98, 0.98), "BEZIER")

    common.key_linear_or_bezier(ring_b, "rotation_euler", f0, (math.radians(-18), math.radians(20), math.radians(12)), "BEZIER")
    common.key_linear_or_bezier(ring_b, "rotation_euler", f1, (math.radians(-10), math.radians(-12), math.radians(-30)), "BEZIER")
    common.key_linear_or_bezier(ring_b, "scale", f0, (1.18, 1.18, 1.18), "BEZIER")
    common.key_linear_or_bezier(ring_b, "scale", f1, (0.97, 0.97, 0.97), "BEZIER")

    # Sculpted studio softboxes (invisible to camera, narrow spread to keep obsidian void deep)
    common.add_area_light(
        "HeroRimCyanL",
        (-5.2, 2.6, 1.6),
        star_pos,
        energy=680.0,
        color=(0.20, 0.82, 1.0),
        size=1.2,
        size_y=5.2,
        visible_camera=False,
        spread=math.radians(48),
    )
    common.add_area_light(
        "HeroRimVioletR",
        (5.2, 2.8, 1.5),
        star_pos,
        energy=620.0,
        color=(0.56, 0.32, 1.0),
        size=1.2,
        size_y=5.2,
        visible_camera=False,
        spread=math.radians(48),
    )
    common.add_area_light(
        "HeroKeyDiag",
        (3.8, -5.6, 3.2),
        star_pos,
        energy=360.0,
        color=(0.74, 0.90, 1.0),
        size=2.2,
        size_y=4.0,
        visible_camera=False,
        spread=math.radians(42),
    )
    common.add_area_light(
        "HeroZenith",
        (0.0, 1.2, 4.8),
        star_pos,
        energy=280.0,
        color=(0.68, 0.86, 1.0),
        size=3.2,
        size_y=0.5,
        visible_camera=False,
        spread=math.radians(40),
    )
    common.add_area_light(
        "FloorHorizonGraze",
        (0.0, 4.2, -1.2),
        (0.0, -2.0, -2.1),
        energy=190.0,
        color=(0.10, 0.36, 0.95),
        size=5.6,
        size_y=0.7,
        visible_camera=False,
        spread=math.radians(60),
    )

    # Framed with lower third clear for "$1.50 IN · $7.50 OUT" and soft mirror reflection
    cam, _ = common.make_camera(
        "Cam06",
        (0.0, -13.0, 0.25),
        (0.0, 0.0, 0.05),
        lens_mm=shot["lens_mm"],
        fstop=shot["fstop"],
    )
    common.key_linear_or_bezier(cam, "location", f0, (-0.55, -13.8, 0.32), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (0.0, -12.6, 0.20), "BEZIER")


# ---------------------------------------------------------------------------
# Shot 07 · title_outro (f=1297..1440, qa_frame=1375)
# ---------------------------------------------------------------------------

def build_shot_07(scene: bpy.types.Scene, shot: dict):
    """07 · Title Card / Outro: Luxury dark brushed chrome Gemini star & upright precision halo."""
    f0, f1 = shot["start_frame"], shot["end_frame"]

    common.setup_world(
        scene,
        bg_color=(0.001, 0.002, 0.006),
        strength=0.12,
        volume_density=0.002,
        volume_anisotropy=0.60,
    )

    mat_chrome = _make_dark_brushed_chrome("OutroDarkChrome")
    mat_halo = common.make_pbr_material(
        "OutroHaloGlow",
        (0.26, 0.80, 1.0),
        emission_color=(0.26, 0.80, 1.0),
        emission_strength=6.5,
    )

    star_pos = (0.0, 0.0, 0.72)
    star = create_hero_gemini_star(
        "OutroStar",
        radius=1.18,
        apex_depth=0.25,
        segs=128,
        mat=mat_chrome,
        sharp_spines=True,
    )
    star.location = star_pos

    # Subtle poised rotation around upright facing-camera orientation
    common.key_linear_or_bezier(star, "rotation_euler", f0, (0.02, -0.04, -0.18), "BEZIER")
    common.key_linear_or_bezier(star, "rotation_euler", f1, (-0.01, 0.03, 0.14), "BEZIER")

    # Ultra-thin upright precision halo ring standing squarely in the XZ plane behind the star
    halo = create_upright_ring(
        "OutroHalo",
        major_radius=1.46,
        minor_radius=0.008,
        major_segments=160,
        minor_segments=20,
        mat=mat_halo,
    )
    halo.location = (0.0, 0.35, 0.72)
    common.key_linear_or_bezier(halo, "scale", f0, (1.03, 1.03, 1.03), "BEZIER")
    common.key_linear_or_bezier(halo, "scale", f1, (1.00, 1.00, 1.00), "BEZIER")

    # Sweeping cool-cyan & subtle iris-violet studio strip softboxes tracking the star every frame
    light_target = bpy.data.objects.new("OutroLightTarget", None)
    bpy.context.collection.objects.link(light_target)
    light_target.location = Vector(star_pos)

    sweep_cyan = common.add_area_light(
        "SweepCyan",
        (-6.2, -4.6, 1.8),
        star_pos,
        energy=580.0,
        color=(0.42, 0.86, 1.0),
        size=1.1,
        size_y=4.8,
        visible_camera=False,
        spread=math.radians(45),
    )
    _track_light_to_empty(sweep_cyan, light_target)
    common.key_linear_or_bezier(sweep_cyan, "location", f0, (-6.2, -4.6, 1.8), "BEZIER")
    common.key_linear_or_bezier(sweep_cyan, "location", f1, (6.2, -4.6, 1.4), "BEZIER")

    sweep_violet = common.add_area_light(
        "SweepViolet",
        (5.4, -3.2, 2.8),
        star_pos,
        energy=420.0,
        color=(0.56, 0.34, 1.0),
        size=0.9,
        size_y=4.2,
        visible_camera=False,
        spread=math.radians(45),
    )
    _track_light_to_empty(sweep_violet, light_target)
    common.key_linear_or_bezier(sweep_violet, "location", f0, (5.4, -3.2, 2.8), "BEZIER")
    common.key_linear_or_bezier(sweep_violet, "location", f1, (-4.8, -3.6, 0.9), "BEZIER")

    common.add_area_light(
        "OutroRimTop",
        (0.0, 3.6, 3.4),
        star_pos,
        energy=460.0,
        color=(0.72, 0.88, 1.0),
        size=5.2,
        size_y=0.45,
        visible_camera=False,
        spread=math.radians(42),
    )
    common.add_area_light(
        "OutroBounceLow",
        (0.0, -3.4, -2.2),
        star_pos,
        energy=160.0,
        color=(0.14, 0.42, 0.92),
        size=4.0,
        size_y=0.5,
        visible_camera=False,
        spread=math.radians(55),
    )

    # Lower third completely spotless for the "GEMINI HELIUM" title card
    cam, _ = common.make_camera(
        "Cam07",
        (0.0, -13.0, 0.22),
        (0.0, 0.0, 0.08),
        lens_mm=shot["lens_mm"],
        fstop=shot["fstop"],
    )
    common.key_linear_or_bezier(cam, "location", f0, (0.0, -13.4, 0.25), "BEZIER")
    common.key_linear_or_bezier(cam, "location", f1, (0.0, -12.6, 0.19), "BEZIER")
