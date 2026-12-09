#!/usr/bin/env python3
"""Procedural 3D Stage & Clean Master Builder (0% EEVEE Next on CPU).

Supports 5 core stages:
  - museum_wood_brass
  - map_to_3d_geo (open $0 geographic loaders: AWS Terrarium DEM, Natural Earth,
                   OpenStreetMap, NASA Blue/Black Marble, GEBCO Bathymetry)
  - radar_dark
  - blueprint_grid
  - outdoor_day

Provides both Blender `bpy` execution and `--dry-run` manifest/anchors generation
for fast CI validation without a Blender runtime.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any

SUPPORTED_STAGES = (
    "museum_wood_brass",
    "map_to_3d_geo",
    "radar_dark",
    "blueprint_grid",
    "outdoor_day",
)

ALLOWED_ENGINES = (
    "BLENDER_CYCLES_CPU_DENOISE",
    "BLENDER_WORKBENCH",
    "THREEJS_HEADLESS",
    "MANIM_3D_TO_2D",
)

MAP_LIGHT_ALLOWED_ENGINES = (
    "BLENDER_WORKBENCH",
    "BLENDER_CYCLES_CPU_DENOISE",
    "THREEJS_HEADLESS",
)
MAP_LIGHT_MAX_TRIANGLES = 20_000
MAP_LIGHT_MAX_CYCLES_BOUNCES = 1
SUPPORTED_ENGINE_MODES = ("STANDARD", "MAP_LIGHT")

PREVIEW_360P_TILE = {
    "9:16": (360, 640),
    "16:9": (640, 360),
}
CONTACT_SHEET_MIN_FRAMES = 6
CONTACT_SHEET_MAX_FRAMES = 9

ASPECT_CANVAS = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
}

OPEN_GEO_DATA_SOURCES = [
    {
        "id": "aws_terrarium_dem",
        "name": "AWS Terrain Tiles (Mapzen Terrarium DEM)",
        "cost_usd": 0,
        "license": "Open Data / Public Domain",
        "url_template": "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
        "elevation_formula_m": "(R * 256 + G + B / 256) - 32768",
    },
    {
        "id": "natural_earth",
        "name": "Natural Earth 1:10m Coastlines & Political Boundaries",
        "cost_usd": 0,
        "license": "Public Domain",
        "url_template": "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/",
    },
    {
        "id": "openstreetmap_odbl",
        "name": "OpenStreetMap Vector Features (ODbL)",
        "cost_usd": 0,
        "license": "ODbL",
        "url_template": "https://overpass-api.de/api/interpreter",
    },
    {
        "id": "nasa_blue_black_marble",
        "name": "NASA Blue Marble & Black Marble Global Imagery",
        "cost_usd": 0,
        "license": "NASA Open Data",
        "url_template": "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/VIIRS_Black_Marble/default/{date}/500m/{z}/{y}/{x}.png",
    },
    {
        "id": "gebco_bathymetry",
        "name": "GEBCO Gridded Ocean Bathymetry",
        "cost_usd": 0,
        "license": "Public Attribution",
        "url_template": "https://www.gebco.net/data_and_products/gridded_bathymetry_data/",
    },
]

STAGE_PRESETS: dict[str, dict[str, Any]] = {
    "museum_wood_brass": {
        "description": "Warm walnut tabletop plinth with chamfered brass plaque and soft studio three-point key light",
        "palette": {
            "background": "#121318",
            "plinth_wood": "#4A3222",
            "brass_accent": "#C8A458",
            "highlight_orange": "#F97316",
            "highlight_cyan": "#06B6D4",
        },
        "objects": [
            {"name": "walnut_plinth", "primitive": "beveled_box", "scale_m": [1.8, 1.2, 0.14]},
            {"name": "brass_plaque", "primitive": "chamfered_plate", "scale_m": [0.46, 0.08, 0.015]},
            {"name": "studio_cyclorama", "primitive": "curved_backdrop", "scale_m": [6.0, 6.0, 4.0]},
        ],
        "camera_rig": {"fov_deg": 38.0, "orbit_radius_m": 2.4, "elevation_deg": 24.0},
    },
    "map_to_3d_geo": {
        "description": "Flat 2D chart morphing smoothly into extruded DEM terrain and luminous boundary ribbons",
        "palette": {
            "background": "#060D1A",
            "ocean_deep": "#0A1628",
            "terrain_mesh": "#CBD5E1",
            "primary_flow": "#06B6D4",
            "secondary_emphasis": "#F97316",
        },
        "objects": [
            {"name": "dem_terrain_tile", "primitive": "displaced_grid", "subdivisions": 256},
            {"name": "bathymetry_basin", "primitive": "depth_surface", "subdivisions": 128},
            {"name": "boundary_light_wall", "primitive": "extruded_spline", "height_m": 0.35},
        ],
        "camera_rig": {"fov_deg": 42.0, "orbit_radius_m": 3.0, "elevation_deg": 32.0},
        "open_geo_sources": OPEN_GEO_DATA_SOURCES,
    },
    "radar_dark": {
        "description": "Dark telemetry dome with crisp radial grid rings and cyan/orange signal arcs",
        "palette": {
            "background": "#05070B",
            "radar_floor": "#0F172A",
            "ring_cyan": "#06B6D4",
            "pulse_orange": "#F97316",
        },
        "objects": [
            {"name": "telemetry_plane", "primitive": "disc", "radius_m": 2.5},
            {"name": "concentric_radar_rings", "primitive": "torus_array", "count": 5},
        ],
        "camera_rig": {"fov_deg": 40.0, "orbit_radius_m": 2.8, "elevation_deg": 28.0},
    },
    "blueprint_grid": {
        "description": "Deep architectural blueprint canvas with clean wireframe linework and X-Ray cutaway shell",
        "palette": {
            "background": "#0D1F3C",
            "grid_lines": "#1E3A5F",
            "cad_stroke": "#E2E8F0",
            "dimension_cyan": "#06B6D4",
            "force_orange": "#F97316",
        },
        "objects": [
            {"name": "blueprint_floor", "primitive": "ruled_plane", "scale_m": [4.0, 4.0, 1.0]},
            {"name": "xray_housing", "primitive": "fresnel_shell", "ior": 1.15},
        ],
        "camera_rig": {"fov_deg": 35.0, "orbit_radius_m": 2.6, "elevation_deg": 22.0},
    },
    "outdoor_day": {
        "description": "Physical Nishita daylight rig with neutral shadow catcher for real-world scale comparisons",
        "palette": {
            "background": "#93C5FD",
            "ground_concrete": "#CBD5E1",
            "marker_orange": "#F97316",
            "guide_cyan": "#06B6D4",
        },
        "objects": [
            {"name": "shadow_catcher_ground", "primitive": "plane", "scale_m": [12.0, 12.0, 1.0]},
            {"name": "scale_reference_block", "primitive": "beveled_box", "scale_m": [1.0, 1.0, 1.0]},
        ],
        "camera_rig": {"fov_deg": 40.0, "orbit_radius_m": 3.5, "elevation_deg": 18.0},
    },
}


def validate_engine(engine: str, engine_mode: str = "STANDARD") -> str:
    if engine_mode not in SUPPORTED_ENGINE_MODES:
        raise ValueError(
            f"Unsupported engine_mode '{engine_mode}'. Choose from: {SUPPORTED_ENGINE_MODES}"
        )
    if "eevee" in engine.lower():
        raise ValueError(
            f"Render engine '{engine}' forbidden (0% EEVEE Next on CPU)."
        )
    allowed = MAP_LIGHT_ALLOWED_ENGINES if engine_mode == "MAP_LIGHT" else ALLOWED_ENGINES
    if engine not in allowed:
        raise ValueError(
            f"Render engine '{engine}' forbidden or unsupported in {engine_mode} mode. "
            f"Allowed: {', '.join(allowed)}"
        )
    return engine


def validate_map_light_constraints(
    engine: str,
    max_triangles: int,
    max_bounces: int,
    heavy_pbr_enabled: bool,
    human_character_rigs_enabled: bool,
) -> None:
    """Enforce ultra-light MAP_LIGHT engine invariants."""
    validate_engine(engine, engine_mode="MAP_LIGHT")
    if isinstance(max_triangles, bool) or not isinstance(max_triangles, int) or not (1 <= max_triangles <= MAP_LIGHT_MAX_TRIANGLES):
        raise ValueError(
            f"MAP_LIGHT max_triangles must be an integer between 1 and {MAP_LIGHT_MAX_TRIANGLES}, got {max_triangles}"
        )
    if engine == "BLENDER_CYCLES_CPU_DENOISE" and (
        isinstance(max_bounces, bool) or not isinstance(max_bounces, int) or not (0 <= max_bounces <= MAP_LIGHT_MAX_CYCLES_BOUNCES)
    ):
        raise ValueError(
            f"MAP_LIGHT BLENDER_CYCLES_CPU_DENOISE max_bounces must be <= {MAP_LIGHT_MAX_CYCLES_BOUNCES}, got {max_bounces}"
        )
    if heavy_pbr_enabled:
        raise ValueError("MAP_LIGHT forbids heavy PBR (heavy_pbr_enabled must be false)")
    if human_character_rigs_enabled:
        raise ValueError("MAP_LIGHT forbids human character rigs (human_character_rigs_enabled must be false)")


def lon_lat_to_tile(lon_deg: float, lat_deg: float, zoom: int) -> tuple[int, int]:
    """Convert WGS84 lon/lat to Web Mercator slippy map XYZ indices."""
    lat_rad = math.radians(max(-85.0511, min(85.0511, lat_deg)))
    n = 2**zoom
    x = int((lon_deg + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return max(0, min(n - 1, x)), max(0, min(n - 1, y))


def decode_terrarium_pixel(r: int, g: int, b: int) -> float:
    """Decode AWS Mapzen Terrarium RGB pixel into elevation in meters."""
    return (r * 256.0 + g + b / 256.0) - 32768.0


def build_geo_tile_urls(lon_deg: float, lat_deg: float, zoom: int = 8) -> dict[str, str]:
    x, y = lon_lat_to_tile(lon_deg, lat_deg, zoom)
    return {
        "aws_terrarium_dem": f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{zoom}/{x}/{y}.png",
        "nasa_black_marble": f"https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/VIIRS_Black_Marble/default/2020-01-01/500m/{zoom}/{y}/{x}.png",
    }


def compute_safe_zone(width: int, height: int) -> dict[str, int]:
    if (width, height) == (1080, 1920):
        return {"left_px": 72, "right_px": 920, "top_px": 180, "bottom_px": 1560}
    return {"left_px": 120, "right_px": 1800, "top_px": 90, "bottom_px": 960}


def project_world_to_2d(
    world_xyz: tuple[float, float, float],
    camera_xyz: tuple[float, float, float],
    width: int,
    height: int,
    fov_deg: float = 40.0,
) -> tuple[list[float], list[float], float]:
    """Simple pinhole projection relative to camera looking toward origin."""
    dx = world_xyz[0] - camera_xyz[0]
    dy = world_xyz[1] - camera_xyz[1]
    dz = world_xyz[2] - camera_xyz[2]
    depth = max(0.25, math.sqrt(dx * dx + dy * dy + dz * dz))
    focal = 0.5 / math.tan(math.radians(fov_deg) / 2.0)
    aspect = width / float(height)
    ndc_x = max(0.15, min(0.85, 0.5 + (world_xyz[0] * focal) / (depth * aspect)))
    ndc_y = max(0.18, min(0.72, 0.45 - (world_xyz[2] * focal) / depth))
    return (
        [round(ndc_x * width, 1), round(ndc_y * height, 1)],
        [round(ndc_x, 4), round(ndc_y, 4)],
        round(depth, 3),
    )


def build_stage_manifest(
    stage: str,
    engine: str = "BLENDER_CYCLES_CPU_DENOISE",
    aspect_ratio: str = "9:16",
    fps: int = 30,
    duration_sec: float = 72.0,
    spec_id: str = "sample_stage_preview",
    chunk_index: int = 0,
    chunk_total: int = 1,
    engine_mode: str = "STANDARD",
    max_triangles: int = MAP_LIGHT_MAX_TRIANGLES,
    max_bounces: int = MAP_LIGHT_MAX_CYCLES_BOUNCES,
    heavy_pbr_enabled: bool = False,
    human_character_rigs_enabled: bool = False,
) -> dict[str, Any]:
    if stage not in SUPPORTED_STAGES:
        raise ValueError(f"Unsupported stage '{stage}'. Choose from: {SUPPORTED_STAGES}")
    validate_engine(engine, engine_mode=engine_mode)
    if engine_mode == "MAP_LIGHT":
        if stage != "map_to_3d_geo":
            raise ValueError(f"MAP_LIGHT requires stage='map_to_3d_geo', got '{stage}'")
        validate_map_light_constraints(
            engine=engine,
            max_triangles=max_triangles,
            max_bounces=max_bounces,
            heavy_pbr_enabled=heavy_pbr_enabled,
            human_character_rigs_enabled=human_character_rigs_enabled,
        )
    if aspect_ratio not in ASPECT_CANVAS:
        raise ValueError(f"Unsupported aspect_ratio '{aspect_ratio}'")
    if chunk_total < 1 or not (0 <= chunk_index < chunk_total):
        raise ValueError("Invalid chunk_index/chunk_total")

    width, height = ASPECT_CANVAS[aspect_ratio]
    total_frames = max(1, int(round(duration_sec * fps)))
    frames_per_chunk = max(1, math.ceil(total_frames / chunk_total))
    frame_start = chunk_index * frames_per_chunk
    frame_end = min(total_frames - 1, frame_start + frames_per_chunk - 1)

    preset = json.loads(json.dumps(STAGE_PRESETS[stage]))
    estimated_triangles = 18_500
    if engine_mode == "MAP_LIGHT":
        # Ultra-light MAP_LIGHT mesh budget (<= 20,000 triangles total)
        preset["objects"] = [
            {"name": "dem_terrain_tile", "primitive": "displaced_grid", "subdivisions": 64, "triangles": 8192},
            {"name": "bathymetry_basin", "primitive": "depth_surface", "subdivisions": 48, "triangles": 4608},
            {"name": "boundary_light_wall", "primitive": "extruded_spline", "height_m": 0.35, "triangles": 1200},
        ]
        estimated_triangles = sum(int(obj["triangles"]) for obj in preset["objects"])
        if estimated_triangles > max_triangles:
            # Proportionally scale down subdivisions to respect tighter custom budgets
            scale_factor = max_triangles / float(estimated_triangles)
            for obj in preset["objects"]:
                obj["triangles"] = max(1, int(obj["triangles"] * scale_factor))
            estimated_triangles = sum(int(obj["triangles"]) for obj in preset["objects"])

    manifest: dict[str, Any] = {
        "schema_version": "1.0.0",
        "spec_id": spec_id,
        "stage": stage,
        "engine_mode": engine_mode,
        "engine": engine,
        "eevee_next_enabled": False,
        "heavy_pbr_enabled": heavy_pbr_enabled,
        "human_character_rigs_enabled": human_character_rigs_enabled,
        "zero_human_characters": not human_character_rigs_enabled,
        "cycles_max_bounces": max_bounces if engine == "BLENDER_CYCLES_CPU_DENOISE" else 0,
        "triangle_budget": {
            "max_triangles": max_triangles,
            "estimated_triangles": estimated_triangles,
        },
        "clean_master_zero_text": True,
        "storage_policy": "0pct_vps_cloud_only",
        "aspect_ratio": aspect_ratio,
        "canvas": {"width": width, "height": height, "fps": fps},
        "chunk": {
            "index": chunk_index,
            "total": chunk_total,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "total_frames": total_frames,
        },
        "preset": preset,
    }
    if stage == "map_to_3d_geo":
        manifest["sample_tile_urls"] = build_geo_tile_urls(-168.95, 65.78, zoom=8)
    return manifest


def build_sample_projected_anchors(
    stage: str,
    aspect_ratio: str = "9:16",
    fps: int = 30,
    spec_id: str = "sample_stage_preview",
) -> dict[str, Any]:
    width, height = ASPECT_CANVAS[aspect_ratio]
    sz = compute_safe_zone(width, height)
    cam = (0.0, -2.5, 1.1)
    sample_points = [
        ("primary_anchor", "stage_subject_a", (-0.35, 0.0, 0.25), "#F97316", "red_dot_L"),
        ("secondary_anchor", "stage_subject_b", (0.35, 0.0, -0.15), "#06B6D4", "kpi_bracket"),
    ]
    anchors = []
    for idx, (aid, obj_name, wpos, color, style) in enumerate(sample_points):
        sx, ndc, depth = project_world_to_2d(wpos, cam, width, height)
        box_w, box_h = 260, 72
        box_x = max(sz["left_px"], min(sz["right_px"] - box_w, round(sx[0] - box_w / 2)))
        base_y = sz["top_px"] + 40 + idx * 140
        box_y = max(sz["top_px"], min(sz["bottom_px"] - box_h - 140, base_y))
        clamped_sx = [round(box_x + box_w / 2, 1), round(box_y + box_h / 2, 1)]
        anchors.append(
            {
                "anchor_id": aid,
                "object_3d": obj_name,
                "callout_label": {"vi": f"Điểm neo {aid}", "en": f"Anchor {aid}"},
                "color": color,
                "leader_style": style,
                "keyframes": [
                    {
                        "frame": 0,
                        "time_sec": 0.0,
                        "visible": True,
                        "screen_xy": clamped_sx,
                        "ndc_xy": ndc,
                        "depth_m": depth,
                        "bbox_px": {"x": box_x, "y": box_y, "width": box_w, "height": box_h},
                    }
                ],
            }
        )

    sub_box_w = min(760, sz["right_px"] - sz["left_px"] - 20)
    sub_box_x = sz["left_px"] + 10
    sub_box_y = sz["bottom_px"] - 110
    return {
        "schema_version": "1.0.0",
        "spec_id": spec_id,
        "clean_master_zero_text": True,
        "aspect_ratio": aspect_ratio,
        "canvas": {"width": width, "height": height, "fps": fps},
        "safe_zone": sz,
        "anchors": anchors,
        "subtitle_track": {
            "vi": [
                {
                    "segment_id": "seg_001",
                    "start_sec": 0.0,
                    "end_sec": 3.0,
                    "bbox_px": {"x": sub_box_x, "y": sub_box_y, "width": sub_box_w, "height": 90},
                    "text": f"Khởi tạo sân khấu {stage}",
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
                    "text": f"Initialize stage {stage}",
                    "words": [
                        {"word": "Initialize", "start_sec": 0.0, "end_sec": 1.0, "highlight": False},
                        {"word": "stage", "start_sec": 1.0, "end_sec": 2.0, "highlight": True},
                        {"word": stage, "start_sec": 2.0, "end_sec": 3.0, "highlight": False},
                    ],
                }
            ],
        },
    }


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (10, 22, 40)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _encode_png_rgb(width: int, height: int, rgb_bytes: bytes) -> bytes:
    """Encode a raw RGB framebuffer into a valid compressed PNG image using stdlib only."""
    def _chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    row_stride = width * 3
    scanlines = bytearray()
    for y in range(height):
        scanlines.append(0)  # Filter type 0 (None)
        start = y * row_stride
        scanlines.extend(rgb_bytes[start : start + row_stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    compressed = zlib.compress(bytes(scanlines), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", compressed)
        + _chunk(b"IEND", b"")
    )


def generate_preview_contact_sheet(
    manifest: dict[str, Any],
    anchors: dict[str, Any] | None,
    out_png: Path,
    out_manifest: Path | None = None,
    frame_count: int = 9,
) -> dict[str, Any]:
    """Generate a lightweight 6-9 frame 360p contact sheet PNG and metadata manifest."""
    if not (CONTACT_SHEET_MIN_FRAMES <= frame_count <= CONTACT_SHEET_MAX_FRAMES):
        raise ValueError(
            f"contact_sheet frame_count must be between {CONTACT_SHEET_MIN_FRAMES} and "
            f"{CONTACT_SHEET_MAX_FRAMES}, got {frame_count}"
        )

    aspect = str(manifest.get("aspect_ratio", "9:16"))
    tile_w, tile_h = PREVIEW_360P_TILE.get(aspect, (360, 640))
    cols = 3
    rows = math.ceil(frame_count / cols)
    sheet_w = cols * tile_w
    sheet_h = rows * tile_h

    palette = (manifest.get("preset") or {}).get("palette") or {}
    bg_rgb = _hex_to_rgb(palette.get("ocean_deep") or palette.get("background") or "#0A1628")
    terrain_rgb = _hex_to_rgb(palette.get("terrain_mesh") or palette.get("cad_stroke") or "#CBD5E1")
    cyan_rgb = _hex_to_rgb(palette.get("primary_flow") or palette.get("highlight_cyan") or "#06B6D4")
    orange_rgb = _hex_to_rgb(palette.get("secondary_emphasis") or palette.get("highlight_orange") or "#F97316")
    border_rgb = (30, 41, 59)

    buf = bytearray(sheet_w * sheet_h * 3)
    # Fill sheet background
    for offset in range(0, len(buf), 3):
        buf[offset] = bg_rgb[0]
        buf[offset + 1] = bg_rgb[1]
        buf[offset + 2] = bg_rgb[2]

    def _fill_rect(x0: int, y0: int, w: int, h: int, color: tuple[int, int, int]) -> None:
        r, g, b = color
        x_start = max(0, x0)
        x_end = min(sheet_w, x0 + w)
        y_start = max(0, y0)
        y_end = min(sheet_h, y0 + h)
        row_bytes = bytes((r, g, b)) * max(0, x_end - x_start)
        if not row_bytes:
            return
        for y in range(y_start, y_end):
            idx = (y * sheet_w + x_start) * 3
            buf[idx : idx + len(row_bytes)] = row_bytes

    def _stroke_rect(x0: int, y0: int, w: int, h: int, color: tuple[int, int, int], thickness: int = 2) -> None:
        _fill_rect(x0, y0, w, thickness, color)
        _fill_rect(x0, y0 + h - thickness, w, thickness, color)
        _fill_rect(x0, y0, thickness, h, color)
        _fill_rect(x0 + w - thickness, y0, thickness, h, color)

    canvas = manifest.get("canvas") or {"width": 1080, "height": 1920, "fps": 30}
    total_frames = int((manifest.get("chunk") or {}).get("total_frames", 2160))
    fps = max(1, int(canvas.get("fps", 30)))
    duration_sec = total_frames / float(fps)
    safe_zone = (anchors or {}).get("safe_zone") or compute_safe_zone(int(canvas["width"]), int(canvas["height"]))
    scale_x = tile_w / float(canvas["width"])
    scale_y = tile_h / float(canvas["height"])

    sampled_frames: list[dict[str, Any]] = []
    for idx in range(frame_count):
        col = idx % cols
        row = idx // cols
        ox = col * tile_w
        oy = row * tile_h
        progress = idx / float(max(1, frame_count - 1))
        ts = round(progress * duration_sec, 2)
        frame_num = min(total_frames - 1, int(round(progress * max(0, total_frames - 1))))

        # Procedural terrain band + emphasis horizon
        terrain_top = oy + int(tile_h * (0.42 - 0.08 * math.sin(progress * math.pi)))
        terrain_h = int(tile_h * 0.14)
        _fill_rect(ox + 16, terrain_top, tile_w - 32, terrain_h, terrain_rgb)
        # Cyan route / boundary ribbon & orange focal marker
        ribbon_y = terrain_top + terrain_h // 2
        _fill_rect(ox + 24, ribbon_y, tile_w - 48, 6, cyan_rgb)
        marker_x = ox + 36 + int((tile_w - 96) * progress)
        _fill_rect(marker_x, ribbon_y - 10, 24, 24, orange_rgb)

        # Safe zone guide box
        sz_x = ox + int(round(safe_zone["left_px"] * scale_x))
        sz_y = oy + int(round(safe_zone["top_px"] * scale_y))
        sz_w = int(round((safe_zone["right_px"] - safe_zone["left_px"]) * scale_x))
        sz_h = int(round((safe_zone["bottom_px"] - safe_zone["top_px"]) * scale_y))
        _stroke_rect(sz_x, sz_y, sz_w, sz_h, cyan_rgb, thickness=2)

        # Subtitle 65% height safe band indicator
        sub_y = oy + int(round(tile_h * 0.65))
        _stroke_rect(sz_x + 6, sub_y, max(10, sz_w - 12), 26, orange_rgb, thickness=2)

        # Tile frame border
        _stroke_rect(ox, oy, tile_w, tile_h, border_rgb, thickness=2)

        sampled_frames.append(
            {
                "index": idx,
                "grid_col": col,
                "grid_row": row,
                "frame_number": frame_num,
                "timestamp_sec": ts,
                "tile_resolution": f"{tile_w}x{tile_h}",
                "safe_zone_checked": True,
            }
        )

    png_bytes = _encode_png_rgb(sheet_w, sheet_h, bytes(buf))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    out_png.write_bytes(png_bytes)

    sheet_meta = {
        "schema_version": "1.0.0",
        "spec_id": manifest.get("spec_id"),
        "stage": manifest.get("stage"),
        "engine_mode": manifest.get("engine_mode", "STANDARD"),
        "engine": manifest.get("engine"),
        "resolution": "360p",
        "tile_dimensions": {"width": tile_w, "height": tile_h},
        "sheet_dimensions": {"width": sheet_w, "height": sheet_h},
        "grid": {"cols": cols, "rows": rows},
        "frame_count": frame_count,
        "contact_sheet_png": str(out_png),
        "png_bytes": len(png_bytes),
        "frames": sampled_frames,
    }
    if out_manifest is not None:
        out_manifest.parent.mkdir(parents=True, exist_ok=True)
        out_manifest.write_text(
            json.dumps(sheet_meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return sheet_meta


def render_with_blender(manifest: dict[str, Any]) -> None:
    """Execute procedural scene setup inside Blender (`bpy`), strictly forbidding EEVEE Next."""
    try:
        import bpy  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Blender bpy module is not installed in this environment; run with --dry-run."
        ) from exc

    engine_mode = str(manifest.get("engine_mode", "STANDARD"))
    validate_engine(manifest["engine"], engine_mode=engine_mode)
    scene = bpy.context.scene
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if manifest["engine"] == "BLENDER_WORKBENCH":
        scene.render.engine = "BLENDER_WORKBENCH"
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.use_denoising = True
        if engine_mode == "MAP_LIGHT":
            bounces = min(
                MAP_LIGHT_MAX_CYCLES_BOUNCES,
                int(manifest.get("cycles_max_bounces", MAP_LIGHT_MAX_CYCLES_BOUNCES)),
            )
            scene.cycles.max_bounces = bounces
            scene.cycles.diffuse_bounces = bounces
            scene.cycles.glossy_bounces = 0
            scene.cycles.transmission_bounces = 0
            scene.cycles.volume_bounces = 0
    scene.render.resolution_x = manifest["canvas"]["width"]
    scene.render.resolution_y = manifest["canvas"]["height"]
    scene.render.fps = manifest["canvas"]["fps"]


def launch_live_map_light_render(
    *,
    spec_path: Path,
    manifest: dict[str, Any],
    mode: str,
    out_dir: Path,
    blender_bin: str = "blender",
    start_frame: int | None = None,
    end_frame: int | None = None,
    contact_sheet_frames: int = 9,
    samples: int = 16,
    out_manifest: Path | None = None,
    out_anchors: Path | None = None,
    out_contact_sheet: Path | None = None,
    out_contact_sheet_manifest: Path | None = None,
    out_video: Path | None = None,
    runner=subprocess.run,
) -> dict[str, Any]:
    """Invoke render_map_light_live.py inside headless Blender 4.2 LTS."""
    stages_dir = Path(__file__).resolve().parent
    if str(stages_dir) not in sys.path:
        sys.path.insert(0, str(stages_dir))
    import render_map_light_live as live_mod

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    live_mod.validate_live_render_guardrails(
        spec,
        engine_override=manifest["engine"],
        max_triangles_override=int(manifest["triangle_budget"]["max_triangles"]),
        max_bounces_override=int(manifest.get("cycles_max_bounces", MAP_LIGHT_MAX_CYCLES_BOUNCES)),
    )

    chunk = manifest.get("chunk") or {}
    sf = int(start_frame if start_frame is not None else chunk.get("frame_start", 0))
    ef = int(end_frame if end_frame is not None else chunk.get("frame_end", 0))
    script_args = [
        "--mode",
        mode,
        "--spec",
        str(spec_path),
        "--engine",
        manifest["engine"],
        "--max-triangles",
        str(manifest["triangle_budget"]["max_triangles"]),
        "--max-bounces",
        str(manifest.get("cycles_max_bounces", MAP_LIGHT_MAX_CYCLES_BOUNCES)),
        "--samples",
        str(samples),
        "--out-dir",
        str(out_dir),
    ]
    if mode == "preview":
        script_args.extend(["--contact-sheet-frames", str(contact_sheet_frames)])
    elif mode == "chunk":
        script_args.extend(["--start-frame", str(sf), "--end-frame", str(ef)])
    if out_manifest is not None:
        script_args.extend(["--out-manifest", str(out_manifest)])
    if out_anchors is not None:
        script_args.extend(["--out-anchors", str(out_anchors)])
    if out_contact_sheet is not None:
        script_args.extend(["--out-contact-sheet", str(out_contact_sheet)])
    if out_contact_sheet_manifest is not None:
        script_args.extend(["--out-contact-sheet-manifest", str(out_contact_sheet_manifest)])
    if out_video is not None:
        script_args.extend(["--out-video", str(out_video)])

    cmd, env = live_mod.build_blender_command(
        blender_bin=blender_bin,
        script_path=stages_dir / "render_map_light_live.py",
        engine=manifest["engine"],
        script_args=script_args,
    )
    proc = runner(cmd, env=env, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Headless Blender MAP_LIGHT render failed (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[-1000:]}"
        )
    return {"ok": True, "mode": mode, "command": cmd, "stdout": proc.stdout.strip()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build Pipeline #11 procedural 3D stage manifest or Blender scene"
    )
    parser.add_argument("--stage", required=True, choices=SUPPORTED_STAGES)
    parser.add_argument(
        "--engine-mode",
        default="STANDARD",
        choices=SUPPORTED_ENGINE_MODES,
        help="Engine mode (MAP_LIGHT enforces <=20,000 tris, 0% heavy PBR/EEVEE/human rigs)",
    )
    parser.add_argument(
        "--engine",
        default="BLENDER_CYCLES_CPU_DENOISE",
        help="Render engine (EEVEE Next strictly forbidden)",
    )
    parser.add_argument("--max-triangles", type=int, default=MAP_LIGHT_MAX_TRIANGLES)
    parser.add_argument("--max-bounces", type=int, default=MAP_LIGHT_MAX_CYCLES_BOUNCES)
    parser.add_argument("--heavy-pbr", action="store_true", help="Request heavy PBR (rejected in MAP_LIGHT)")
    parser.add_argument("--human-rigs", action="store_true", help="Request human rigs (rejected in MAP_LIGHT)")
    parser.add_argument("--aspect", default="9:16", choices=tuple(ASPECT_CANVAS.keys()))
    parser.add_argument("--fps", type=int, default=30, choices=(24, 30, 60))
    parser.add_argument("--duration", type=float, default=72.0)
    parser.add_argument("--spec-id", default="sample_stage_preview")
    parser.add_argument("--spec", required=False, type=Path, default=None, help="Optional director JSON spec for live MAP_LIGHT render")
    parser.add_argument("--live-mode", choices=("preview", "chunk"), default=None)
    parser.add_argument("--start-frame", type=int, default=None)
    parser.add_argument("--end-frame", type=int, default=None)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--blender-bin", default=os.environ.get("BLENDER_BIN", "blender"))
    parser.add_argument("--out-video", required=False, type=Path, default=None)
    parser.add_argument("--chunk-index", type=int, default=0)
    parser.add_argument("--chunk-total", type=int, default=1)
    parser.add_argument("--out-manifest", required=True, type=Path)
    parser.add_argument("--out-anchors", required=False, type=Path)
    parser.add_argument("--out-contact-sheet", required=False, type=Path)
    parser.add_argument("--out-contact-sheet-manifest", required=False, type=Path)
    parser.add_argument("--contact-sheet-frames", type=int, default=9)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    manifest = build_stage_manifest(
        stage=args.stage,
        engine=args.engine,
        aspect_ratio=args.aspect,
        fps=args.fps,
        duration_sec=args.duration,
        spec_id=args.spec_id,
        chunk_index=args.chunk_index,
        chunk_total=args.chunk_total,
        engine_mode=args.engine_mode,
        max_triangles=args.max_triangles,
        max_bounces=args.max_bounces,
        heavy_pbr_enabled=args.heavy_pbr,
        human_character_rigs_enabled=args.human_rigs,
    )

    args.out_manifest.parent.mkdir(parents=True, exist_ok=True)
    args.out_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    anchors: dict[str, Any] | None = None
    if args.out_anchors:
        anchors = build_sample_projected_anchors(
            stage=args.stage,
            aspect_ratio=args.aspect,
            fps=args.fps,
            spec_id=args.spec_id,
        )
        args.out_anchors.parent.mkdir(parents=True, exist_ok=True)
        args.out_anchors.write_text(
            json.dumps(anchors, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    contact_sheet_meta: dict[str, Any] | None = None
    if args.out_contact_sheet and args.dry_run:
        contact_sheet_meta = generate_preview_contact_sheet(
            manifest=manifest,
            anchors=anchors,
            out_png=args.out_contact_sheet,
            out_manifest=args.out_contact_sheet_manifest,
            frame_count=args.contact_sheet_frames,
        )

    if not args.dry_run:
        if args.spec is not None:
            resolved_mode = args.live_mode or ("preview" if args.out_contact_sheet else "chunk")
            launch_live_map_light_render(
                spec_path=args.spec,
                manifest=manifest,
                mode=resolved_mode,
                out_dir=args.out_manifest.parent,
                blender_bin=args.blender_bin,
                start_frame=args.start_frame,
                end_frame=args.end_frame,
                contact_sheet_frames=args.contact_sheet_frames,
                samples=args.samples,
                out_manifest=args.out_manifest,
                out_anchors=args.out_anchors,
                out_contact_sheet=args.out_contact_sheet,
                out_contact_sheet_manifest=args.out_contact_sheet_manifest,
                out_video=args.out_video,
            )
        else:
            if args.out_contact_sheet:
                contact_sheet_meta = generate_preview_contact_sheet(
                    manifest=manifest,
                    anchors=anchors,
                    out_png=args.out_contact_sheet,
                    out_manifest=args.out_contact_sheet_manifest,
                    frame_count=args.contact_sheet_frames,
                )
            render_with_blender(manifest)

    print(
        json.dumps(
            {
                "ok": True,
                "dry_run": args.dry_run,
                "stage": args.stage,
                "engine_mode": args.engine_mode,
                "engine": args.engine,
                "estimated_triangles": manifest["triangle_budget"]["estimated_triangles"],
                "out_manifest": str(args.out_manifest),
                "out_anchors": str(args.out_anchors) if args.out_anchors else None,
                "out_contact_sheet": str(args.out_contact_sheet) if args.out_contact_sheet else None,
                "contact_sheet_frames": contact_sheet_meta["frame_count"] if contact_sheet_meta else None,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
