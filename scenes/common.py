"""Version-safe Blender 4.x / 5.x helpers for the Gemini Helium launch film."""
from __future__ import annotations

import math
import bpy
from mathutils import Vector


def reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    return scene


def configure_cycles(
    scene: bpy.types.Scene,
    width: int = 1920,
    height: int = 1080,
    samples: int = 96,
    fps: int = 24,
    use_motion_blur: bool = True,
    exposure: float = -0.3,
) -> dict:
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    scene.render.use_persistent_data = True
    scene.render.use_motion_blur = use_motion_blur
    scene.render.motion_blur_shutter = 0.45

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.volume_bounces = 1
    scene.cycles.transparent_max_bounces = 6
    scene.cycles.sample_clamp_indirect = 8.0

    # Color management: AgX (Blender 4.0+ / 5.x) with Filmic fallback
    scene.display_settings.display_device = "sRGB"
    for vt in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = vt
            break
        except Exception:
            continue
    for look in ("AgX - Medium High Contrast", "AgX - Punchy", "Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except Exception:
            continue
    scene.view_settings.exposure = exposure
    scene.view_settings.gamma = 1.0

    # GPU auto-detection (OptiX -> CUDA -> CPU fallback notice)
    device_info = {"backend": "CPU", "devices": []}
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        chosen = None
        for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
            try:
                prefs.compute_device_type = backend
                prefs.get_devices()
                gpu_devs = [d for d in prefs.devices if d.type == backend]
                if gpu_devs:
                    for d in prefs.devices:
                        d.use = (d.type == backend)
                    chosen = backend
                    device_info = {"backend": backend, "devices": [d.name for d in gpu_devs]}
                    break
            except Exception:
                continue
        if chosen:
            scene.cycles.device = "GPU"
        else:
            scene.cycles.device = "CPU"
    except Exception as exc:
        device_info["error"] = str(exc)
        scene.cycles.device = "CPU"
    return device_info


def set_input(bsdf, names, value):
    for n in names if isinstance(names, (list, tuple)) else (names,):
        sock = bsdf.inputs.get(n)
        if sock is not None:
            sock.default_value = value
            return sock
    return None


def make_pbr_material(
    name: str,
    base_color=(0.5, 0.5, 0.5, 1.0),
    metallic: float = 0.0,
    roughness: float = 0.35,
    emission_color=None,
    emission_strength: float = 0.0,
    transmission: float = 0.0,
    ior: float = 1.48,
    coat_weight: float = 0.0,
    coat_roughness: float = 0.05,
    noise_scale: float = 0.0,
    bump_strength: float = 0.0,
    roughness_var: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    col = (*base_color[:3], 1.0) if len(base_color) == 3 else base_color
    set_input(bsdf, ("Base Color",), col)
    set_input(bsdf, ("Metallic",), metallic)
    set_input(bsdf, ("Roughness",), roughness)
    set_input(bsdf, ("IOR",), ior)
    set_input(bsdf, ("Transmission Weight", "Transmission"), transmission)
    set_input(bsdf, ("Coat Weight", "Clearcoat"), coat_weight)
    set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), coat_roughness)

    if emission_color is not None and emission_strength > 0.0:
        ec = (*emission_color[:3], 1.0) if len(emission_color) == 3 else emission_color
        set_input(bsdf, ("Emission Color", "Emission"), ec)
        set_input(bsdf, ("Emission Strength",), emission_strength)

    if noise_scale > 0.0 and (bump_strength > 0.0 or roughness_var > 0.0):
        tc = nt.nodes.new("ShaderNodeTexCoord")
        tc.location = (-720, -120)
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.location = (-460, -120)
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 8.0
        noise.inputs["Roughness"].default_value = 0.62
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

        if bump_strength > 0.0:
            bump = nt.nodes.new("ShaderNodeBump")
            bump.location = (-80, -240)
            bump.inputs["Strength"].default_value = bump_strength
            bump.inputs["Distance"].default_value = 0.02
            nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        if roughness_var > 0.0:
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.location = (-120, -20)
            mr.inputs["From Min"].default_value = 0.25
            mr.inputs["From Max"].default_value = 0.75
            mr.inputs["To Min"].default_value = max(0.02, roughness - roughness_var)
            mr.inputs["To Max"].default_value = min(0.98, roughness + roughness_var)
            nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
            nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    return mat


def _to_rgba(color):
    return (*color[:3], 1.0) if len(color) == 3 else tuple(color[:4])


def _get_bsdf_socket(bsdf, names):
    for n in names if isinstance(names, (list, tuple)) else (names,):
        sock = bsdf.inputs.get(n)
        if sock is not None:
            return sock
    return None


def _mix_rgba(nt, factor_out, color_a, color_b, location=(0, 0)):
    mix = nt.nodes.new("ShaderNodeMix")
    mix.location = location
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    mix.clamp_factor = True
    fac_sock = next(s for s in mix.inputs if s.name == "Factor" and s.type == "VALUE")
    a_sock = next(s for s in mix.inputs if s.name == "A" and s.type == "RGBA")
    b_sock = next(s for s in mix.inputs if s.name == "B" and s.type == "RGBA")
    res_sock = next(s for s in mix.outputs if s.name == "Result" and s.type == "RGBA")
    a_sock.default_value = _to_rgba(color_a)
    b_sock.default_value = _to_rgba(color_b)
    nt.links.new(factor_out, fac_sock)
    return mix, res_sock


def make_fresnel_glow_material(
    name: str,
    core_color,
    rim_color,
    core_strength: float = 1.5,
    rim_strength: float = 14.0,
    power: float = 2.8,
    roughness: float = 0.12,
    metallic: float = 0.1,
) -> bpy.types.Material:
    """Create a rich Fresnel-rimmed emissive material without flat blown-out cores."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    core_rgba = _to_rgba(core_color)
    rim_rgba = _to_rgba(rim_color)
    set_input(bsdf, ("Base Color",), core_rgba)
    set_input(bsdf, ("Metallic",), metallic)
    set_input(bsdf, ("Roughness",), roughness)

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-680, -40)
    lw.inputs["Blend"].default_value = 0.5

    pow_node = nt.nodes.new("ShaderNodeMath")
    pow_node.location = (-440, -40)
    pow_node.operation = "POWER"
    pow_node.use_clamp = True
    pow_node.inputs[1].default_value = power
    nt.links.new(lw.outputs["Facing"], pow_node.inputs[0])

    _, color_res = _mix_rgba(nt, pow_node.outputs["Value"], core_rgba, rim_rgba, location=(-140, 80))
    em_col_sock = _get_bsdf_socket(bsdf, ("Emission Color", "Emission"))
    if em_col_sock is not None:
        nt.links.new(color_res, em_col_sock)

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-140, -160)
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = core_strength
    mr.inputs["To Max"].default_value = rim_strength
    nt.links.new(pow_node.outputs["Value"], mr.inputs["Value"])
    em_str_sock = _get_bsdf_socket(bsdf, ("Emission Strength",))
    if em_str_sock is not None:
        nt.links.new(mr.outputs["Result"], em_str_sock)

    return mat


def make_dichroic_crystal_material(
    name: str,
    base_color=(0.14, 0.28, 0.58),
    edge_color=(0.25, 0.85, 1.0),
    secondary_color=(0.56, 0.34, 1.0),
    ior: float = 1.62,
    edge_emission: float = 4.5,
    roughness: float = 0.03,
) -> bpy.types.Material:
    """Create a transmissive dichroic crystal shader with iridescent cyan/iris rim glow."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (660, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (280, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    base_rgba = _to_rgba(base_color)
    edge_rgba = _to_rgba(edge_color)
    secondary_rgba = _to_rgba(secondary_color)

    set_input(bsdf, ("Base Color",), base_rgba)
    set_input(bsdf, ("Roughness",), roughness)
    set_input(bsdf, ("IOR",), ior)
    set_input(bsdf, ("Transmission Weight", "Transmission"), 0.92)
    set_input(bsdf, ("Coat Weight", "Clearcoat"), 1.0)
    set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.015)
    set_input(bsdf, ("Coat IOR",), 1.75)

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-740, -60)
    lw.inputs["Blend"].default_value = 0.5

    # Subtle view-angle tint shift in transmissive base color
    base_pow = nt.nodes.new("ShaderNodeMath")
    base_pow.location = (-500, 180)
    base_pow.operation = "POWER"
    base_pow.use_clamp = True
    base_pow.inputs[1].default_value = 1.8
    nt.links.new(lw.outputs["Facing"], base_pow.inputs[0])

    _, base_res = _mix_rgba(nt, base_pow.outputs["Value"], base_rgba, secondary_rgba, location=(-180, 220))
    base_sock = _get_bsdf_socket(bsdf, ("Base Color",))
    if base_sock is not None:
        nt.links.new(base_res, base_sock)

    # Iridescent cyan / iris emission ramp driven by Facing
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-260, -40)
    ramp.color_ramp.interpolation = "EASE"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = base_rgba
    elems[1].position = 0.88
    elems[1].color = edge_rgba
    mid = elems.new(0.55)
    mid.color = secondary_rgba
    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])

    em_col_sock = _get_bsdf_socket(bsdf, ("Emission Color", "Emission"))
    if em_col_sock is not None:
        nt.links.new(ramp.outputs["Color"], em_col_sock)

    rim_pow = nt.nodes.new("ShaderNodeMath")
    rim_pow.location = (-480, -240)
    rim_pow.operation = "POWER"
    rim_pow.use_clamp = True
    rim_pow.inputs[1].default_value = 3.0
    nt.links.new(lw.outputs["Facing"], rim_pow.inputs[0])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-180, -240)
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = 0.05
    mr.inputs["To Max"].default_value = edge_emission
    nt.links.new(rim_pow.outputs["Value"], mr.inputs["Value"])
    em_str_sock = _get_bsdf_socket(bsdf, ("Emission Strength",))
    if em_str_sock is not None:
        nt.links.new(mr.outputs["Result"], em_str_sock)

    return mat


def setup_world(
    scene: bpy.types.Scene,
    bg_color=(0.004, 0.007, 0.014, 1.0),
    strength: float = 0.65,
    volume_density: float = 0.0,
    volume_anisotropy: float = 0.58,
):
    world = bpy.data.worlds.new("HeliumWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (420, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (120, 120)
    bg.inputs["Color"].default_value = (*bg_color[:3], 1.0)
    bg.inputs["Strength"].default_value = strength
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    if volume_density > 0.0:
        vol = nt.nodes.new("ShaderNodeVolumeScatter")
        vol.location = (120, -140)
        vol.inputs["Color"].default_value = (0.55, 0.75, 1.0, 1.0)
        vol.inputs["Density"].default_value = volume_density
        vol.inputs["Anisotropy"].default_value = volume_anisotropy
        nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    return world


def add_area_light(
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
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.energy = energy
    ldata.color = color[:3]
    ldata.shape = shape
    ldata.size = size
    if shape == "RECTANGLE":
        ldata.size_y = size_y
    if spread is not None:
        try:
            ldata.spread = math.radians(spread)
        except Exception:
            pass
    obj = bpy.data.objects.new(name=name, object_data=ldata)
    bpy.context.collection.objects.link(obj)
    obj.location = Vector(location)
    aim_at(obj, Vector(target))
    try:
        obj.visible_camera = visible_camera
    except Exception:
        pass
    return obj


def add_point_light(
    name: str,
    location,
    energy: float,
    color=(1.0, 1.0, 1.0),
    radius: float = 0.15,
    visible_camera: bool = False,
) -> bpy.types.Object:
    ldata = bpy.data.lights.new(name=name, type="POINT")
    ldata.energy = energy
    ldata.color = color[:3]
    ldata.shadow_soft_size = radius
    obj = bpy.data.objects.new(name=name, object_data=ldata)
    bpy.context.collection.objects.link(obj)
    obj.location = Vector(location)
    try:
        obj.visible_camera = visible_camera
    except Exception:
        pass
    return obj


def aim_at(obj: bpy.types.Object, target: Vector):
    direction = target - obj.location
    rot = direction.to_track_quat("-Z", "Y")
    obj.rotation_euler = rot.to_euler()


def make_camera(
    name: str,
    location,
    target,
    lens_mm: float = 50.0,
    fstop: float = 2.4,
    clip_end: float = 500.0,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    t_empty = bpy.data.objects.new(f"{name}_Target", None)
    bpy.context.collection.objects.link(t_empty)
    t_empty.location = Vector(target)

    cdata = bpy.data.cameras.new(name=name)
    cdata.lens = lens_mm
    cdata.sensor_width = 36.0
    cdata.clip_start = 0.05
    cdata.clip_end = clip_end
    cdata.dof.use_dof = True
    cdata.dof.focus_object = t_empty
    cdata.dof.aperture_fstop = fstop

    cam = bpy.data.objects.new(name=name, object_data=cdata)
    bpy.context.collection.objects.link(cam)
    cam.location = Vector(location)

    track = cam.constraints.new(type="TRACK_TO")
    track.target = t_empty
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    bpy.context.scene.camera = cam
    return cam, t_empty


def smooth_shade(obj: bpy.types.Object):
    if obj.type != "MESH" or obj.data is None:
        return
    mesh = obj.data
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def key_linear_or_bezier(obj: bpy.types.Object, data_path: str, frame: int, value, interp: str = "BEZIER"):
    setattr(obj, data_path, value)
    obj.keyframe_insert(data_path=data_path, frame=frame)
    if obj.animation_data and obj.animation_data.action:
        act = obj.animation_data.action
        fcurves = getattr(act, "fcurves", None)
        if fcurves:
            for fc in fcurves:
                if fc.data_path == data_path:
                    for kp in fc.keyframe_points:
                        if int(round(kp.co[0])) == frame:
                            kp.interpolation = interp


def add_compositor_bloom(scene: bpy.types.Scene, glare_threshold: float = 1.6, glare_mix: float = -0.65):
    """Add subtle optical bloom + slight lens vignette; safe across Blender 4.x / 5.x."""
    try:
        scene.use_nodes = True
        nt = getattr(scene, "node_tree", None)
        if nt is None:
            return
        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        rl.location = (-400, 0)
        glare = nt.nodes.new("CompositorNodeGlare")
        glare.location = (-80, 0)
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = glare_threshold
        glare.size = 7
        glare.mix = glare_mix
        comp = nt.nodes.new("CompositorNodeComposite")
        comp.location = (260, 0)
        nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
        nt.links.new(glare.outputs["Image"], comp.inputs["Image"])
    except Exception:
        # Blender 5.x compositor API may differ; silently keep raw AgX render clean.
        pass


def add_bevel(obj: bpy.types.Object, width: float = 0.02, segments: int = 3):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(32.0)
    return mod
