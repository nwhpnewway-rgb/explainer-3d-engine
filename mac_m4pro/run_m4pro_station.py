#!/usr/bin/env python3
"""Stateless On-Demand Apple Silicon Mac mini M4 Pro Render Station CLI.

Pure Python 3.12 stdlib runner (0% daemons, 0% cron, 0% VPS storage) supporting:
  - Track 1 (MAP_LIGHT): ~5-15 min/ep on M4 Pro Metal (BLENDER_EEVEE_NEXT)
  - Track 2 (XRAY_CUTAWAY_M4PRO): ~15-40 min/ep default BLENDER_EEVEE_NEXT (Metal),
    or optional --cycles-metal (32-64 samples + OpenImageDenoise) for overnight runs.

Stages:
  - preview : 6-9 frame 360p contact sheet QA gate
  - clean   : 1080x1920 @ 30fps 0%-text Clean Master -> upload & verify in 04_RENDERS_CLEAN
  - post    : Bilingual FINAL_EN.mp4 + FINAL_VN.mp4 (-14.1 LUFS) via render_hud_sub_tts.py
              -> upload & verify in 05_PRODUCTS_FINAL
  - all     : preview -> clean -> post

All scratch data stays isolated inside /tmp/explainer3d_m4pro_<job>/ and is always
deleted in `finally` unless `--keep-scratch` is explicitly passed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
BLUEPRINT_ROOT = SCRIPT_DIR.parent
REPO_ROOT = BLUEPRINT_ROOT.parent

DEFAULT_BLENDER_APP_BIN = "/Applications/Blender.app/Contents/MacOS/Blender"
DEFAULT_TARGET_LUFS = -14.1
MIN_CONTACT_SHEET_FRAMES = 6
MAX_CONTACT_SHEET_FRAMES = 9
MIN_CYCLES_SAMPLES = 32
MAX_CYCLES_SAMPLES = 64
MAP_LIGHT_MAX_TRIANGLES = 20_000
XRAY_M4PRO_MAX_TRIANGLES = 150_000

ENV_RCLONE_REMOTE = "EXPLAINER3D_RCLONE_REMOTE"
ENV_DRIVE_SPECS_FOLDER_ID = "EXPLAINER3D_DRIVE_SPECS_FOLDER_ID"
ENV_DRIVE_VAULT_FOLDER_ID = "EXPLAINER3D_DRIVE_VAULT_FOLDER_ID"
ENV_DRIVE_CLEAN_FOLDER_ID = "EXPLAINER3D_DRIVE_CLEAN_FOLDER_ID"
ENV_DRIVE_FINAL_FOLDER_ID = "EXPLAINER3D_DRIVE_FINAL_FOLDER_ID"
ENV_BLENDER_BIN = "EXPLAINER3D_BLENDER_BIN"


def _load_post_module():
    mod_path = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
    spec = importlib.util.spec_from_file_location("render_hud_sub_tts", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load post module at {mod_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def detect_track_profile(spec: dict[str, Any]) -> str:
    """Identify whether a director spec targets Track 1 (MAP_LIGHT), Track 2 (XRAY_CUTAWAY_M4PRO), or STANDARD."""
    rc = spec.get("render_config") or {}
    if spec.get("style") == "XRAY_CUTAWAY_M4PRO" or rc.get("engine_mode") == "XRAY_CUTAWAY_M4PRO":
        return "XRAY_CUTAWAY_M4PRO"
    if spec.get("style") == "MAP_LIGHT" or rc.get("engine_mode") == "MAP_LIGHT":
        return "MAP_LIGHT"
    return "STANDARD"


def resolve_m4pro_render_profile(
    spec: dict[str, Any],
    cycles_metal: bool = False,
    cycles_samples: int = 48,
) -> dict[str, Any]:
    """Resolve Apple Silicon M4 Pro Metal render settings from spec + CLI overrides."""
    if not (MIN_CYCLES_SAMPLES <= cycles_samples <= MAX_CYCLES_SAMPLES):
        raise ValueError(
            f"--cycles-samples must be between {MIN_CYCLES_SAMPLES} and {MAX_CYCLES_SAMPLES}, got {cycles_samples}"
        )

    track = detect_track_profile(spec)
    rc = spec.get("render_config") or {}
    spec_engine = str(rc.get("engine", ""))
    use_cycles = bool(cycles_metal or spec_engine == "BLENDER_CYCLES_METAL")

    if track == "XRAY_CUTAWAY_M4PRO":
        spec_samples = rc.get("cycles_samples")
        effective_samples = (
            int(spec_samples)
            if (not cycles_metal and isinstance(spec_samples, int) and MIN_CYCLES_SAMPLES <= spec_samples <= MAX_CYCLES_SAMPLES)
            else cycles_samples
        )
        max_tris = min(int(rc.get("max_triangles", XRAY_M4PRO_MAX_TRIANGLES)), XRAY_M4PRO_MAX_TRIANGLES)
        stage_script = str(BLUEPRINT_ROOT / "templates" / "xray_cutaway_stage_builder.py")
        if use_cycles:
            return {
                "track": track,
                "blender_engine": "CYCLES",
                "profile_engine_label": "BLENDER_CYCLES_METAL",
                "gpu_backend": "METAL",
                "cycles_samples": effective_samples,
                "oidn_denoise": True,
                "max_triangles": max_tris,
                "estimated_minutes_per_episode": "60-150 (overnight)",
                "stage_script": stage_script,
            }
        return {
            "track": track,
            "blender_engine": "BLENDER_EEVEE_NEXT",
            "profile_engine_label": "BLENDER_EEVEE_NEXT_METAL",
            "gpu_backend": "METAL",
            "cycles_samples": None,
            "oidn_denoise": False,
            "max_triangles": max_tris,
            "estimated_minutes_per_episode": "15-40",
            "stage_script": stage_script,
        }

    # Track 1 (MAP_LIGHT) or STANDARD executed on Apple Silicon M4 Pro
    max_tris = (
        min(int(rc.get("max_triangles", MAP_LIGHT_MAX_TRIANGLES)), MAP_LIGHT_MAX_TRIANGLES)
        if track == "MAP_LIGHT"
        else int(rc.get("max_triangles", 50_000))
    )
    stage_script = str(BLUEPRINT_ROOT / "stages" / "build_stages.py")
    if use_cycles:
        return {
            "track": track,
            "blender_engine": "CYCLES",
            "profile_engine_label": "BLENDER_CYCLES_METAL",
            "gpu_backend": "METAL",
            "cycles_samples": cycles_samples,
            "oidn_denoise": True,
            "max_triangles": max_tris,
            "estimated_minutes_per_episode": "15-30",
            "stage_script": stage_script,
        }
    return {
        "track": track,
        "blender_engine": "BLENDER_EEVEE_NEXT",
        "profile_engine_label": "BLENDER_EEVEE_NEXT_METAL",
        "gpu_backend": "METAL",
        "cycles_samples": None,
        "oidn_denoise": False,
        "max_triangles": max_tris,
        "estimated_minutes_per_episode": "5-15",
        "stage_script": stage_script,
    }


def _find_tool(
    name: str,
    explicit: str | None,
    local_bin_dir: Path,
    default_fallback: str | None = None,
) -> dict[str, Any]:
    if explicit:
        p = Path(explicit).expanduser()
        return {"path": str(p), "exists": p.exists(), "source": "explicit"}
    local_candidate = local_bin_dir / name
    if local_candidate.exists():
        return {"path": str(local_candidate), "exists": True, "source": "local_bin"}
    which_hit = shutil.which(name)
    if which_hit:
        return {"path": which_hit, "exists": True, "source": "PATH"}
    fallback = default_fallback or str(local_candidate)
    return {"path": fallback, "exists": Path(fallback).exists(), "source": "default_expected"}


def resolve_tool_paths(
    home_dir: Path | None = None,
    blender_bin: str | None = None,
    rclone_bin: str | None = None,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
    qa_script: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Resolve local tool binaries prioritizing ~/.local/bin and /Applications/Blender.app."""
    home = (home_dir or Path.home()).expanduser()
    local_bin = home / ".local" / "bin"
    env_blender = blender_bin or os.environ.get(ENV_BLENDER_BIN)
    blender_resolved = _find_tool(
        "blender",
        explicit=env_blender,
        local_bin_dir=local_bin,
        default_fallback=DEFAULT_BLENDER_APP_BIN,
    )
    if not env_blender and Path(DEFAULT_BLENDER_APP_BIN).exists():
        blender_resolved = {
            "path": DEFAULT_BLENDER_APP_BIN,
            "exists": True,
            "source": "mac_applications",
        }

    qa_candidate = Path(qa_script) if qa_script else (REPO_ROOT / "scripts" / "pre_render_qa.py")
    return {
        "blender": blender_resolved,
        "rclone": _find_tool("rclone", rclone_bin, local_bin),
        "ffmpeg": _find_tool("ffmpeg", ffmpeg_bin, local_bin),
        "ffprobe": _find_tool("ffprobe", ffprobe_bin, local_bin),
        "python3": {"path": sys.executable, "exists": Path(sys.executable).exists(), "source": "runtime"},
        "qa_script": {"path": str(qa_candidate), "exists": qa_candidate.exists(), "source": "repo"},
    }


def _parse_iso_utc(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def select_newest_drive_entry(
    entries: list[dict[str, Any]],
    target_name: str,
) -> tuple[dict[str, Any], list[str]]:
    """Deterministically select the newest ModTime entry when duplicate filenames exist in Drive."""
    matches = [
        item
        for item in entries
        if not item.get("IsDir", False) and str(item.get("Name", "")) == target_name
    ]
    if not matches:
        raise FileNotFoundError(
            f"Drive file '{target_name}' not found in folder listing ({len(entries)} total entries)."
        )

    def _sort_key(item: dict[str, Any]) -> tuple[datetime, str]:
        mod_raw = str(item.get("ModTime", "1970-01-01T00:00:00Z"))
        try:
            mod_dt = _parse_iso_utc(mod_raw)
        except ValueError:
            mod_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
        return (mod_dt, str(item.get("ID", "")))

    ordered = sorted(matches, key=_sort_key, reverse=True)
    chosen = ordered[0]
    warnings: list[str] = []
    if len(ordered) > 1:
        summary = ", ".join(
            f"id={item.get('ID', 'unknown')} ModTime={item.get('ModTime', 'unknown')}"
            for item in ordered
        )
        msg = (
            f"Duplicate filename '{target_name}' detected in Drive folder ({len(ordered)} copies: "
            f"{summary}). Deterministically selected newest ModTime: "
            f"id={chosen.get('ID', 'unknown')} ModTime={chosen.get('ModTime', 'unknown')}."
        )
        warnings.append(msg)
    return chosen, warnings


def _normalize_rclone_remote(remote: str) -> str:
    cleaned = remote.strip()
    if cleaned and not cleaned.endswith(":"):
        cleaned += ":"
    return cleaned


def _rclone_lsjson_folder(
    rclone_bin: str,
    rclone_remote: str,
    folder_id: str,
    include_hashes: bool = False,
) -> list[dict[str, Any]]:
    cmd = [
        rclone_bin,
        "lsjson",
        _normalize_rclone_remote(rclone_remote),
        "--drive-root-folder-id",
        folder_id,
    ]
    if include_hashes:
        cmd.append("--hash")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"rclone lsjson failed ({proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout or "[]")


def fetch_spec_from_drive(
    rclone_bin: str,
    rclone_remote: str,
    dest_path: Path,
    specs_folder_id: str | None = None,
    drive_spec_id: str | None = None,
    drive_spec_name: str | None = None,
) -> tuple[Path, dict[str, Any], list[str]]:
    """Download director.json from Drive 03_WORK_SPECS by ID or filename (newest ModTime on duplicates)."""
    remote = _normalize_rclone_remote(rclone_remote)
    if not remote:
        raise ValueError(
            f"Drive spec fetch requires --rclone-remote or {ENV_RCLONE_REMOTE} environment variable."
        )
    warnings: list[str] = []
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    if drive_spec_id:
        cmd = [
            rclone_bin,
            "backend",
            "copyid",
            remote,
            drive_spec_id,
            str(dest_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"rclone backend copyid failed for id={drive_spec_id}: {proc.stderr.strip()}"
            )
        return dest_path, {"mode": "drive_spec_id", "file_id": drive_spec_id, "command": cmd}, warnings

    if not drive_spec_name:
        raise ValueError("Either drive_spec_id or drive_spec_name must be provided.")
    if not specs_folder_id:
        raise ValueError(
            f"--drive-spec-name requires --drive-specs-folder-id or {ENV_DRIVE_SPECS_FOLDER_ID}."
        )

    entries = _rclone_lsjson_folder(rclone_bin, remote, specs_folder_id)
    chosen, dup_warnings = select_newest_drive_entry(entries, drive_spec_name)
    warnings.extend(dup_warnings)
    for w in dup_warnings:
        print(f"[WARNING] {w}", file=sys.stderr)

    chosen_id = str(chosen.get("ID", ""))
    if chosen_id:
        cmd = [rclone_bin, "backend", "copyid", remote, chosen_id, str(dest_path)]
    else:
        cmd = [
            rclone_bin,
            "copyto",
            f"{remote}{drive_spec_name}",
            str(dest_path),
            "--drive-root-folder-id",
            specs_folder_id,
        ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed downloading Drive spec '{drive_spec_name}' (id={chosen_id}): {proc.stderr.strip()}"
        )
    return (
        dest_path,
        {
            "mode": "drive_spec_name",
            "name": drive_spec_name,
            "selected_file_id": chosen_id,
            "selected_mod_time": chosen.get("ModTime"),
            "command": cmd,
        },
        warnings,
    )


def plan_vault_asset_fetches(
    spec: dict[str, Any],
    scratch_dir: Path,
    rclone_bin: str,
    rclone_remote: str,
    vault_folder_id: str | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic .glb asset fetch commands from 02_3D_ASSET_VAULT for Track 2 specs."""
    rc = spec.get("render_config") or {}
    refs = rc.get("asset_vault_refs") or []
    if not refs:
        return []

    remote = _normalize_rclone_remote(rclone_remote) if rclone_remote else "<RCLONE_REMOTE>:"
    assets_dir = scratch_dir / "assets"
    plans: list[dict[str, Any]] = []
    for ref in refs:
        fname = str(ref["filename"])
        folder_id = vault_folder_id or str(ref.get("vault_folder_id") or "")
        local_target = assets_dir / fname
        cmd = [
            rclone_bin,
            "copyto",
            f"{remote}{fname}",
            str(local_target),
            "--drive-root-folder-id",
            folder_id or "<DRIVE_VAULT_FOLDER_ID>",
        ]
        plans.append(
            {
                "asset_id": ref["asset_id"],
                "filename": fname,
                "license": ref["license"],
                "tris": int(ref["tris"]),
                "vault_folder_id": folder_id,
                "local_path": str(local_target),
                "command": cmd,
            }
        )
    return plans


def execute_vault_asset_fetches(asset_plans: list[dict[str, Any]]) -> None:
    """Execute planned .glb fetches into scratch and verify non-empty local files."""
    for item in asset_plans:
        local_path = Path(item["local_path"])
        local_path.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(item["command"], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Failed fetching asset '{item['filename']}' from asset vault: {proc.stderr.strip()}"
            )
        if not local_path.exists() or local_path.stat().st_size <= 0:
            raise RuntimeError(f"Fetched asset '{local_path}' is missing or empty.")


def run_pre_render_qa_gate(spec_path: Path, qa_script: Path) -> dict[str, Any]:
    """Fail-closed Pre-Render QA Gate via scripts/pre_render_qa.py."""
    if not qa_script.exists():
        raise FileNotFoundError(f"Pre-Render QA script not found at {qa_script}")
    cmd = [sys.executable, str(qa_script), "--spec", str(spec_path), "--json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Pre-Render QA Gate produced invalid JSON (rc={proc.returncode}): "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        ) from exc
    if proc.returncode != 0 or not report.get("ok"):
        err_lines = "; ".join(report.get("errors") or ["unknown QA error"])
        raise RuntimeError(
            f"Pre-Render QA Gate FAILED for {spec_path.name} ({report.get('error_count', 1)} errors): {err_lines}"
        )
    return report


def _sha256_and_md5(path: Path) -> tuple[str, str]:
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            sha.update(chunk)
            md5.update(chunk)
    return sha.hexdigest(), md5.hexdigest()


def verify_drive_upload(
    rclone_bin: str,
    rclone_remote: str,
    folder_id: str,
    remote_filename: str,
    local_file: Path,
) -> dict[str, Any]:
    """Verify uploaded Drive file via rclone lsjson size and MD5 hash check."""
    expected_size = local_file.stat().st_size
    _, expected_md5 = _sha256_and_md5(local_file)
    entries = _rclone_lsjson_folder(
        rclone_bin=rclone_bin,
        rclone_remote=rclone_remote,
        folder_id=folder_id,
        include_hashes=True,
    )
    entry, _ = select_newest_drive_entry(entries, remote_filename)
    remote_size = int(entry.get("Size", -1))
    if remote_size != expected_size:
        raise RuntimeError(
            f"Drive upload size mismatch for '{remote_filename}': local={expected_size}, remote={remote_size}"
        )
    remote_md5 = str((entry.get("Hashes") or {}).get("md5") or "").lower()
    if remote_md5 and remote_md5 != expected_md5.lower():
        raise RuntimeError(
            f"Drive upload MD5 mismatch for '{remote_filename}': local={expected_md5}, remote={remote_md5}"
        )
    return {
        "verified": True,
        "remote_filename": remote_filename,
        "drive_file_id": entry.get("ID"),
        "size_bytes": remote_size,
        "md5_matched": bool(remote_md5 and remote_md5 == expected_md5.lower()),
    }


def upload_and_verify_file(
    rclone_bin: str,
    rclone_remote: str,
    folder_id: str,
    local_file: Path,
    remote_filename: str | None = None,
) -> dict[str, Any]:
    """Upload a local artifact via rclone copyto and immediately verify via rclone lsjson."""
    remote = _normalize_rclone_remote(rclone_remote)
    if not remote or not folder_id:
        raise ValueError("Both rclone_remote and target Drive folder_id are required for upload.")
    target_name = remote_filename or local_file.name
    cmd = [
        rclone_bin,
        "copyto",
        str(local_file),
        f"{remote}{target_name}",
        "--drive-root-folder-id",
        folder_id,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"rclone copyto failed for {target_name}: {proc.stderr.strip()}")
    return verify_drive_upload(
        rclone_bin=rclone_bin,
        rclone_remote=remote,
        folder_id=folder_id,
        remote_filename=target_name,
        local_file=local_file,
    )


def build_stage_commands(
    spec: dict[str, Any],
    spec_path: Path,
    render_profile: dict[str, Any],
    tools: dict[str, dict[str, Any]],
    scratch_dir: Path,
    stages: list[str],
    contact_sheet_frames: int,
    rclone_remote: str,
    clean_folder_id: str,
    final_folder_id: str,
    vault_folder_id: str | None,
) -> dict[str, Any]:
    """Build the complete stage execution plan (commands, artifacts, uploads) without executing side effects."""
    spec_id = str(spec["spec_id"])
    rc = spec.get("render_config") or {}
    stage_name = str(rc.get("stage", "map_to_3d_geo"))
    fps = int(rc.get("fps", 30))
    duration = float(spec.get("target_duration_sec", 52.0))
    aspect = str(spec.get("aspect_ratio", "9:16"))
    blender_bin = tools["blender"]["path"]
    ffmpeg_bin = tools["ffmpeg"]["path"]
    rclone_bin = tools["rclone"]["path"]
    remote_label = _normalize_rclone_remote(rclone_remote) if rclone_remote else "<RCLONE_REMOTE>:"

    preview_dir = scratch_dir / "preview"
    clean_dir = scratch_dir / "clean"
    post_dir = scratch_dir / "post"

    clean_mp4 = clean_dir / f"{spec_id}_clean_master_0pct_text.mp4"
    anchors_json = clean_dir / "projected_anchors.json"
    contact_sheet_png = preview_dir / f"{spec_id}_contact_sheet_360p.png"
    contact_sheet_manifest = preview_dir / "contact_sheet_manifest.json"
    stage_manifest = clean_dir / "stage_manifest.json"

    asset_fetches = (
        plan_vault_asset_fetches(spec, scratch_dir, rclone_bin, rclone_remote, vault_folder_id)
        if any(s in ("preview", "clean") for s in stages)
        else []
    )

    plan_stages: dict[str, Any] = {}

    if "preview" in stages:
        if render_profile["track"] == "XRAY_CUTAWAY_M4PRO":
            preview_cmd = [
                blender_bin,
                "-b",
                "--python",
                render_profile["stage_script"],
                "--",
                "--spec",
                str(spec_path),
                "--assets-dir",
                str(scratch_dir / "assets"),
                "--engine",
                render_profile["blender_engine"],
                "--gpu-backend",
                render_profile["gpu_backend"],
                "--mode",
                "preview",
                "--contact-sheet-frames",
                str(contact_sheet_frames),
                "--out-manifest",
                str(preview_dir / "stage_manifest.json"),
                "--out-anchors",
                str(preview_dir / "projected_anchors.json"),
                "--out-contact-sheet",
                str(contact_sheet_png),
                "--out-contact-sheet-manifest",
                str(contact_sheet_manifest),
            ]
        else:
            preview_cmd = [
                blender_bin,
                "-b",
                "--python",
                render_profile["stage_script"],
                "--",
                "--stage",
                stage_name,
                "--engine-mode",
                "MAP_LIGHT" if render_profile["track"] == "MAP_LIGHT" else "STANDARD",
                "--engine",
                str(rc.get("engine", "BLENDER_WORKBENCH")),
                "--max-triangles",
                str(render_profile["max_triangles"]),
                "--aspect",
                aspect,
                "--fps",
                str(fps),
                "--duration",
                str(duration),
                "--spec-id",
                spec_id,
                "--contact-sheet-frames",
                str(contact_sheet_frames),
                "--out-manifest",
                str(preview_dir / "stage_manifest.json"),
                "--out-anchors",
                str(preview_dir / "projected_anchors.json"),
                "--out-contact-sheet",
                str(contact_sheet_png),
                "--out-contact-sheet-manifest",
                str(contact_sheet_manifest),
            ]
        plan_stages["preview"] = {
            "resolution": "360p",
            "contact_sheet_frames": contact_sheet_frames,
            "output_png": str(contact_sheet_png),
            "output_manifest": str(contact_sheet_manifest),
            "blender_command": preview_cmd,
        }

    if "clean" in stages:
        if render_profile["track"] == "XRAY_CUTAWAY_M4PRO":
            clean_cmd = [
                blender_bin,
                "-b",
                "--python",
                render_profile["stage_script"],
                "--",
                "--spec",
                str(spec_path),
                "--assets-dir",
                str(scratch_dir / "assets"),
                "--engine",
                render_profile["blender_engine"],
                "--gpu-backend",
                render_profile["gpu_backend"],
                "--mode",
                "clean",
                "--out-manifest",
                str(stage_manifest),
                "--out-anchors",
                str(anchors_json),
                "--out-video",
                str(clean_mp4),
            ]
            if render_profile["cycles_samples"] is not None:
                clean_cmd.extend(["--cycles-samples", str(render_profile["cycles_samples"])])
        else:
            clean_cmd = [
                blender_bin,
                "-b",
                "--python",
                render_profile["stage_script"],
                "--",
                "--stage",
                stage_name,
                "--engine-mode",
                "MAP_LIGHT" if render_profile["track"] == "MAP_LIGHT" else "STANDARD",
                "--engine",
                str(rc.get("engine", "BLENDER_CYCLES_CPU_DENOISE")),
                "--max-triangles",
                str(render_profile["max_triangles"]),
                "--aspect",
                aspect,
                "--fps",
                str(fps),
                "--duration",
                str(duration),
                "--spec-id",
                spec_id,
                "--out-manifest",
                str(stage_manifest),
                "--out-anchors",
                str(anchors_json),
            ]
        upload_cmd = [
            rclone_bin,
            "copyto",
            str(clean_mp4),
            f"{remote_label}{clean_mp4.name}",
            "--drive-root-folder-id",
            clean_folder_id or "<DRIVE_CLEAN_FOLDER_ID>",
        ]
        plan_stages["clean"] = {
            "resolution": "1080x1920" if aspect == "9:16" else "1920x1080",
            "fps": fps,
            "clean_master_zero_text": True,
            "output_video": str(clean_mp4),
            "output_anchors": str(anchors_json),
            "blender_command": clean_cmd,
            "upload_command": upload_cmd,
            "upload_folder_id": clean_folder_id or None,
        }

    if "post" in stages:
        post_mod = _load_post_module()
        exports: dict[str, Any] = {}
        for lang in ("en", "vi"):
            if lang not in (spec.get("languages") or []):
                continue
            out_name = post_mod.canonical_final_video_name(lang)
            lang_dir = post_dir / lang
            post_plan = post_mod.build_post_plan(
                spec=spec,
                anchors=None,
                lang=lang,
                clean_master_path=str(clean_mp4),
                target_lufs=DEFAULT_TARGET_LUFS,
                output_video_name=str(post_dir / out_name),
            )
            ass_preview = post_mod.build_active_word_ass(
                spec=spec,
                lang=lang,
                canvas_width=post_plan["canvas"]["width"],
                canvas_height=post_plan["canvas"]["height"],
            )
            ffmpeg_cmd = list(post_plan["ffmpeg_command"])
            ffmpeg_cmd[0] = ffmpeg_bin
            tts_wav = str(lang_dir / f"tts_{lang}.wav")
            ass_path = str(lang_dir / f"subtitles_{lang}.ass")
            ffmpeg_cmd[5] = tts_wav
            ffmpeg_cmd[7] = f"[0:v]ass={ass_path}[vout];[1:a]{post_plan['loudnorm_filter']}[aout]"

            remote_final_name = f"{spec_id}_{out_name}"
            upload_cmd = [
                rclone_bin,
                "copyto",
                str(post_dir / out_name),
                f"{remote_label}{remote_final_name}",
                "--drive-root-folder-id",
                final_folder_id or "<DRIVE_FINAL_FOLDER_ID>",
            ]
            exports[lang] = {
                "canonical_name": out_name,
                "remote_filename": remote_final_name,
                "local_video": str(post_dir / out_name),
                "subtitles_ass": ass_path,
                "ass_dialogue_lines": sum(
                    1 for line in ass_preview.splitlines() if line.startswith("Dialogue:")
                ),
                "tts_wav": tts_wav,
                "audio_target_lufs": post_plan["audio_target_lufs"],
                "loudnorm_filter": post_plan["loudnorm_filter"],
                "narration_segment_count": len(post_plan["narration_segments"]),
                "ffmpeg_command": ffmpeg_cmd,
                "upload_command": upload_cmd,
                "upload_folder_id": final_folder_id or None,
            }
        plan_stages["post"] = {
            "audio_target_lufs": DEFAULT_TARGET_LUFS,
            "font_family": rc.get("font_family", "Be Vietnam Pro"),
            "subtitle_anchor_height_pct": 65,
            "subtitle_margin_v_pct": 35,
            "exports": exports,
        }

    return {
        "asset_fetches": asset_fetches,
        "stages": plan_stages,
    }


def _run_checked(cmd: list[str], label: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{label} failed (rc={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc


def run_station(args: argparse.Namespace) -> dict[str, Any]:
    """Execute or dry-run the stateless Mac mini M4 Pro render station."""
    if not (MIN_CONTACT_SHEET_FRAMES <= args.contact_sheet_frames <= MAX_CONTACT_SHEET_FRAMES):
        raise ValueError(
            f"--contact-sheet-frames must be {MIN_CONTACT_SHEET_FRAMES}-{MAX_CONTACT_SHEET_FRAMES}, "
            f"got {args.contact_sheet_frames}"
        )

    stages = ["preview", "clean", "post"] if args.stage == "all" else [args.stage]
    job_id = uuid.uuid4().hex[:10]
    scratch_dir = Path(
        tempfile.mkdtemp(prefix=f"explainer3d_m4pro_{job_id}_", dir=args.scratch_root)
    )
    scratch_cleaned = False
    warnings: list[str] = []

    rclone_remote = args.rclone_remote or os.environ.get(ENV_RCLONE_REMOTE, "")
    specs_folder_id = args.drive_specs_folder_id or os.environ.get(ENV_DRIVE_SPECS_FOLDER_ID, "")
    vault_folder_id = args.drive_vault_folder_id or os.environ.get(ENV_DRIVE_VAULT_FOLDER_ID, "")
    clean_folder_id = args.drive_clean_folder_id or os.environ.get(ENV_DRIVE_CLEAN_FOLDER_ID, "")
    final_folder_id = args.drive_final_folder_id or os.environ.get(ENV_DRIVE_FINAL_FOLDER_ID, "")

    tools = resolve_tool_paths(
        blender_bin=args.blender_bin,
        rclone_bin=args.rclone_bin,
        ffmpeg_bin=args.ffmpeg_bin,
        ffprobe_bin=args.ffprobe_bin,
        qa_script=args.qa_script,
    )

    try:
        spec_file = args.spec_file or args.spec_pos
        spec_source_meta: dict[str, Any]
        if spec_file:
            spec_path = Path(spec_file).expanduser().resolve()
            if not spec_path.exists():
                raise FileNotFoundError(f"Spec file not found: {spec_path}")
            spec_source_meta = {"mode": "local_spec_file", "path": str(spec_path)}
        elif args.dry_run:
            raise ValueError(
                "In --dry-run mode, pass --spec-file <local_director.json> so zero network calls are executed."
            )
        else:
            dest_spec = scratch_dir / "director.json"
            spec_path, spec_source_meta, fetch_warnings = fetch_spec_from_drive(
                rclone_bin=tools["rclone"]["path"],
                rclone_remote=rclone_remote,
                dest_path=dest_spec,
                specs_folder_id=specs_folder_id or None,
                drive_spec_id=args.drive_spec_id,
                drive_spec_name=args.drive_spec_name,
            )
            warnings.extend(fetch_warnings)

        # 1. Fail-closed Pre-Render QA Gate (always runs before any render/plan)
        qa_report = run_pre_render_qa_gate(spec_path, Path(tools["qa_script"]["path"]))
        spec = json.loads(spec_path.read_text(encoding="utf-8"))

        # 2. Resolve Apple Silicon M4 Pro Metal profile
        render_profile = resolve_m4pro_render_profile(
            spec=spec,
            cycles_metal=args.cycles_metal,
            cycles_samples=args.cycles_samples,
        )

        # 3. Build deterministic stage plan
        execution_plan = build_stage_commands(
            spec=spec,
            spec_path=spec_path,
            render_profile=render_profile,
            tools=tools,
            scratch_dir=scratch_dir,
            stages=stages,
            contact_sheet_frames=args.contact_sheet_frames,
            rclone_remote=rclone_remote,
            clean_folder_id=clean_folder_id,
            final_folder_id=final_folder_id,
            vault_folder_id=vault_folder_id or None,
        )

        executed_results: dict[str, Any] = {}
        if not args.dry_run:
            # Verify required binaries before live execution
            if any(s in ("preview", "clean") for s in stages) and not tools["blender"]["exists"]:
                raise FileNotFoundError(
                    f"Blender binary not found at '{tools['blender']['path']}'. "
                    "Install Apple Silicon /Applications/Blender.app (4.2 LTS or 4.3+) or pass --blender-bin."
                )
            if execution_plan["asset_fetches"]:
                execute_vault_asset_fetches(execution_plan["asset_fetches"])

            if "preview" in stages:
                preview_cfg = execution_plan["stages"]["preview"]
                Path(preview_cfg["output_png"]).parent.mkdir(parents=True, exist_ok=True)
                _run_checked(preview_cfg["blender_command"], "preview Blender render")
                executed_results["preview"] = {
                    "ok": True,
                    "output_png": preview_cfg["output_png"],
                }

            if "clean" in stages:
                clean_cfg = execution_plan["stages"]["clean"]
                Path(clean_cfg["output_video"]).parent.mkdir(parents=True, exist_ok=True)
                _run_checked(clean_cfg["blender_command"], "clean Master Blender render")
                upload_verify = upload_and_verify_file(
                    rclone_bin=tools["rclone"]["path"],
                    rclone_remote=rclone_remote,
                    folder_id=clean_folder_id,
                    local_file=Path(clean_cfg["output_video"]),
                )
                executed_results["clean"] = {
                    "ok": True,
                    "upload_verification": upload_verify,
                }

            if "post" in stages:
                post_mod = _load_post_module()
                post_cfg = execution_plan["stages"]["post"]
                post_verifications: dict[str, Any] = {}
                for lang, exp in post_cfg["exports"].items():
                    ass_path = Path(exp["subtitles_ass"])
                    ass_path.parent.mkdir(parents=True, exist_ok=True)
                    ass_text = post_mod.build_active_word_ass(spec=spec, lang=lang)
                    ass_path.write_text(ass_text, encoding="utf-8")
                    if not Path(exp["tts_wav"]).exists():
                        raise FileNotFoundError(
                            f"Missing TTS WAV '{exp['tts_wav']}'; synthesize voice track in isolated uv venv before muxing."
                        )
                    _run_checked(exp["ffmpeg_command"], f"post ffmpeg mux ({lang})")
                    post_verifications[lang] = upload_and_verify_file(
                        rclone_bin=tools["rclone"]["path"],
                        rclone_remote=rclone_remote,
                        folder_id=final_folder_id,
                        local_file=Path(exp["local_video"]),
                        remote_filename=exp["remote_filename"],
                    )
                executed_results["post"] = {
                    "ok": True,
                    "upload_verifications": post_verifications,
                }

        result: dict[str, Any] = {
            "ok": True,
            "dry_run": bool(args.dry_run),
            "job_id": job_id,
            "host_platform": {
                "system": platform.system(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            "spec_id": spec["spec_id"],
            "spec_source": spec_source_meta,
            "storage_policy": spec.get("storage_policy"),
            "qa_gate": {
                "ok": qa_report["ok"],
                "error_count": qa_report["error_count"],
                "checks": qa_report["checks"],
            },
            "render_profile": render_profile,
            "stages_requested": stages,
            "tools": tools,
            "scratch_dir": str(scratch_dir),
            "keep_scratch": bool(args.keep_scratch),
            "scratch_cleaned": False,
            "execution_plan": execution_plan,
            "executed": executed_results,
            "warnings": warnings,
        }
        return result
    finally:
        if not args.keep_scratch and scratch_dir.exists():
            shutil.rmtree(scratch_dir, ignore_errors=True)
            scratch_cleaned = not scratch_dir.exists()
        # Attach cleanup flag if result already created in local scope
        if "result" in locals():
            result["scratch_cleaned"] = scratch_cleaned


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stateless On-Demand Apple Silicon Mac mini M4 Pro Render Station CLI (0% VPS, 0% cron)"
    )
    parser.add_argument(
        "spec_pos",
        nargs="?",
        default=None,
        help="Optional positional path to local director.json (alternative to --spec-file)",
    )
    src = parser.add_mutually_exclusive_group(required=False)
    src.add_argument("--spec-file", type=str, help="Path to local director.json")
    src.add_argument("--drive-spec-id", type=str, help="Google Drive file ID of director.json")
    src.add_argument(
        "--drive-spec-name",
        type=str,
        help="Filename in 03_WORK_SPECS (deterministically selects newest ModTime on duplicates)",
    )

    parser.add_argument(
        "--stage",
        default="all",
        choices=("preview", "clean", "post", "all"),
        help="Execution stage: preview (6-9f 360p), clean (1080p), post (EN+VN -14.1 LUFS), or all",
    )
    parser.add_argument(
        "--cycles-metal",
        action="store_true",
        help="Use Blender Cycles Metal + OpenImageDenoise (32-64 samples, overnight quality)",
    )
    parser.add_argument(
        "--cycles-samples",
        type=int,
        default=48,
        help="Cycles Metal sample count when --cycles-metal is enabled (32-64, default 48)",
    )
    parser.add_argument(
        "--contact-sheet-frames",
        type=int,
        default=9,
        help="Preview 360p contact sheet frame count (6-9, default 9)",
    )
    parser.add_argument("--rclone-remote", default="", help=f"rclone remote name (or env {ENV_RCLONE_REMOTE})")
    parser.add_argument("--drive-specs-folder-id", default="", help=f"03_WORK_SPECS folder ID (or env {ENV_DRIVE_SPECS_FOLDER_ID})")
    parser.add_argument("--drive-vault-folder-id", default="", help=f"02_3D_ASSET_VAULT folder ID (or env {ENV_DRIVE_VAULT_FOLDER_ID})")
    parser.add_argument("--drive-clean-folder-id", default="", help=f"04_RENDERS_CLEAN folder ID (or env {ENV_DRIVE_CLEAN_FOLDER_ID})")
    parser.add_argument("--drive-final-folder-id", default="", help=f"05_PRODUCTS_FINAL folder ID (or env {ENV_DRIVE_FINAL_FOLDER_ID})")
    parser.add_argument("--blender-bin", default=None, help="Path to Blender binary")
    parser.add_argument("--rclone-bin", default=None, help="Path to rclone binary")
    parser.add_argument("--ffmpeg-bin", default=None, help="Path to ffmpeg binary")
    parser.add_argument("--ffprobe-bin", default=None, help="Path to ffprobe binary")
    parser.add_argument("--qa-script", default=None, help="Path to scripts/pre_render_qa.py")
    parser.add_argument("--scratch-root", default="/tmp", help="Parent directory for isolated scratch folder")
    parser.add_argument("--keep-scratch", action="store_true", help="Keep /tmp/explainer3d_m4pro_<job>/ after run")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run fail-closed QA gate, resolve tools/commands, and print execution plan without Blender or network calls",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    provided = [
        bool(args.spec_pos),
        bool(args.spec_file),
        bool(args.drive_spec_id),
        bool(args.drive_spec_name),
    ]
    if sum(provided) != 1:
        parser.error("Provide exactly one spec source: positional path, --spec-file, --drive-spec-id, or --drive-spec-name")
    try:
        report = run_station(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
