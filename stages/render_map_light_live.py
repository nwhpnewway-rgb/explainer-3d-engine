#!/usr/bin/env python3
"""Live Headless Blender 4.2 LTS MAP_LIGHT Procedural Renderer & Chunk Stitcher.

Supports two live execution modes plus pure-Python plan/validation helpers:
  1. preview : Render 6-9 keyframes at 360p (BLENDER_WORKBENCH or 1-bounce
               BLENDER_CYCLES_CPU_DENOISE) and stitch an annotated contact sheet
               PNG + projected_anchors.json for 01_preview_qa.yml QA inspection.
  2. chunk   : Render exact --start-frame .. --end-frame frames at full canvas
               resolution (1080x1920 @ 30fps default), encode H.264 yuv420p
               0%-audio/0%-text/0%-watermark chunk MP4, and emit projected_anchors.json.
  3. stitch  : Concatenate ordered chunk MP4s via FFmpeg concat demuxer into
               <spec_id>_clean_master_0pct_text.mp4 (H.264 yuv420p, 0% audio,
               0% text, 0% watermark) and merge chunk projected_anchors.json.

Strict Fail-Closed Guardrails:
  - 0% EEVEE / BLENDER_EEVEE / BLENDER_EEVEE_NEXT on CPU
  - MAP_LIGHT max_triangles <= 20,000 (verified both pre-flight and post-mesh build)
  - 0% human character rigs, 0% heavy PBR in MAP_LIGHT
  - 0% baked 3D text objects and 0% watermark overlays in Clean Master pass
  - 0% VPS storage (storage_policy == "0pct_vps_cloud_only")
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

# Support invocation both as a package module and directly via `blender -b -P`
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from build_stages import (  # noqa: E402
    ASPECT_CANVAS,
    CONTACT_SHEET_MAX_FRAMES,
    CONTACT_SHEET_MIN_FRAMES,
    MAP_LIGHT_MAX_CYCLES_BOUNCES,
    MAP_LIGHT_MAX_TRIANGLES,
    PREVIEW_360P_TILE,
    compute_safe_zone,
    project_world_to_2d,
)

LIVE_BLENDER_ENGINES = (
    "BLENDER_WORKBENCH",
    "BLENDER_CYCLES_CPU_DENOISE",
)

DEFAULT_MAP_LIGHT_PALETTE: dict[str, str] = {
    "ocean_deep": "#0A1628",
    "terrain_ridge": "#CBD5E1",
    "primary_flow": "#06B6D4",
    "secondary_emphasis": "#F97316",
    "alert_marker": "#EF4444",
}

FORBIDDEN_HUMAN_RIG_RE = re.compile(
    r"\b(?:human\s*rig|mixamo|rigify|biped\s*rig|realistic\s*human|character\s*rig|metahuman)\b",
    re.IGNORECASE,
)

FORBIDDEN_CLEAN_TEXT_RE = re.compile(
    r"\b(?:bake(?:d)?\s+3d\s+text|3d\s+text\s+overlay|burn(?:ed)?\s+watermark\s+in\s+clean)\b",
    re.IGNORECASE,
)

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def hex_to_linear_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert #RRGGBB sRGB hex color to linear RGBA floats for Blender materials."""
    cleaned = hex_color.strip()
    if not HEX_COLOR_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid hex color '{hex_color}' (expected #RRGGBB)")
    r_s = int(cleaned[1:3], 16) / 255.0
    g_s = int(cleaned[3:5], 16) / 255.0
    b_s = int(cleaned[5:7], 16) / 255.0

    def _srgb_to_lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (_srgb_to_lin(r_s), _srgb_to_lin(g_s), _srgb_to_lin(b_s), float(alpha))


def parse_palette(spec: dict[str, Any]) -> dict[str, str]:
    """Extract and validate hex color palette from director spec with locked defaults."""
    rc = spec.get("render_config") or spec.get("render") or {}
    vp = rc.get("visual_palette") if isinstance(rc.get("visual_palette"), dict) else {}
    palette = dict(DEFAULT_MAP_LIGHT_PALETTE)
    mapping = {
        "ocean_deep": ("ocean_deep", "background"),
        "terrain_ridge": ("terrain_ridge", "terrain_mesh", "landmass"),
        "primary_flow": ("primary_flow", "cyan_primary", "meridian"),
        "secondary_emphasis": ("secondary_emphasis", "orange_accent", "focus_marker"),
        "alert_marker": ("alert_marker",),
    }
    for target_key, aliases in mapping.items():
        for alias in aliases:
            val = vp.get(alias)
            if isinstance(val, str) and HEX_COLOR_RE.fullmatch(val.strip()):
                palette[target_key] = val.strip().upper()
                break
    return palette


def validate_live_render_guardrails(
    spec: dict[str, Any],
    *,
    engine_override: str | None = None,
    max_triangles_override: int | None = None,
    max_bounces_override: int | None = None,
    allow_baked_3d_text: bool = False,
    allow_watermark_in_clean: bool = False,
) -> dict[str, Any]:
    """Fail-closed validation of MAP_LIGHT, 0% EEVEE CPU, 0% text/watermark, 0% human rigs."""
    storage_policy = str(spec.get("storage_policy", "0pct_vps_cloud_only"))
    if storage_policy != "0pct_vps_cloud_only":
        raise ValueError(
            f"storage_policy must be '0pct_vps_cloud_only', got '{storage_policy}'"
        )

    rc = spec.get("render_config") or spec.get("render") or {}
    style = str(spec.get("style", "")).strip()
    engine_mode = str(rc.get("engine_mode") or ("MAP_LIGHT" if style == "MAP_LIGHT" else "STANDARD"))
    stage = str(rc.get("stage", "map_to_3d_geo")).strip()
    engine = str(engine_override or rc.get("engine") or "BLENDER_WORKBENCH").strip()

    if "eevee" in engine.lower() or bool(rc.get("eevee_next_enabled", False)):
        raise ValueError(
            f"Forbidden CPU render engine '{engine}' (0% EEVEE / EEVEE Next on CPU)."
        )
    if engine not in LIVE_BLENDER_ENGINES:
        raise ValueError(
            f"Unsupported live Blender engine '{engine}'; allowed: {LIVE_BLENDER_ENGINES}"
        )

    if allow_baked_3d_text or rc.get("clean_master_zero_text") is False:
        raise ValueError(
            "Clean Master pass forbids baked 3D text overlays (clean_master_zero_text must be true)."
        )
    if allow_watermark_in_clean or rc.get("clean_master_watermark_enabled") is True:
        raise ValueError(
            "Clean Master pass forbids watermarks (0% watermark in 04_RENDERS_CLEAN)."
        )

    is_map_light = engine_mode == "MAP_LIGHT" or style == "MAP_LIGHT"
    raw_max_tris = (
        max_triangles_override
        if max_triangles_override is not None
        else rc.get("max_triangles", MAP_LIGHT_MAX_TRIANGLES)
    )
    if isinstance(raw_max_tris, bool) or not isinstance(raw_max_tris, int):
        raise ValueError(f"max_triangles must be an integer, got {raw_max_tris!r}")
    if is_map_light and not (1 <= raw_max_tris <= MAP_LIGHT_MAX_TRIANGLES):
        raise ValueError(
            f"MAP_LIGHT triangle budget exceeded: max_triangles={raw_max_tris} > {MAP_LIGHT_MAX_TRIANGLES}"
        )

    raw_bounces = (
        max_bounces_override
        if max_bounces_override is not None
        else rc.get("max_bounces", MAP_LIGHT_MAX_CYCLES_BOUNCES)
    )
    if isinstance(raw_bounces, bool) or not isinstance(raw_bounces, int):
        raise ValueError(f"max_bounces must be an integer, got {raw_bounces!r}")
    if engine == "BLENDER_CYCLES_CPU_DENOISE" and not (0 <= raw_bounces <= MAP_LIGHT_MAX_CYCLES_BOUNCES):
        raise ValueError(
            f"BLENDER_CYCLES_CPU_DENOISE max_bounces must be <= {MAP_LIGHT_MAX_CYCLES_BOUNCES}, got {raw_bounces}"
        )

    if is_map_light:
        if stage != "map_to_3d_geo":
            raise ValueError(f"MAP_LIGHT requires stage='map_to_3d_geo', got '{stage}'")
        if bool(rc.get("heavy_pbr_enabled", False)):
            raise ValueError("MAP_LIGHT forbids heavy PBR (heavy_pbr_enabled must be false)")
        if bool(rc.get("human_character_rigs_enabled", False)) or rc.get("zero_human_characters") is False:
            raise ValueError("MAP_LIGHT forbids human character rigs")

    # Inspect act visual directives for forbidden human rigs or baked 3D text in Clean Master
    for act in spec.get("acts") or []:
        act_name = str(act.get("name", "unknown"))
        for field in ("visual_action", "camera_cue"):
            txt = str(act.get(field, ""))
            if is_map_light and FORBIDDEN_HUMAN_RIG_RE.search(txt):
                raise ValueError(
                    f"MAP_LIGHT forbids human character rigs in {act_name}.{field}: '{txt}'"
                )
            if FORBIDDEN_CLEAN_TEXT_RE.search(txt):
                raise ValueError(
                    f"Clean Master forbids baked 3D text/watermark directive in {act_name}.{field}: '{txt}'"
                )

    return {
        "engine_mode": "MAP_LIGHT" if is_map_light else engine_mode,
        "stage": stage,
        "engine": engine,
        "max_triangles": raw_max_tris,
        "max_bounces": raw_bounces if engine == "BLENDER_CYCLES_CPU_DENOISE" else 0,
        "clean_master_zero_text": True,
        "clean_master_zero_watermark": True,
        "storage_policy": storage_policy,
    }


def compute_procedural_mesh_budget(max_triangles: int) -> dict[str, Any]:
    """Compute grid subdivisions so procedural map_to_3d_geo geometry strictly fits <= max_triangles."""
    cap = min(int(max_triangles), MAP_LIGHT_MAX_TRIANGLES)
    # 2 triangles per quad for ocean + 2 islands + meridian curtain + distance arc + 2 beacons
    # Default comfortable MAP_LIGHT counts:
    #   ocean_grid: 36x36 quads = 2592 tris
    #   island_west: 44x44 quads = 3872 tris
    #   island_east: 44x44 quads = 3872 tris
    #   meridian_wall: 24x8 quads = 384 tris
    #   distance_arc: 32 segs x 8 ring = 512 tris
    #   beacon_west + beacon_east: 2 x (24x6x2) = 576 tris
    #   graticule_ribbons: 10 strips x 2 tris = 20 tris
    # Total default = 11,828 tris (well under 20,000, rich 3D silhouette)
    if cap >= 12_000:
        ocean_div, island_div, wall_u, arc_seg = 36, 44, 24, 32
    elif cap >= 6_000:
        ocean_div, island_div, wall_u, arc_seg = 24, 30, 16, 24
    elif cap >= 2_000:
        ocean_div, island_div, wall_u, arc_seg = 14, 18, 12, 16
    else:
        ocean_div, island_div, wall_u, arc_seg = 6, 8, 6, 8

    ocean_tris = ocean_div * ocean_div * 2
    island_west_tris = island_div * island_div * 2
    island_east_tris = island_div * island_div * 2
    meridian_tris = wall_u * 8 * 2
    arc_tris = arc_seg * 8 * 2
    beacons_tris = 2 * 24 * 6 * 2
    graticule_tris = 20
    estimated_total = (
        ocean_tris
        + island_west_tris
        + island_east_tris
        + meridian_tris
        + arc_tris
        + beacons_tris
        + graticule_tris
    )
    if estimated_total > cap:
        raise ValueError(
            f"Computed procedural mesh budget ({estimated_total} tris) exceeds max_triangles ({cap})"
        )
    return {
        "ocean_subdivisions": ocean_div,
        "island_subdivisions": island_div,
        "meridian_segments": wall_u,
        "arc_segments": arc_seg,
        "estimated_triangles": estimated_total,
        "max_triangles": cap,
    }


def parse_director_scene_plan(
    spec: dict[str, Any],
    *,
    engine_override: str | None = None,
    max_triangles_override: int | None = None,
    max_bounces_override: int | None = None,
    fps_override: int | None = None,
    samples: int = 16,
) -> dict[str, Any]:
    """Compile a deterministic, validated MAP_LIGHT 3D scene plan from a director.json spec."""
    policy = validate_live_render_guardrails(
        spec,
        engine_override=engine_override,
        max_triangles_override=max_triangles_override,
        max_bounces_override=max_bounces_override,
    )
    rc = spec.get("render_config") or spec.get("render") or {}
    spec_id = str(spec.get("spec_id") or "map_light_scene").strip()
    aspect_ratio = str(spec.get("aspect") or spec.get("aspect_ratio") or "9:16").strip()
    if aspect_ratio not in ASPECT_CANVAS:
        raise ValueError(f"Unsupported aspect_ratio '{aspect_ratio}'")
    width, height = ASPECT_CANVAS[aspect_ratio]
    fps = int(fps_override or rc.get("fps") or 30)
    acts = spec.get("acts") or []
    max_act_end = max((float(a.get("end_sec", 0.0)) for a in acts), default=0.0)
    duration_sec = float(spec.get("target_duration_sec") or max_act_end or 72.0)
    total_frames = max(1, int(round(duration_sec * fps)))
    palette = parse_palette(spec)
    mesh_budget = compute_procedural_mesh_budget(policy["max_triangles"])

    # Camera keyframes driven by acts (orbit + focus transitions across the strait/terrain)
    preset_poses = [
        {"location": [0.0, -7.2, 5.2], "target": [0.0, 0.0, 0.35], "lens_mm": 38.0},
        {"location": [-2.8, -5.0, 2.3], "target": [0.0, 0.2, 0.55], "lens_mm": 44.0},
        {"location": [0.6, -4.4, 3.6], "target": [0.0, 0.0, 0.95], "lens_mm": 40.0},
        {"location": [3.4, -5.6, 4.8], "target": [0.0, 0.0, 0.45], "lens_mm": 35.0},
        {"location": [0.0, -8.2, 6.2], "target": [0.0, 0.0, 0.20], "lens_mm": 32.0},
    ]
    camera_keyframes: list[dict[str, Any]] = []
    if acts:
        for idx, act in enumerate(acts):
            pose = preset_poses[idx % len(preset_poses)]
            start_frame = max(0, int(round(float(act.get("start_sec", 0.0)) * fps)))
            camera_keyframes.append(
                {
                    "act": str(act.get("name", f"Act_{idx + 1}")),
                    "frame": start_frame,
                    "time_sec": round(float(act.get("start_sec", 0.0)), 3),
                    "location": list(pose["location"]),
                    "target": list(pose["target"]),
                    "lens_mm": float(pose["lens_mm"]),
                }
            )
        end_pose = preset_poses[-1]
        camera_keyframes.append(
            {
                "act": "EndHold",
                "frame": max(0, total_frames - 1),
                "time_sec": round(duration_sec, 3),
                "location": [end_pose["location"][0] + 0.4, end_pose["location"][1] - 0.3, end_pose["location"][2] + 0.3],
                "target": list(end_pose["target"]),
                "lens_mm": float(end_pose["lens_mm"]),
            }
        )
    else:
        camera_keyframes = [
            {"act": "Start", "frame": 0, "time_sec": 0.0, **preset_poses[0]},
            {"act": "End", "frame": max(0, total_frames - 1), "time_sec": round(duration_sec, 3), **preset_poses[-1]},
        ]

    # Collect 3D world anchors from spec hud_callouts (or canonical defaults)
    default_world_positions = [
        ("bering_gap_arc", "focus_distance_arc", [0.0, 0.0, 0.85], palette["secondary_emphasis"], "red_dot_L"),
        ("shore_to_shore_line", "island_west_dem", [-1.35, 0.1, 0.55], palette["primary_flow"], "kpi_bracket"),
        ("date_line_wall", "meridian_light_wall", [0.0, 0.0, 1.25], palette["primary_flow"], "red_dot_L"),
        ("timezone_bridge_arc", "island_east_dem", [1.35, -0.1, 0.55], palette["secondary_emphasis"], "kpi_bracket"),
    ]
    anchors_plan: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    slot = 0
    for act in acts:
        for callout in act.get("hud_callouts") or []:
            aid = str(callout.get("anchor_id") or "").strip()
            if not aid or aid in seen_ids:
                continue
            seen_ids.add(aid)
            _def_id, obj_name, wpos, def_color, style_kind = default_world_positions[
                slot % len(default_world_positions)
            ]
            slot += 1
            label = callout.get("label") if isinstance(callout.get("label"), dict) else {"vi": aid, "en": aid}
            anchors_plan.append(
                {
                    "anchor_id": aid,
                    "object_3d": obj_name,
                    "world_xyz": list(wpos),
                    "callout_label": {
                        "vi": str(label.get("vi", aid)),
                        "en": str(label.get("en", aid)),
                    },
                    "color": str(callout.get("color") or def_color),
                    "leader_style": style_kind,
                }
            )
    if not anchors_plan:
        for aid, obj_name, wpos, color, style_kind in default_world_positions[:2]:
            anchors_plan.append(
                {
                    "anchor_id": aid,
                    "object_3d": obj_name,
                    "world_xyz": list(wpos),
                    "callout_label": {"vi": f"Điểm neo {aid}", "en": f"Anchor {aid}"},
                    "color": color,
                    "leader_style": style_kind,
                }
            )

    return {
        "schema_version": "1.0.0",
        "spec_id": spec_id,
        "aspect_ratio": aspect_ratio,
        "canvas": {"width": width, "height": height, "fps": fps},
        "duration_sec": duration_sec,
        "total_frames": total_frames,
        "samples": max(1, int(samples)),
        **policy,
        "palette": palette,
        "mesh_budget": mesh_budget,
        "camera_keyframes": camera_keyframes,
        "anchors": anchors_plan,
        "safe_zone": compute_safe_zone(width, height),
    }


def compute_preview_frame_indices(total_frames: int, frame_count: int) -> list[int]:
    """Return evenly spaced frame indices across [0, total_frames - 1] for 6-9 frame contact sheet."""
    if not (CONTACT_SHEET_MIN_FRAMES <= frame_count <= CONTACT_SHEET_MAX_FRAMES):
        raise ValueError(
            f"contact_sheet frame_count must be between {CONTACT_SHEET_MIN_FRAMES} and "
            f"{CONTACT_SHEET_MAX_FRAMES}, got {frame_count}"
        )
    max_frame = max(0, int(total_frames) - 1)
    if frame_count == 1:
        return [0]
    return [
        min(max_frame, int(round((idx / float(frame_count - 1)) * max_frame)))
        for idx in range(frame_count)
    ]


def build_blender_command(
    *,
    blender_bin: str,
    script_path: Path,
    engine: str,
    script_args: list[str],
    use_xvfb: bool | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Construct headless Blender 4.2 LTS CLI command + env (xvfb-run + LIBGL_ALWAYS_SOFTWARE for Workbench)."""
    if "eevee" in engine.lower():
        raise ValueError(f"Forbidden CPU render engine '{engine}' (0% EEVEE on CPU).")
    if engine not in LIVE_BLENDER_ENGINES:
        raise ValueError(f"Unsupported live Blender engine '{engine}'")

    env = dict(os.environ)
    cmd: list[str] = []
    need_xvfb = (
        use_xvfb
        if use_xvfb is not None
        else (engine == "BLENDER_WORKBENCH" and sys.platform.startswith("linux"))
    )
    if engine == "BLENDER_WORKBENCH":
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    if need_xvfb:
        cmd.extend(["xvfb-run", "-a"])
    cmd.extend([blender_bin, "-b", "--factory-startup", "-P", str(script_path), "--", *script_args])
    return cmd, env


def _build_projected_anchors_payload(
    scene_plan: dict[str, Any],
    projected_keyframes_by_anchor: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    width = int(scene_plan["canvas"]["width"])
    height = int(scene_plan["canvas"]["height"])
    fps = int(scene_plan["canvas"]["fps"])
    sz = scene_plan["safe_zone"]

    anchors_out = []
    for idx, anchor in enumerate(scene_plan["anchors"]):
        aid = anchor["anchor_id"]
        kfs = projected_keyframes_by_anchor.get(aid) or []
        if not kfs:
            # Deterministic fallback projection if no keyframes supplied
            cam = tuple(scene_plan["camera_keyframes"][0]["location"])
            wpos = tuple(anchor["world_xyz"])
            sx, ndc, depth = project_world_to_2d(wpos, cam, width, height)
            box_w, box_h = 260, 72
            box_x = max(sz["left_px"], min(sz["right_px"] - box_w, round(sx[0] - box_w / 2)))
            base_y = sz["top_px"] + 40 + idx * 140
            box_y = max(sz["top_px"], min(sz["bottom_px"] - box_h - 140, base_y))
            kfs = [
                {
                    "frame": 0,
                    "time_sec": 0.0,
                    "visible": True,
                    "screen_xy": [round(box_x + box_w / 2, 1), round(box_y + box_h / 2, 1)],
                    "ndc_xy": ndc,
                    "depth_m": depth,
                    "bbox_px": {"x": box_x, "y": box_y, "width": box_w, "height": box_h},
                }
            ]
        anchors_out.append(
            {
                "anchor_id": aid,
                "object_3d": anchor["object_3d"],
                "callout_label": anchor["callout_label"],
                "color": anchor["color"],
                "leader_style": anchor["leader_style"],
                "keyframes": kfs,
            }
        )

    sub_box_w = min(760, sz["right_px"] - sz["left_px"] - 20)
    sub_box_x = sz["left_px"] + 10
    sub_box_y = sz["bottom_px"] - 110
    return {
        "schema_version": "1.0.0",
        "spec_id": scene_plan["spec_id"],
        "clean_master_zero_text": True,
        "aspect_ratio": scene_plan["aspect_ratio"],
        "canvas": {"width": width, "height": height, "fps": fps},
        "safe_zone": sz,
        "anchors": anchors_out,
        "subtitle_track": {
            "vi": [
                {
                    "segment_id": "seg_001",
                    "start_sec": 0.0,
                    "end_sec": 3.0,
                    "bbox_px": {"x": sub_box_x, "y": sub_box_y, "width": sub_box_w, "height": 90},
                    "text": "Khởi tạo sân khấu map_to_3d_geo",
                    "words": [
                        {"word": "Khởi", "start_sec": 0.0, "end_sec": 0.7, "highlight": False},
                        {"word": "tạo", "start_sec": 0.7, "end_sec": 1.4, "highlight": False},
                        {"word": "sân", "start_sec": 1.4, "end_sec": 2.2, "highlight": True},
                        {"word": "khấu", "start_sec": 2.2, "end_sec": 3.0, "highlight": False},
                    ],
                }
            ],
            "en": [
                {
                    "segment_id": "seg_001",
                    "start_sec": 0.0,
                    "end_sec": 3.0,
                    "bbox_px": {"x": sub_box_x, "y": sub_box_y, "width": sub_box_w, "height": 90},
                    "text": "Initialize map_to_3d_geo stage",
                    "words": [
                        {"word": "Initialize", "start_sec": 0.0, "end_sec": 1.0, "highlight": False},
                        {"word": "map_to_3d_geo", "start_sec": 1.0, "end_sec": 2.0, "highlight": True},
                        {"word": "stage", "start_sec": 2.0, "end_sec": 3.0, "highlight": False},
                    ],
                }
            ],
        },
    }


def _create_blender_scene(scene_plan: dict[str, Any]):
    """Build procedural MAP_LIGHT 3D scene in Blender 4.2 LTS (0% text, 0% watermark, <=20k tris)."""
    import bmesh  # type: ignore
    import bpy  # type: ignore
    from mathutils import Vector  # type: ignore

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    collection = scene.collection
    palette = scene_plan["palette"]
    budget = scene_plan["mesh_budget"]

    def _make_material(name: str, hex_col: str, emission_strength: float = 0.0, roughness: float = 0.65):
        mat = bpy.data.materials.new(name=name)
        rgba = hex_to_linear_rgba(hex_col, 1.0)
        mat.diffuse_color = rgba
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out_node = nodes.new(type="ShaderNodeOutputMaterial")
        if emission_strength > 0.0:
            emit = nodes.new(type="ShaderNodeEmission")
            emit.inputs["Color"].default_value = rgba
            emit.inputs["Strength"].default_value = emission_strength
            links.new(emit.outputs["Emission"], out_node.inputs["Surface"])
        else:
            bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
            bsdf.inputs["Base Color"].default_value = rgba
            bsdf.inputs["Roughness"].default_value = roughness
            links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])
        return mat

    mat_ocean = _make_material("MatOceanDeep", palette["ocean_deep"], emission_strength=0.0, roughness=0.55)
    mat_terrain = _make_material("MatTerrainLandmass", palette["terrain_ridge"], emission_strength=0.0, roughness=0.75)
    mat_cyan = _make_material("MatMeridianCyan", palette["primary_flow"], emission_strength=2.4)
    mat_orange = _make_material("MatFocusOrange", palette["secondary_emphasis"], emission_strength=2.8)

    # World background color (#0A1628)
    world = bpy.data.worlds.new("MapLightWorld")
    scene.world = world
    ocean_rgba = hex_to_linear_rgba(palette["ocean_deep"], 1.0)
    world.color = ocean_rgba[:3]
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = ocean_rgba
        bg.inputs["Strength"].default_value = 0.65

    def _add_mesh_object(name: str, bm, material):
        mesh = bpy.data.meshes.new(name)
        bm.normal_update()
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        obj.data.materials.append(material)
        return obj

    # 1. Ocean bathymetry backdrop grid
    bm_ocean = bmesh.new()
    bmesh.ops.create_grid(
        bm_ocean,
        x_segments=budget["ocean_subdivisions"],
        y_segments=budget["ocean_subdivisions"],
        size=7.0,
    )
    for v in bm_ocean.verts:
        trough = -0.18 * math.exp(-((v.co.x / 0.9) ** 2))
        ripple = 0.025 * math.sin(v.co.x * 1.6) * math.cos(v.co.y * 1.4)
        v.co.z = trough + ripple
    _add_mesh_object("ocean_bathymetry_basin", bm_ocean, mat_ocean)

    # 2. Two sculpted procedural DEM islands/landmasses (#CBD5E1)
    def _build_island(name: str, cx: float, cy: float, rx: float, ry: float, peak_h: float, seed: float):
        bm = bmesh.new()
        div = budget["island_subdivisions"]
        bmesh.ops.create_grid(bm, x_segments=div, y_segments=div, size=1.0)
        for v in bm.verts:
            nx = v.co.x
            ny = v.co.y
            dist = math.sqrt((nx / 0.92) ** 2 + (ny / 0.96) ** 2)
            mask = max(0.0, 1.0 - dist * dist)
            ridge = 0.55 + 0.30 * math.sin(nx * 4.5 + seed) * math.cos(ny * 3.8 - seed)
            detail = 0.15 * math.cos((nx + ny) * 9.0 + seed)
            v.co.x = cx + nx * rx
            v.co.y = cy + ny * ry
            v.co.z = -0.04 + peak_h * (mask ** 1.35) * max(0.25, ridge + detail)
        return _add_mesh_object(name, bm, mat_terrain)

    _build_island("island_west_dem", cx=-1.45, cy=0.12, rx=1.15, ry=1.55, peak_h=0.92, seed=0.7)
    _build_island("island_east_dem", cx=1.32, cy=-0.10, rx=0.88, ry=1.18, peak_h=0.74, seed=2.1)

    # 3. Glowing meridian / International Date Line boundary curtain (#06B6D4)
    bm_wall = bmesh.new()
    segs = budget["meridian_segments"]
    z_steps = 8
    verts_grid = []
    for iz in range(z_steps + 1):
        row = []
        z = 0.02 + (iz / float(z_steps)) * 1.45
        for iu in range(segs + 1):
            t = (iu / float(segs)) * 2.0 - 1.0
            y = t * 4.2
            x = 0.12 * math.sin(t * math.pi * 0.85)
            row.append(bm_wall.verts.new((x, y, z)))
        verts_grid.append(row)
    for iz in range(z_steps):
        for iu in range(segs):
            bm_wall.faces.new(
                (
                    verts_grid[iz][iu],
                    verts_grid[iz][iu + 1],
                    verts_grid[iz + 1][iu + 1],
                    verts_grid[iz + 1][iu],
                )
            )
    _add_mesh_object("meridian_light_wall", bm_wall, mat_cyan)

    # 4. Graticule coordinate ribbons (#06B6D4)
    bm_grat = bmesh.new()
    for offset in (-3.0, -1.5, 0.0, 1.5, 3.0):
        # Latitude bar
        v0 = bm_grat.verts.new((-5.5, offset - 0.015, 0.03))
        v1 = bm_grat.verts.new((5.5, offset - 0.015, 0.03))
        v2 = bm_grat.verts.new((5.5, offset + 0.015, 0.03))
        v3 = bm_grat.verts.new((-5.5, offset + 0.015, 0.03))
        bm_grat.faces.new((v0, v1, v2, v3))
        # Longitude bar
        u0 = bm_grat.verts.new((offset - 0.015, -5.5, 0.03))
        u1 = bm_grat.verts.new((offset + 0.015, -5.5, 0.03))
        u2 = bm_grat.verts.new((offset + 0.015, 5.5, 0.03))
        u3 = bm_grat.verts.new((offset - 0.015, 5.5, 0.03))
        bm_grat.faces.new((u0, u1, u2, u3))
    _add_mesh_object("geo_graticule_grid", bm_grat, mat_cyan)

    # 5. Focus distance arc bridging the two landmasses (#F97316)
    bm_arc = bmesh.new()
    arc_segs = budget["arc_segments"]
    ring_n = 8
    tube_r = 0.045
    rings = []
    for i in range(arc_segs + 1):
        t = i / float(arc_segs)
        px = -1.25 + 2.45 * t
        py = 0.08 * math.sin(t * math.pi)
        pz = 0.42 + 0.85 * math.sin(t * math.pi)
        center = Vector((px, py, pz))
        ring = []
        for j in range(ring_n):
            ang = (2.0 * math.pi * j) / float(ring_n)
            ring.append(
                bm_arc.verts.new((center.x, center.y + tube_r * math.cos(ang), center.z + tube_r * math.sin(ang)))
            )
        rings.append(ring)
    for i in range(arc_segs):
        for j in range(ring_n):
            jn = (j + 1) % ring_n
            bm_arc.faces.new((rings[i][j], rings[i + 1][j], rings[i + 1][jn], rings[i][jn]))
    _add_mesh_object("focus_distance_arc", bm_arc, mat_orange)

    # 6. Twin focus beacon markers (#F97316)
    def _build_beacon(name: str, cx: float, cy: float, cz: float):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.14)
        for v in bm.verts:
            v.co.x += cx
            v.co.y += cy
            v.co.z += cz
        return _add_mesh_object(name, bm, mat_orange)

    _build_beacon("focus_beacon_west", -1.25, 0.05, 0.48)
    _build_beacon("focus_beacon_east", 1.20, -0.05, 0.44)

    # Verify post-build invariants: 0 FONT text objects and total triangles <= max_triangles
    total_tris = 0
    for obj in scene.objects:
        if obj.type == "FONT":
            raise RuntimeError("Clean Master invariant violated: FONT object detected in 3D scene")
        if obj.type == "MESH":
            obj.data.calc_loop_triangles()
            total_tris += len(obj.data.loop_triangles)
    if total_tris > int(scene_plan["max_triangles"]):
        raise RuntimeError(
            f"MAP_LIGHT triangle budget exceeded after mesh build: {total_tris} > {scene_plan['max_triangles']}"
        )

    # 7. Lightweight lighting rig (for Cycles 1-bounce CPU)
    sun_data = bpy.data.lights.new(name="KeySun", type="SUN")
    sun_data.energy = 2.8
    sun_obj = bpy.data.objects.new(name="KeySun", object_data=sun_data)
    sun_obj.rotation_euler = (math.radians(48.0), math.radians(-18.0), math.radians(32.0))
    collection.objects.link(sun_obj)

    fill_data = bpy.data.lights.new(name="RimArea", type="AREA")
    fill_data.energy = 140.0
    fill_data.color = hex_to_linear_rgba(palette["primary_flow"], 1.0)[:3]
    fill_data.size = 4.0
    fill_obj = bpy.data.objects.new(name="RimArea", object_data=fill_data)
    fill_obj.location = (0.0, 4.5, 4.2)
    fill_obj.rotation_euler = (math.radians(-42.0), 0.0, math.radians(180.0))
    collection.objects.link(fill_obj)

    # 8. Animated Camera + Target Empty
    target_empty = bpy.data.objects.new("CameraTarget", None)
    collection.objects.link(target_empty)

    cam_data = bpy.data.cameras.new("MainCamera")
    cam_data.clip_start = 0.1
    cam_data.clip_end = 120.0
    cam_obj = bpy.data.objects.new("MainCamera", cam_data)
    collection.objects.link(cam_obj)
    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target_empty
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam_obj

    for kf in scene_plan["camera_keyframes"]:
        fnum = int(kf["frame"])
        cam_obj.location = tuple(kf["location"])
        cam_obj.keyframe_insert(data_path="location", frame=fnum)
        cam_data.lens = float(kf["lens_mm"])
        cam_data.keyframe_insert(data_path="lens", frame=fnum)
        target_empty.location = tuple(kf["target"])
        target_empty.keyframe_insert(data_path="location", frame=fnum)

    # 9. Anchor Empties for 3D->2D projection
    anchor_empties: dict[str, Any] = {}
    for anchor in scene_plan["anchors"]:
        emp = bpy.data.objects.new(f"Anchor_{anchor['anchor_id']}", None)
        emp.location = tuple(anchor["world_xyz"])
        collection.objects.link(emp)
        anchor_empties[anchor["anchor_id"]] = emp

    # 10. Configure Render Engine (0% EEVEE)
    engine = scene_plan["engine"]
    if engine == "BLENDER_WORKBENCH":
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "MATERIAL"
        scene.display.shading.show_specular_highlight = True
        scene.display.shading.show_cavity = True
    elif engine == "BLENDER_CYCLES_CPU_DENOISE":
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = int(scene_plan["samples"])
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.use_denoising = True
        if hasattr(scene.cycles, "denoiser"):
            try:
                scene.cycles.denoiser = "OPENIMAGEDENOISE"
            except Exception:
                pass
        bounces = min(MAP_LIGHT_MAX_CYCLES_BOUNCES, int(scene_plan["max_bounces"]))
        scene.cycles.max_bounces = bounces
        scene.cycles.diffuse_bounces = bounces
        scene.cycles.glossy_bounces = 0
        scene.cycles.transmission_bounces = 0
        scene.cycles.volume_bounces = 0
        scene.cycles.transparent_max_bounces = 2
    else:
        raise ValueError(f"Unsupported live Blender engine '{engine}'")

    scene.render.fps = int(scene_plan["canvas"]["fps"])
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.frame_start = 0
    scene.frame_end = max(0, int(scene_plan["total_frames"]) - 1)
    return scene, cam_obj, anchor_empties, total_tris


def _project_blender_anchors_at_frames(
    scene,
    cam_obj,
    anchor_empties: dict[str, Any],
    scene_plan: dict[str, Any],
    sample_frames: list[int],
) -> dict[str, list[dict[str, Any]]]:
    """Project 3D anchor empties through Blender's active camera onto normalized 2D coordinates."""
    from bpy_extras.object_utils import world_to_camera_view  # type: ignore

    width = int(scene_plan["canvas"]["width"])
    height = int(scene_plan["canvas"]["height"])
    fps = max(1, int(scene_plan["canvas"]["fps"]))
    sz = scene_plan["safe_zone"]
    result: dict[str, list[dict[str, Any]]] = {a["anchor_id"]: [] for a in scene_plan["anchors"]}

    for fnum in sample_frames:
        scene.frame_set(int(fnum))
        for idx, anchor in enumerate(scene_plan["anchors"]):
            aid = anchor["anchor_id"]
            emp = anchor_empties[aid]
            co_2d = world_to_camera_view(scene, cam_obj, emp.matrix_world.translation)
            ndc_x = max(0.05, min(0.95, float(co_2d.x)))
            # Blender world_to_camera_view has Y=0 at bottom, Y=1 at top -> flip to top-down screen coords
            ndc_y = max(0.05, min(0.95, 1.0 - float(co_2d.y)))
            depth_m = round(max(0.1, float(co_2d.z)), 3)
            visible = bool(co_2d.z > 0.0 and 0.0 <= co_2d.x <= 1.0 and 0.0 <= co_2d.y <= 1.0)

            box_w, box_h = 260, 72
            raw_x = int(round(ndc_x * width - box_w / 2.0))
            raw_y = int(round(ndc_y * height - box_h / 2.0))
            box_x = max(sz["left_px"], min(sz["right_px"] - box_w, raw_x))
            box_y = max(
                sz["top_px"],
                min(sz["bottom_px"] - box_h - 140, max(sz["top_px"] + idx * 96, raw_y)),
            )
            result[aid].append(
                {
                    "frame": int(fnum),
                    "time_sec": round(fnum / float(fps), 3),
                    "visible": visible,
                    "screen_xy": [round(box_x + box_w / 2.0, 1), round(box_y + box_h / 2.0, 1)],
                    "ndc_xy": [round(ndc_x, 4), round(ndc_y, 4)],
                    "depth_m": depth_m,
                    "bbox_px": {"x": box_x, "y": box_y, "width": box_w, "height": box_h},
                }
            )
    return result


def stitch_contact_sheet_from_frames(
    frame_paths: list[Path],
    frame_indices: list[int],
    scene_plan: dict[str, Any],
    out_png: Path,
    out_manifest: Path | None = None,
) -> dict[str, Any]:
    """Stitch 6-9 rendered 360p PNG keyframes into a 3-column contact sheet PNG."""
    frame_count = len(frame_paths)
    if not (CONTACT_SHEET_MIN_FRAMES <= frame_count <= CONTACT_SHEET_MAX_FRAMES):
        raise ValueError(
            f"Contact sheet requires {CONTACT_SHEET_MIN_FRAMES}-{CONTACT_SHEET_MAX_FRAMES} frames, got {frame_count}"
        )
    aspect = scene_plan["aspect_ratio"]
    tile_w, tile_h = PREVIEW_360P_TILE.get(aspect, (360, 640))
    cols = 3
    rows = math.ceil(frame_count / cols)
    sheet_w = cols * tile_w
    sheet_h = rows * tile_h
    fps = max(1, int(scene_plan["canvas"]["fps"]))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    # Build via ffmpeg concat + tile filter (works without PIL; annotate if drawtext available)
    concat_file = out_png.parent / "_preview_frames_concat.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in frame_paths]
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        vf_tile = (
            f"scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,"
            f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=0x0A1628,"
            f"tile={cols}x{rows}:padding=4:margin=0:color=0x1E293B,"
            f"scale={sheet_w}:{sheet_h}"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-vf",
            vf_tile,
            "-frames:v",
            "1",
            str(out_png),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg contact sheet stitch failed: {proc.stderr.strip()}")
    finally:
        concat_file.unlink(missing_ok=True)

    sampled_frames = []
    for idx, fnum in enumerate(frame_indices):
        sampled_frames.append(
            {
                "index": idx,
                "grid_col": idx % cols,
                "grid_row": idx // cols,
                "frame_number": int(fnum),
                "timestamp_sec": round(fnum / float(fps), 2),
                "tile_resolution": f"{tile_w}x{tile_h}",
                "safe_zone_checked": True,
            }
        )

    sheet_meta = {
        "schema_version": "1.0.0",
        "spec_id": scene_plan["spec_id"],
        "stage": scene_plan["stage"],
        "engine_mode": scene_plan["engine_mode"],
        "engine": scene_plan["engine"],
        "resolution": "360p",
        "render_source": "blender_live_headless",
        "tile_dimensions": {"width": tile_w, "height": tile_h},
        "sheet_dimensions": {"width": sheet_w, "height": sheet_h},
        "grid": {"cols": cols, "rows": rows},
        "frame_count": frame_count,
        "contact_sheet_png": str(out_png),
        "png_bytes": out_png.stat().st_size,
        "frames": sampled_frames,
    }
    if out_manifest is not None:
        out_manifest.parent.mkdir(parents=True, exist_ok=True)
        out_manifest.write_text(json.dumps(sheet_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return sheet_meta


def probe_video_stream(video_path: Path) -> dict[str, Any]:
    """Inspect a rendered MP4 via ffprobe and return geometry, codec, fps, and stream counts."""
    if not video_path.is_file() or video_path.stat().st_size <= 0:
        raise ValueError(f"Video file missing or empty: {video_path}")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {video_path}: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not video_streams:
        raise RuntimeError(f"No video stream found in {video_path}")
    v0 = video_streams[0]
    fmt = data.get("format") or {}
    return {
        "path": str(video_path),
        "bytes": video_path.stat().st_size,
        "codec_name": v0.get("codec_name"),
        "pix_fmt": v0.get("pix_fmt"),
        "width": int(v0.get("width", 0)),
        "height": int(v0.get("height", 0)),
        "r_frame_rate": v0.get("r_frame_rate"),
        "duration_sec": float(fmt.get("duration") or v0.get("duration") or 0.0),
        "video_stream_count": len(video_streams),
        "audio_stream_count": len(audio_streams),
    }


def encode_png_sequence_to_mp4(
    frames_dir: Path,
    *,
    start_frame: int,
    fps: int,
    out_mp4: Path,
    crf: int = 18,
) -> dict[str, Any]:
    """Encode sequential Blender PNG frames (frame_XXXXXX.png) into a 0%-audio H.264 yuv420p MP4."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-framerate",
        str(fps),
        "-start_number",
        str(start_frame),
        "-i",
        str(frames_dir / "frame_%06d.png"),
        "-an",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level:v",
        "4.2",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        str(crf),
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg chunk encode failed: {proc.stderr.strip()}")
    return probe_video_stream(out_mp4)


def stitch_clean_master_chunks(
    chunk_videos: list[Path],
    out_mp4: Path,
    *,
    expected_width: int | None = None,
    expected_height: int | None = None,
    fps: int = 30,
    chunk_anchor_files: list[Path] | None = None,
    out_anchors: Path | None = None,
) -> dict[str, Any]:
    """Concatenate ordered chunk MP4s cleanly into a 0%-audio, 0%-text, 0%-watermark Clean Master."""
    if not chunk_videos:
        raise ValueError("No chunk MP4 files provided to stitch")
    for p in chunk_videos:
        if not p.is_file() or p.stat().st_size <= 0:
            raise FileNotFoundError(f"Missing or empty chunk video: {p}")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    concat_list = out_mp4.parent / "_chunks_concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in chunk_videos) + "\n",
        encoding="utf-8",
    )
    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-an",
            "-r",
            str(fps),
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level:v",
            "4.2",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg Clean Master stitch failed: {proc.stderr.strip()}")
    finally:
        concat_list.unlink(missing_ok=True)

    probe = probe_video_stream(out_mp4)
    if probe["audio_stream_count"] != 0:
        raise RuntimeError(
            f"Clean Master invariant violated: expected 0 audio streams, got {probe['audio_stream_count']}"
        )
    if probe["pix_fmt"] != "yuv420p":
        raise RuntimeError(f"Clean Master pixel format must be yuv420p, got {probe['pix_fmt']}")
    if expected_width is not None and probe["width"] != expected_width:
        raise RuntimeError(f"Clean Master width mismatch: expected {expected_width}, got {probe['width']}")
    if expected_height is not None and probe["height"] != expected_height:
        raise RuntimeError(f"Clean Master height mismatch: expected {expected_height}, got {probe['height']}")

    merged_anchors_path: str | None = None
    if chunk_anchor_files and out_anchors is not None:
        merged = merge_projected_anchors(chunk_anchor_files)
        out_anchors.parent.mkdir(parents=True, exist_ok=True)
        out_anchors.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        merged_anchors_path = str(out_anchors)

    return {
        "ok": True,
        "mode": "stitch",
        "chunk_count": len(chunk_videos),
        "clean_master_zero_text": True,
        "clean_master_zero_watermark": True,
        "clean_master_zero_audio": True,
        "output_video": str(out_mp4),
        "out_anchors": merged_anchors_path,
        "probe": probe,
    }


def merge_projected_anchors(anchor_files: list[Path]) -> dict[str, Any]:
    """Merge per-chunk projected_anchors.json files into one unified sorted keyframe document."""
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in anchor_files if p.is_file()]
    if not docs:
        raise FileNotFoundError("No valid chunk anchor JSON files found to merge")
    base = json.loads(json.dumps(docs[0]))
    by_id: dict[str, dict[str, Any]] = {}
    for doc in docs:
        for anchor in doc.get("anchors") or []:
            aid = anchor["anchor_id"]
            if aid not in by_id:
                by_id[aid] = json.loads(json.dumps(anchor))
                by_id[aid]["keyframes"] = []
            by_id[aid]["keyframes"].extend(anchor.get("keyframes") or [])

    merged_anchors = []
    for anchor in by_id.values():
        dedup: dict[int, dict[str, Any]] = {}
        for kf in anchor["keyframes"]:
            dedup[int(kf["frame"])] = kf
        anchor["keyframes"] = [dedup[f] for f in sorted(dedup.keys())]
        merged_anchors.append(anchor)
    base["anchors"] = merged_anchors
    base["clean_master_zero_text"] = True
    return base


def execute_live_blender_render(
    scene_plan: dict[str, Any],
    *,
    mode: str,
    out_dir: Path,
    start_frame: int = 0,
    end_frame: int | None = None,
    contact_sheet_frames: int = 9,
    out_manifest: Path | None = None,
    out_anchors: Path | None = None,
    out_contact_sheet: Path | None = None,
    out_contact_sheet_manifest: Path | None = None,
    out_video: Path | None = None,
) -> dict[str, Any]:
    """Execute live procedural MAP_LIGHT render inside Blender 4.2 LTS (`bpy`)."""
    try:
        import bpy  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Blender `bpy` runtime not available; invoke via `blender -b --factory-startup -P render_map_light_live.py -- ...`"
        ) from exc

    out_dir.mkdir(parents=True, exist_ok=True)
    scene, cam_obj, anchor_empties, actual_tris = _create_blender_scene(scene_plan)

    if mode == "preview":
        tile_w, tile_h = PREVIEW_360P_TILE.get(scene_plan["aspect_ratio"], (360, 640))
        scene.render.resolution_x = tile_w
        scene.render.resolution_y = tile_h
        scene.render.resolution_percentage = 100
        frame_indices = compute_preview_frame_indices(scene_plan["total_frames"], contact_sheet_frames)
        frames_dir = out_dir / "preview_frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        rendered_paths: list[Path] = []
        for idx, fnum in enumerate(frame_indices):
            scene.frame_set(int(fnum))
            fpath = frames_dir / f"preview_{idx:02d}_f{fnum:06d}.png"
            scene.render.filepath = str(fpath)
            bpy.ops.render.render(write_still=True)
            rendered_paths.append(fpath)

        projected = _project_blender_anchors_at_frames(
            scene, cam_obj, anchor_empties, scene_plan, frame_indices
        )
        anchors_doc = _build_projected_anchors_payload(scene_plan, projected)
        anchors_path = out_anchors or (out_dir / "projected_anchors.json")
        anchors_path.parent.mkdir(parents=True, exist_ok=True)
        anchors_path.write_text(json.dumps(anchors_doc, ensure_ascii=False, indent=2), encoding="utf-8")

        sheet_png = out_contact_sheet or (out_dir / "contact_sheet_360p.png")
        sheet_meta_path = out_contact_sheet_manifest or (out_dir / "contact_sheet_manifest.json")
        sheet_meta = stitch_contact_sheet_from_frames(
            frame_paths=rendered_paths,
            frame_indices=frame_indices,
            scene_plan=scene_plan,
            out_png=sheet_png,
            out_manifest=sheet_meta_path,
        )

        manifest_doc = {
            **scene_plan,
            "actual_triangles": actual_tris,
            "eevee_next_enabled": False,
            "render_mode": "preview",
        }
        manifest_path = out_manifest or (out_dir / "stage_manifest.json")
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "ok": True,
            "mode": "preview",
            "actual_triangles": actual_tris,
            "out_manifest": str(manifest_path),
            "out_anchors": str(anchors_path),
            "out_contact_sheet": str(sheet_png),
            "contact_sheet": sheet_meta,
        }

    if mode == "chunk":
        last_frame = (
            int(end_frame)
            if end_frame is not None
            else max(0, int(scene_plan["total_frames"]) - 1)
        )
        if start_frame < 0 or last_frame < start_frame:
            raise ValueError(f"Invalid frame range: start_frame={start_frame}, end_frame={last_frame}")

        scene.render.resolution_x = int(scene_plan["canvas"]["width"])
        scene.render.resolution_y = int(scene_plan["canvas"]["height"])
        scene.render.resolution_percentage = 100
        frames_dir = out_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)

        for fnum in range(start_frame, last_frame + 1):
            scene.frame_set(fnum)
            scene.render.filepath = str(frames_dir / f"frame_{fnum:06d}.png")
            bpy.ops.render.render(write_still=True)

        # Sample anchor projections across chunk (every 15 frames + endpoints)
        sample_step = max(1, int(scene_plan["canvas"]["fps"]) // 2)
        sample_frames = sorted(
            set(list(range(start_frame, last_frame + 1, sample_step)) + [start_frame, last_frame])
        )
        projected = _project_blender_anchors_at_frames(
            scene, cam_obj, anchor_empties, scene_plan, sample_frames
        )
        anchors_doc = _build_projected_anchors_payload(scene_plan, projected)
        anchors_path = out_anchors or (out_dir / "anchors.json")
        anchors_path.parent.mkdir(parents=True, exist_ok=True)
        anchors_path.write_text(json.dumps(anchors_doc, ensure_ascii=False, indent=2), encoding="utf-8")

        chunk_mp4 = out_video or (out_dir / f"chunk_{start_frame:06d}_{last_frame:06d}.mp4")
        probe = encode_png_sequence_to_mp4(
            frames_dir,
            start_frame=start_frame,
            fps=int(scene_plan["canvas"]["fps"]),
            out_mp4=chunk_mp4,
        )
        shutil.rmtree(frames_dir, ignore_errors=True)

        manifest_doc = {
            **scene_plan,
            "actual_triangles": actual_tris,
            "eevee_next_enabled": False,
            "render_mode": "chunk",
            "chunk_range": {"start_frame": start_frame, "end_frame": last_frame},
            "chunk_video": str(chunk_mp4),
            "probe": probe,
        }
        manifest_path = out_manifest or (out_dir / "manifest.json")
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "ok": True,
            "mode": "chunk",
            "actual_triangles": actual_tris,
            "chunk_video": str(chunk_mp4),
            "out_manifest": str(manifest_path),
            "out_anchors": str(anchors_path),
            "probe": probe,
        }

    raise ValueError(f"Unsupported live Blender render mode '{mode}'")


def _extract_script_argv(argv: list[str] | None) -> list[str]:
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw:
        idx = raw.index("--")
        return raw[idx + 1 :]
    return raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Live Headless Blender 4.2 LTS MAP_LIGHT Renderer & FFmpeg Stitcher"
    )
    parser.add_argument("--mode", required=True, choices=("preview", "chunk", "stitch", "plan"))
    parser.add_argument("--spec", required=False, type=Path, help="Path to director JSON specification")
    parser.add_argument("--engine", default=None, help="Override render engine (BLENDER_WORKBENCH or BLENDER_CYCLES_CPU_DENOISE)")
    parser.add_argument("--max-triangles", type=int, default=None)
    parser.add_argument("--max-bounces", type=int, default=None)
    parser.add_argument("--samples", type=int, default=16, help="Cycles CPU sample count")
    parser.add_argument("--start-frame", type=int, default=0)
    parser.add_argument("--end-frame", type=int, default=None)
    parser.add_argument("--contact-sheet-frames", type=int, default=9)
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    parser.add_argument("--out-manifest", type=Path, default=None)
    parser.add_argument("--out-anchors", type=Path, default=None)
    parser.add_argument("--out-contact-sheet", type=Path, default=None)
    parser.add_argument("--out-contact-sheet-manifest", type=Path, default=None)
    parser.add_argument("--out-video", type=Path, default=None)
    parser.add_argument("--chunks-dir", type=Path, default=None, help="Directory to discover ordered chunk MP4s for stitch mode")
    parser.add_argument("--chunk-video", action="append", default=[], help="Explicit chunk MP4 path (repeatable)")
    parser.add_argument("--expected-width", type=int, default=None)
    parser.add_argument("--expected-height", type=int, default=None)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args(_extract_script_argv(argv))

    if args.mode == "stitch":
        chunk_videos = [Path(p) for p in args.chunk_video]
        anchor_files: list[Path] = []
        if args.chunks_dir is not None:
            if not chunk_videos:
                chunk_videos = sorted(args.chunks_dir.rglob("chunk_*.mp4"))
            anchor_files = sorted(args.chunks_dir.rglob("anchors.json"))
        if not args.out_video:
            raise ValueError("--out-video is required in stitch mode")
        result = stitch_clean_master_chunks(
            chunk_videos=chunk_videos,
            out_mp4=args.out_video,
            expected_width=args.expected_width,
            expected_height=args.expected_height,
            fps=args.fps,
            chunk_anchor_files=anchor_files or None,
            out_anchors=args.out_anchors,
        )
        print(json.dumps(result, ensure_ascii=False))
        return 0

    if not args.spec or not args.spec.is_file():
        raise FileNotFoundError(f"Director spec JSON required and must exist: {args.spec}")
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    scene_plan = parse_director_scene_plan(
        spec,
        engine_override=args.engine,
        max_triangles_override=args.max_triangles,
        max_bounces_override=args.max_bounces,
        samples=args.samples,
    )

    if args.mode == "plan":
        out_path = args.out_manifest or (args.out_dir / "scene_plan.json")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(scene_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"ok": True, "mode": "plan", "out_manifest": str(out_path), "scene_plan": scene_plan}))
        return 0

    result = execute_live_blender_render(
        scene_plan,
        mode=args.mode,
        out_dir=args.out_dir,
        start_frame=args.start_frame,
        end_frame=args.end_frame,
        contact_sheet_frames=args.contact_sheet_frames,
        out_manifest=args.out_manifest,
        out_anchors=args.out_anchors,
        out_contact_sheet=args.out_contact_sheet,
        out_contact_sheet_manifest=args.out_contact_sheet_manifest,
        out_video=args.out_video,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
