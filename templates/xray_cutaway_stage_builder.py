#!/usr/bin/env python3
"""Track 2 X-Ray Cutaway Stage Builder for Apple Silicon M4 Pro (Metal).

Configures a Blender 4.2 LTS / 4.3+ Metal scene for Track 2 (`XRAY_CUTAWAY_M4PRO`):
  - Engine: `BLENDER_EEVEE_NEXT` (Metal default, ~15-40 min/ep) or `CYCLES`
    (Metal GPU, 32-64 samples + OpenImageDenoise for overnight runs).
  - 9:16 vertical camera rig (`1080x1920 @ 30fps`, smooth `xray_dolly` rig).
  - Three-point studio lighting rig + dark architectural cyclorama (`#081120`).
  - X-Ray Fresnel glass shell shader (`Mat_XRay_Glass_Fresnel`).
  - Animated Boolean cutaway cutter plane (`XRay_Cutter_Box`, `EXACT` / `FAST`).
  - Emissive `#06B6D4` Cyan flow & `#F97316` Orange force/pressure arrow materials.
  - Metric `.glb` importer (`1m = 1 BU`, `Z-up`) with fail-closed `<= 150,000`
    total scene triangle verification.
  - Level-1 character anchor slot (`none` | `mixamo_lowpoly_mannequin` | `bean_mascot`),
    strictly rejecting facial rigs, lip-sync, hair/cloth sim, and heavy simulations.

All non-`bpy` helpers and `--dry-run` manifest/anchors/contact-sheet generation work
without Blender installed so the module is 100% unit-testable in CI.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
BLUEPRINT_ROOT = SCRIPT_DIR.parent

ALLOWED_M4PRO_ENGINES = ("BLENDER_EEVEE_NEXT", "CYCLES")
ALLOWED_CHARACTER_LEVELS = ("none", "mixamo_lowpoly_mannequin", "bean_mascot")
ALLOWED_CUTAWAY_AXES = ("X", "Y", "Z", "OBLIQUE")
ALLOWED_BOOLEAN_MODES = ("EXACT", "FAST")
FORBIDDEN_SIMULATIONS = (
    "flip_fluids",
    "mantaflow",
    "ocean_sim",
    "vdb_smoke",
    "vdb_fire",
    "rigid_body_fracture",
    "realistic_human_rig",
    "facial_rig",
    "lip_sync",
    "cloth_hair_sim",
)

MAX_SCENE_TRIANGLES = 150_000
MAX_HERO_TRIANGLES = 60_000
MIN_CYCLES_SAMPLES = 32
MAX_CYCLES_SAMPLES = 64
FLOW_CYAN_HEX = "#06B6D4"
FORCE_ORANGE_HEX = "#F97316"
STUDIO_BG_HEX = "#081120"
GLASS_SHELL_HEX = "#38BDF8"


def _load_build_stages_module():
    mod_path = BLUEPRINT_ROOT / "stages" / "build_stages.py"
    spec = importlib.util.spec_from_file_location("build_stages", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load build_stages module from {mod_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hex_to_linear_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert sRGB hex color (#RRGGBB) to linear RGBA floats for Blender shaders."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        raise ValueError(f"Invalid hex color '{hex_color}' (expected #RRGGBB)")
    srgb = [int(cleaned[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def _srgb_to_linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    lin = [_srgb_to_linear(c) for c in srgb]
    return (round(lin[0], 6), round(lin[1], 6), round(lin[2], 6), float(alpha))


def validate_triangle_budget(
    asset_tris: list[dict[str, Any]],
    max_triangles: int = MAX_SCENE_TRIANGLES,
) -> dict[str, Any]:
    """Fail-closed check ensuring hero <= 60k tris and total scene <= min(max_triangles, 150k)."""
    if isinstance(max_triangles, bool) or not isinstance(max_triangles, int) or not (1 <= max_triangles <= MAX_SCENE_TRIANGLES):
        raise ValueError(
            f"max_triangles must be an integer in [1, {MAX_SCENE_TRIANGLES}], got {max_triangles}"
        )
    total = 0
    per_asset: list[dict[str, Any]] = []
    for item in asset_tris:
        name = str(item.get("asset_id") or item.get("name") or "unnamed")
        tris = item.get("tris")
        if isinstance(tris, bool) or not isinstance(tris, int) or tris < 1:
            raise ValueError(f"Asset '{name}' must have positive integer triangle count, got {tris}")
        if item.get("role") == "hero" and tris > MAX_HERO_TRIANGLES:
            raise ValueError(
                f"Hero asset '{name}' has {tris} triangles, exceeding hero cap {MAX_HERO_TRIANGLES}"
            )
        total += tris
        per_asset.append({"name": name, "tris": tris, "role": item.get("role", "prop")})

    if total > max_triangles:
        raise ValueError(
            f"Total scene triangles ({total}) exceeds XRAY_CUTAWAY_M4PRO budget ({max_triangles})"
        )
    return {
        "ok": True,
        "total_triangles": total,
        "max_triangles": max_triangles,
        "headroom_triangles": max_triangles - total,
        "assets": per_asset,
    }


def validate_character_slot(
    character_level: str,
    facial_rig_enabled: bool = False,
    lip_sync_enabled: bool = False,
    hair_cloth_sim_enabled: bool = False,
) -> dict[str, Any]:
    """Enforce Level-1 character lock (none | mixamo_lowpoly_mannequin | bean_mascot)."""
    if character_level not in ALLOWED_CHARACTER_LEVELS:
        raise ValueError(
            f"Forbidden character_level '{character_level}'; allowed: {ALLOWED_CHARACTER_LEVELS}"
        )
    if facial_rig_enabled or lip_sync_enabled or hair_cloth_sim_enabled:
        raise ValueError(
            "Level-1 character lock forbids facial_rig_enabled, lip_sync_enabled, and hair_cloth_sim_enabled"
        )
    return {
        "anchor_empty_name": "Anchor_Level1_Character_Slot",
        "character_level": character_level,
        "scale_m": 1.72 if character_level == "mixamo_lowpoly_mannequin" else (0.95 if character_level == "bean_mascot" else 0.0),
        "facial_rig_enabled": False,
        "lip_sync_enabled": False,
        "hair_cloth_sim_enabled": False,
        "world_offset_m": [0.85, 0.0, 0.0],
    }


def compute_cutaway_sweep_keyframes(
    axis: str,
    sweep_start_sec: float,
    sweep_end_sec: float,
    fps: int = 30,
    span_m: float = 2.4,
) -> dict[str, Any]:
    """Compute start/end frame and world coordinates for the Boolean cutaway cutter box."""
    if axis not in ALLOWED_CUTAWAY_AXES:
        raise ValueError(f"Unsupported cutaway axis '{axis}'; allowed: {ALLOWED_CUTAWAY_AXES}")
    if sweep_end_sec <= sweep_start_sec:
        raise ValueError(
            f"cutaway sweep_end_sec ({sweep_end_sec}) must be > sweep_start_sec ({sweep_start_sec})"
        )
    start_frame = max(0, int(round(sweep_start_sec * fps)))
    end_frame = max(start_frame + 1, int(round(sweep_end_sec * fps)))
    half = round(span_m / 2.0, 3)

    if axis == "X":
        start_loc, end_loc, rot_deg = ([-half, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
    elif axis == "Y":
        start_loc, end_loc, rot_deg = ([0.0, -half, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
    elif axis == "Z":
        start_loc, end_loc, rot_deg = ([0.0, 0.0, half], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
    else:  # OBLIQUE
        start_loc, end_loc, rot_deg = ([-half, -half * 0.5, 0.2], [0.0, 0.0, 0.0], [0.0, 22.5, 30.0])

    return {
        "cutter_object": "XRay_Cutter_Box",
        "axis": axis,
        "start_frame": start_frame,
        "end_frame": end_frame,
        "start_location_m": start_loc,
        "end_location_m": end_loc,
        "rotation_euler_deg": rot_deg,
    }


def build_xray_stage_config(
    spec: dict[str, Any],
    engine_override: str | None = None,
    cycles_samples: int = 48,
) -> dict[str, Any]:
    """Build deterministic Track 2 XRAY_CUTAWAY_M4PRO stage manifest from a director spec."""
    rc = spec.get("render_config") or {}
    spec_engine = str(rc.get("engine", "BLENDER_EEVEE_NEXT_METAL"))
    if engine_override:
        blender_engine = engine_override
    elif spec_engine == "BLENDER_CYCLES_METAL":
        blender_engine = "CYCLES"
    else:
        blender_engine = "BLENDER_EEVEE_NEXT"

    if blender_engine not in ALLOWED_M4PRO_ENGINES:
        raise ValueError(
            f"Unsupported M4 Pro engine '{blender_engine}'; allowed: {ALLOWED_M4PRO_ENGINES}"
        )
    if blender_engine == "CYCLES" and not (MIN_CYCLES_SAMPLES <= cycles_samples <= MAX_CYCLES_SAMPLES):
        raise ValueError(
            f"CYCLES Metal samples must be in [{MIN_CYCLES_SAMPLES}, {MAX_CYCLES_SAMPLES}], got {cycles_samples}"
        )

    forbidden_set = set(FORBIDDEN_SIMULATIONS)
    for sim in rc.get("physics_simulations") or []:
        norm = str(sim).strip().lower().replace("-", "_").replace(" ", "_")
        if norm in forbidden_set:
            raise ValueError(f"Forbidden heavy simulation requested in stage builder: '{sim}'")

    fps = int(rc.get("fps", 30))
    duration_sec = float(spec.get("target_duration_sec", 52.0))
    max_tris = int(rc.get("max_triangles", MAX_SCENE_TRIANGLES))
    asset_refs = rc.get("asset_vault_refs") or []
    tri_budget = validate_triangle_budget(
        [
            {"asset_id": r["asset_id"], "tris": int(r["tris"]), "role": r.get("role", "prop")}
            for r in asset_refs
        ],
        max_triangles=max_tris,
    )

    char_slot = validate_character_slot(
        character_level=str(rc.get("character_level", "none")),
        facial_rig_enabled=bool(rc.get("facial_rig_enabled", False)),
        lip_sync_enabled=bool(rc.get("lip_sync_enabled", False)),
        hair_cloth_sim_enabled=bool(rc.get("hair_cloth_sim_enabled", False)),
    )

    xray = rc.get("xray_cutaway") or {}
    glass = xray.get("glass_shell") or {"enabled": True, "shader": "fresnel_glass", "ior": 1.2, "opacity": 0.22}
    plane = xray.get("cutaway_plane") or {
        "enabled": True,
        "boolean_mode": "EXACT",
        "axis": "X",
        "sweep_start_sec": 6.0,
        "sweep_end_sec": 18.0,
    }
    if plane.get("boolean_mode", "EXACT") not in ALLOWED_BOOLEAN_MODES:
        raise ValueError(f"Unsupported boolean_mode '{plane.get('boolean_mode')}'")

    cutaway_anim = compute_cutaway_sweep_keyframes(
        axis=str(plane.get("axis", "X")),
        sweep_start_sec=float(plane.get("sweep_start_sec", 6.0)),
        sweep_end_sec=float(plane.get("sweep_end_sec", 18.0)),
        fps=fps,
    )
    cutaway_anim["boolean_mode"] = str(plane.get("boolean_mode", "EXACT"))

    flow_hex = str(xray.get("flow_color_hex", FLOW_CYAN_HEX)).upper()
    force_hex = str(xray.get("force_color_hex", FORCE_ORANGE_HEX)).upper()
    if flow_hex != FLOW_CYAN_HEX or force_hex != FORCE_ORANGE_HEX:
        raise ValueError(
            f"Palette lock requires flow={FLOW_CYAN_HEX} and force={FORCE_ORANGE_HEX}, "
            f"got flow={flow_hex}, force={force_hex}"
        )

    total_frames = max(1, int(round(duration_sec * fps)))
    return {
        "schema_version": "1.0.0",
        "spec_id": spec.get("spec_id", "xray_stage_preview"),
        "engine_mode": "XRAY_CUTAWAY_M4PRO",
        "stage": rc.get("stage", "xray_cutaway_studio"),
        "engine": blender_engine,
        "gpu_backend": "METAL",
        "cycles_samples": cycles_samples if blender_engine == "CYCLES" else None,
        "oidn_denoise": blender_engine == "CYCLES",
        "clean_master_zero_text": True,
        "storage_policy": "0pct_vps_cloud_only",
        "aspect_ratio": "9:16",
        "canvas": {"width": 1080, "height": 1920, "fps": fps},
        "chunk": {
            "index": 0,
            "total": 1,
            "frame_start": 0,
            "frame_end": total_frames - 1,
            "total_frames": total_frames,
        },
        "camera_rig": {
            "name": "XRay_Vertical_Camera",
            "target_empty": "XRay_Hero_Target",
            "lens_mm": 40.0,
            "sensor_width_mm": 36.0,
            "location_m": [0.0, -3.2, 1.35],
            "style": rc.get("camera_style", "xray_dolly"),
        },
        "lighting_rig": {
            "background_hex": STUDIO_BG_HEX,
            "lights": [
                {"name": "Key_Soft_Area", "type": "AREA", "energy_w": 320.0, "size_m": 2.2, "location_m": [2.4, -2.2, 2.8]},
                {"name": "Fill_Cool_Area", "type": "AREA", "energy_w": 110.0, "size_m": 3.0, "location_m": [-2.8, -1.8, 1.6]},
                {"name": "Rim_Fresnel_Area", "type": "AREA", "energy_w": 240.0, "size_m": 1.6, "location_m": [0.0, 2.8, 2.4]},
            ],
        },
        "materials": {
            "xray_glass_shell": {
                "name": "Mat_XRay_Glass_Fresnel",
                "shader": glass.get("shader", "fresnel_glass"),
                "ior": float(glass.get("ior", 1.2)),
                "opacity": float(glass.get("opacity", 0.22)),
                "tint_hex": GLASS_SHELL_HEX,
                "tint_linear_rgba": list(hex_to_linear_rgba(GLASS_SHELL_HEX, alpha=float(glass.get("opacity", 0.22)))),
            },
            "flow_arrow_emissive": {
                "name": "Mat_Flow_Cyan_06B6D4",
                "hex": FLOW_CYAN_HEX,
                "linear_rgba": list(hex_to_linear_rgba(FLOW_CYAN_HEX)),
                "emission_strength": 6.5,
            },
            "force_arrow_emissive": {
                "name": "Mat_Force_Orange_F97316",
                "hex": FORCE_ORANGE_HEX,
                "linear_rgba": list(hex_to_linear_rgba(FORCE_ORANGE_HEX)),
                "emission_strength": 7.5,
            },
        },
        "cutaway": cutaway_anim,
        "character_slot": char_slot,
        "triangle_budget": tri_budget,
        "assets": [
            {
                "asset_id": r["asset_id"],
                "filename": r["filename"],
                "license": r["license"],
                "tris": int(r["tris"]),
                "role": r.get("role", "prop"),
                "scale_m_per_bu": 1.0,
                "up_axis": "Z",
            }
            for r in asset_refs
        ],
        "preset": {
            "palette": {
                "background": STUDIO_BG_HEX,
                "terrain_mesh": "#CBD5E1",
                "primary_flow": FLOW_CYAN_HEX,
                "secondary_emphasis": FORCE_ORANGE_HEX,
            }
        },
    }


def _create_emissive_material(bpy_mod: Any, name: str, hex_color: str, strength: float) -> Any:
    mat = bpy_mod.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = hex_to_linear_rgba(hex_color)
    emit.inputs["Strength"].default_value = strength
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    return mat


def _create_xray_glass_material(bpy_mod: Any, cfg: dict[str, Any]) -> Any:
    mat = bpy_mod.data.materials.new(name=cfg["name"])
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    principled = nt.nodes.new("ShaderNodeBsdfPrincipled")
    fresnel = nt.nodes.new("ShaderNodeFresnel")

    fresnel.inputs["IOR"].default_value = float(cfg["ior"])
    rgba = hex_to_linear_rgba(cfg["tint_hex"], alpha=1.0)
    principled.inputs["Base Color"].default_value = rgba
    principled.inputs["Roughness"].default_value = 0.08
    if "Emission Color" in principled.inputs:
        principled.inputs["Emission Color"].default_value = rgba
        principled.inputs["Emission Strength"].default_value = 1.4

    nt.links.new(fresnel.outputs["Fac"], mix.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix.inputs[1])
    nt.links.new(principled.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _count_scene_triangles_bpy(bpy_mod: Any) -> int:
    depsgraph = bpy_mod.context.evaluated_depsgraph_get()
    total = 0
    for obj in bpy_mod.data.objects:
        if obj.type != "MESH" or obj.name == "XRay_Cutter_Box":
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        try:
            mesh.calc_loop_triangles()
            total += len(mesh.loop_triangles)
        finally:
            eval_obj.to_mesh_clear()
    return total


def build_blender_scene(
    stage_cfg: dict[str, Any],
    assets_dir: Path | None = None,
    mode: str = "clean",
    out_video: Path | None = None,
) -> dict[str, Any]:
    """Execute Track 2 XRAY_CUTAWAY_M4PRO scene setup inside Blender (`bpy`) with Apple Metal."""
    try:
        import bpy  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Blender bpy module is not available in this Python runtime; pass --dry-run outside Blender."
        ) from exc

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # Metric scale 1m = 1 BU
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    # Configure Metal render engine
    engine = stage_cfg["engine"]
    scene.render.engine = engine
    if engine == "CYCLES":
        scene.cycles.device = "GPU"
        scene.cycles.samples = int(stage_cfg["cycles_samples"] or 48)
        scene.cycles.use_denoising = True
        if hasattr(scene.cycles, "denoiser"):
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
        prefs = bpy.context.preferences.addons.get("cycles")
        if prefs is not None:
            cprefs = prefs.preferences
            cprefs.compute_device_type = "METAL"
            cprefs.get_devices()
            for dev in cprefs.devices:
                dev.use = dev.type == "METAL"
    else:
        # BLENDER_EEVEE_NEXT on Apple Silicon Metal
        if hasattr(scene, "eevee") and hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True

    scene.render.resolution_x = 360 if mode == "preview" else int(stage_cfg["canvas"]["width"])
    scene.render.resolution_y = 640 if mode == "preview" else int(stage_cfg["canvas"]["height"])
    scene.render.resolution_percentage = 100
    scene.render.fps = int(stage_cfg["canvas"]["fps"])
    scene.frame_start = int(stage_cfg["chunk"]["frame_start"])
    scene.frame_end = int(stage_cfg["chunk"]["frame_end"])
    scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Standard"

    # Studio World Background
    world = bpy.data.worlds.new("XRay_Studio_World")
    scene.world = world
    world.use_nodes = True
    bg_node = world.node_tree.nodes.get("Background")
    if bg_node:
        bg_node.inputs[0].default_value = hex_to_linear_rgba(stage_cfg["lighting_rig"]["background_hex"])
        bg_node.inputs[1].default_value = 0.6

    # Three-point studio area lights
    for lcfg in stage_cfg["lighting_rig"]["lights"]:
        ldata = bpy.data.lights.new(name=lcfg["name"], type=lcfg["type"])
        ldata.energy = float(lcfg["energy_w"])
        ldata.size = float(lcfg["size_m"])
        lobj = bpy.data.objects.new(name=lcfg["name"], object_data=ldata)
        lobj.location = tuple(lcfg["location_m"])
        scene.collection.objects.link(lobj)

    # Hero target & 9:16 vertical camera rig
    target = bpy.data.objects.new(stage_cfg["camera_rig"]["target_empty"], None)
    target.location = (0.0, 0.0, 0.6)
    scene.collection.objects.link(target)

    cam_data = bpy.data.cameras.new(stage_cfg["camera_rig"]["name"])
    cam_data.lens = float(stage_cfg["camera_rig"]["lens_mm"])
    cam_data.sensor_width = float(stage_cfg["camera_rig"]["sensor_width_mm"])
    cam_obj = bpy.data.objects.new(stage_cfg["camera_rig"]["name"], cam_data)
    cam_obj.location = tuple(stage_cfg["camera_rig"]["location_m"])
    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # Core materials: X-Ray glass shell + Cyan flow + Orange force
    mat_glass = _create_xray_glass_material(bpy, stage_cfg["materials"]["xray_glass_shell"])
    _create_emissive_material(
        bpy,
        stage_cfg["materials"]["flow_arrow_emissive"]["name"],
        FLOW_CYAN_HEX,
        float(stage_cfg["materials"]["flow_arrow_emissive"]["emission_strength"]),
    )
    _create_emissive_material(
        bpy,
        stage_cfg["materials"]["force_arrow_emissive"]["name"],
        FORCE_ORANGE_HEX,
        float(stage_cfg["materials"]["force_arrow_emissive"]["emission_strength"]),
    )

    # Animated Boolean cutaway cutter box (wireframe, hidden in render)
    cut_cfg = stage_cfg["cutaway"]
    bpy.ops.mesh.primitive_cube_add(size=2.4, location=tuple(cut_cfg["start_location_m"]))
    cutter = bpy.context.active_object
    cutter.name = cut_cfg["cutter_object"]
    cutter.display_type = "WIRE"
    cutter.hide_render = True
    cutter.rotation_euler = tuple(math.radians(a) for a in cut_cfg["rotation_euler_deg"])
    cutter.keyframe_insert(data_path="location", frame=int(cut_cfg["start_frame"]))
    cutter.location = tuple(cut_cfg["end_location_m"])
    cutter.keyframe_insert(data_path="location", frame=int(cut_cfg["end_frame"]))

    # Level-1 character anchor slot
    char_cfg = stage_cfg["character_slot"]
    char_anchor = bpy.data.objects.new(char_cfg["anchor_empty_name"], None)
    char_anchor.location = tuple(char_cfg["world_offset_m"])
    scene.collection.objects.link(char_anchor)

    # Import .glb assets with metric scale normalization + cutaway modifier binding
    imported_meshes: list[str] = []
    if assets_dir:
        for asset in stage_cfg["assets"]:
            glb_path = assets_dir / asset["filename"]
            if not glb_path.exists():
                raise FileNotFoundError(f"Required .glb asset missing: {glb_path}")
            before = set(bpy.data.objects.keys())
            bpy.ops.import_scene.gltf(filepath=str(glb_path))
            new_objs = [bpy.data.objects[k] for k in bpy.data.objects.keys() if k not in before]
            for obj in new_objs:
                if obj.type == "MESH":
                    imported_meshes.append(obj.name)
                    if asset.get("role") == "hero":
                        bool_mod = obj.modifiers.new(name="XRay_Cutaway_Boolean", type="BOOLEAN")
                        bool_mod.operation = "DIFFERENCE"
                        bool_mod.solver = cut_cfg["boolean_mode"]
                        bool_mod.object = cutter
                        if "shell" in obj.name.lower() or "outer" in obj.name.lower():
                            obj.data.materials.clear()
                            obj.data.materials.append(mat_glass)

    # Fail-closed evaluated scene triangle check (<= 150,000)
    actual_tris = _count_scene_triangles_bpy(bpy)
    max_allowed = int(stage_cfg["triangle_budget"]["max_triangles"])
    if actual_tris > max_allowed:
        raise ValueError(
            f"Evaluated Blender scene triangles ({actual_tris}) exceeds XRAY_CUTAWAY_M4PRO cap ({max_allowed})"
        )

    if out_video is not None and mode == "clean":
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.filepath = str(out_video)

    return {
        "ok": True,
        "engine": engine,
        "evaluated_triangles": actual_tris,
        "max_triangles": max_allowed,
        "imported_meshes": imported_meshes,
    }


def _extract_blender_cli_argv(argv: list[str] | None) -> list[str]:
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw:
        return raw[raw.index("--") + 1 :]
    return raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Track 2 XRAY_CUTAWAY_M4PRO Stage Builder (Apple Silicon Metal)"
    )
    parser.add_argument("--spec", required=True, type=Path, help="Path to director.json")
    parser.add_argument("--assets-dir", required=False, type=Path, default=None)
    parser.add_argument("--engine", default=None, choices=ALLOWED_M4PRO_ENGINES)
    parser.add_argument("--gpu-backend", default="METAL", choices=("METAL",))
    parser.add_argument("--cycles-samples", type=int, default=48)
    parser.add_argument("--mode", default="clean", choices=("preview", "clean"))
    parser.add_argument("--contact-sheet-frames", type=int, default=9)
    parser.add_argument("--out-manifest", required=True, type=Path)
    parser.add_argument("--out-anchors", required=False, type=Path, default=None)
    parser.add_argument("--out-contact-sheet", required=False, type=Path, default=None)
    parser.add_argument("--out-contact-sheet-manifest", required=False, type=Path, default=None)
    parser.add_argument("--out-video", required=False, type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(_extract_blender_cli_argv(argv))

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    stage_cfg = build_xray_stage_config(
        spec=spec,
        engine_override=args.engine,
        cycles_samples=args.cycles_samples,
    )

    args.out_manifest.parent.mkdir(parents=True, exist_ok=True)
    args.out_manifest.write_text(
        json.dumps(stage_cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    stages_mod = _load_build_stages_module()
    anchors: dict[str, Any] | None = None
    if args.out_anchors:
        anchors = stages_mod.build_sample_projected_anchors(
            stage=stage_cfg["stage"],
            aspect_ratio="9:16",
            fps=stage_cfg["canvas"]["fps"],
            spec_id=stage_cfg["spec_id"],
        )
        args.out_anchors.parent.mkdir(parents=True, exist_ok=True)
        args.out_anchors.write_text(
            json.dumps(anchors, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    sheet_meta: dict[str, Any] | None = None
    if args.out_contact_sheet:
        sheet_meta = stages_mod.generate_preview_contact_sheet(
            manifest=stage_cfg,
            anchors=anchors,
            out_png=args.out_contact_sheet,
            out_manifest=args.out_contact_sheet_manifest,
            frame_count=args.contact_sheet_frames,
        )

    bpy_result: dict[str, Any] | None = None
    if not args.dry_run:
        bpy_result = build_blender_scene(
            stage_cfg=stage_cfg,
            assets_dir=args.assets_dir,
            mode=args.mode,
            out_video=args.out_video,
        )

    print(
        json.dumps(
            {
                "ok": True,
                "dry_run": args.dry_run,
                "spec_id": stage_cfg["spec_id"],
                "engine_mode": stage_cfg["engine_mode"],
                "engine": stage_cfg["engine"],
                "gpu_backend": stage_cfg["gpu_backend"],
                "total_triangles": stage_cfg["triangle_budget"]["total_triangles"],
                "out_manifest": str(args.out_manifest),
                "out_anchors": str(args.out_anchors) if args.out_anchors else None,
                "out_contact_sheet": str(args.out_contact_sheet) if args.out_contact_sheet else None,
                "contact_sheet_frames": sheet_meta["frame_count"] if sheet_meta else None,
                "bpy_result": bpy_result,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
