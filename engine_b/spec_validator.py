#!/usr/bin/env python3
"""Strict pure-stdlib validator for Engine B ContentCreator handoff specs.

Supports all 4 Engine B styles:
  - zach-d-films
  - breakdown
  - map-route
  - graph

Enforces schema invariants per style, HaRiSystem OPSEC regex guards (secrets,
private host paths, real IMO/MMSI/vessel leakage for NWL isolation, personal
emails, hardcoded Drive URLs/IDs), and zero-symlink input path checks.

Usage:
    python3 engine_blueprint/engine_b/spec_validator.py --spec <spec.json> [--style <style>] [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SUPPORTED_STYLES = ("zach-d-films", "breakdown", "map-route", "graph")

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

SECRET_PATTERNS = [
    re.compile(r"\b" + prefix + r"[A-Za-z0-9_-]{8,}\b")
    for prefix in ("ghp_", "github_pat_", "ibk_", "ibsec_", "xoxb-", "xapp-", "AIza", "AKIA", "sk-")
] + [re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")]

PRIVATE_PATH_PATTERNS = [
    re.compile(r"/home/vpsg[0-9a-zA-Z_-]*", re.IGNORECASE),
    re.compile(r"/Users/[A-Za-z0-9._-]+/"),
    re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\"),
    re.compile(r"(?:^|\s)/root/(?:\S*)"),
    re.compile(r"\.orca/bots\b", re.IGNORECASE),
]

NWL_VESSEL_PATTERNS = [
    re.compile(r"\bIMO[\s:-]*\d{7}\b", re.IGNORECASE),
    re.compile(r"\bMMSI[\s:-]*\d{9}\b", re.IGNORECASE),
    re.compile(r"\bM/?V\s+[A-Z][A-Za-z0-9-]{2,}\b"),
    re.compile(r"\bM/?T\s+[A-Z][A-Za-z0-9-]{2,}\b"),
]

PERSONAL_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook)\.com\b",
    re.IGNORECASE,
)

DRIVE_URL_RE = re.compile(
    r"(?:drive|docs)\.google\.com/(?:drive/folders|spreadsheets/d|file/d)/[A-Za-z0-9_-]{20,}"
)

DRIVE_ID_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_-])1(?=[A-Za-z0-9_-]{31,43}(?![A-Za-z0-9_-]))"
    r"(?=.*[A-Z])(?=.*[a-z])(?=.*\d)[A-Za-z0-9_-]{32,43}"
)


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _iter_strings(obj: Any, prefix: str = "$") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, str):
        found.append((prefix, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_iter_strings(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            found.extend(_iter_strings(k, f"{prefix}.<key:{k}>"))
            found.extend(_iter_strings(v, f"{prefix}.{k}"))
    return found


def check_no_symlinks_in_path(path: Path) -> list[str]:
    """Ensure the input file path and its existing parents contain zero symlinks."""
    errors: list[str] = []
    cur = path
    visited: set[Path] = set()
    while cur not in visited:
        visited.add(cur)
        if cur.is_symlink():
            errors.append(f"OPSEC symlink guard: input path contains symlink at {cur}")
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return errors


def check_opsec(spec: dict[str, Any]) -> list[str]:
    """Run HaRiSystem OPSEC regex checks on every string in a spec."""
    errors: list[str] = []
    for loc, text in _iter_strings(spec):
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"OPSEC secret token detected at {loc}")
                break
        for pat in PRIVATE_PATH_PATTERNS:
            if pat.search(text):
                errors.append(f"OPSEC private host path detected at {loc}")
                break
        for pat in NWL_VESSEL_PATTERNS:
            if pat.search(text):
                errors.append(f"OPSEC NWL vessel/IMO/MMSI identifier detected at {loc}")
                break
        if PERSONAL_EMAIL_RE.search(text):
            errors.append(f"OPSEC personal email detected at {loc}")
        if DRIVE_URL_RE.search(text) or DRIVE_ID_TOKEN_RE.search(text):
            errors.append(f"OPSEC hardcoded Google Drive URL/ID detected at {loc}")

    for path_key in ("out", "template"):
        raw = spec.get(path_key)
        if isinstance(raw, str) and (".." in Path(raw).parts or Path(raw).is_absolute()):
            errors.append(f"OPSEC path guard: '{path_key}' must be a safe relative path without '..'")
    return errors


def _validate_breakdown(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    title = spec.get("title")
    subtitle = spec.get("subtitle")
    accent = spec.get("accent")
    labels = spec.get("labels")

    if not isinstance(title, str) or not title.strip():
        errors.append("breakdown: 'title' must be a non-empty string")
    if not isinstance(subtitle, str) or not subtitle.strip():
        errors.append("breakdown: 'subtitle' must be a non-empty string")
    if not isinstance(accent, str) or not HEX_COLOR_RE.fullmatch(accent):
        errors.append("breakdown: 'accent' must be a 6-digit hex color like '#F08A5D'")

    if not isinstance(labels, list) or len(labels) != 6:
        errors.append("breakdown: 'labels' must be a list of exactly 6 layer entries")
    else:
        for i, entry in enumerate(labels):
            if (
                not isinstance(entry, list)
                or not (1 <= len(entry) <= 2)
                or not all(isinstance(part, str) for part in entry)
            ):
                errors.append(f"breakdown: labels[{i}] must be ['Name', 'short note'] with 1..2 strings")
    return errors


def _validate_map_route(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    destination = spec.get("destination")
    minutes = spec.get("minutes")
    distance = spec.get("distance")
    unit = spec.get("unit")
    places = spec.get("places")
    accent = spec.get("accent")

    if not isinstance(destination, str) or not destination.strip():
        errors.append("map-route: 'destination' must be a non-empty string")
    if not _is_number(minutes) or float(minutes) <= 0:
        errors.append("map-route: 'minutes' must be a finite number > 0")
    if not _is_number(distance) or float(distance) <= 0:
        errors.append("map-route: 'distance' must be a finite number > 0")
    if unit not in ("km", "mi"):
        errors.append("map-route: 'unit' must be 'km' or 'mi'")
    if (
        not isinstance(places, list)
        or not (1 <= len(places) <= 5)
        or not all(isinstance(p, str) for p in places)
    ):
        errors.append("map-route: 'places' must be a list of 1..5 strings")
    if accent is not None and (not isinstance(accent, str) or not HEX_COLOR_RE.fullmatch(accent)):
        errors.append("map-route: 'accent' must be a 6-digit hex color like '#2f7cf6'")
    return errors


def _validate_graph(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    values = spec.get("values")
    labels = spec.get("labels")
    accent = spec.get("accent")

    if (
        not isinstance(values, list)
        or len(values) < 2
        or not all(_is_number(v) and float(v) >= 0 for v in values)
    ):
        errors.append("graph: 'values' must be a list of >= 2 non-negative finite numbers")
    elif max(float(v) for v in values) <= 0:
        errors.append("graph: at least one value in 'values' must be > 0")

    if (
        not isinstance(labels, list)
        or len(labels) < 2
        or not all(isinstance(lbl, str) and lbl.strip() for lbl in labels)
    ):
        errors.append("graph: 'labels' must be a list of >= 2 non-empty strings")
    elif isinstance(values, list) and len(labels) != len(values):
        errors.append(f"graph: 'labels' length ({len(labels)}) must match 'values' length ({len(values)})")

    if not isinstance(accent, str) or not HEX_COLOR_RE.fullmatch(accent):
        errors.append("graph: 'accent' must be a 6-digit hex color like '#2563EB'")

    if "final" in spec and spec["final"] is not None:
        if not _is_number(spec["final"]) or float(spec["final"]) <= 0:
            errors.append("graph: 'final' must be a finite number > 0 when provided")
    return errors


def _validate_zach_d_films(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    duration_sec = spec.get("duration_sec")
    shots = spec.get("shots")
    captions = spec.get("captions")

    if not _is_number(duration_sec) or not (0 < float(duration_sec) <= 90.0):
        errors.append("zach-d-films: 'duration_sec' must be a finite number in (0, 90]")

    if not isinstance(shots, list) or len(shots) == 0:
        errors.append("zach-d-films: 'shots' must be a non-empty list")
    else:
        for i, shot in enumerate(shots):
            if not isinstance(shot, dict):
                errors.append(f"zach-d-films: shots[{i}] must be an object")
                continue
            start = shot.get("start")
            end = shot.get("end")
            if not _is_number(start) or float(start) < 0:
                errors.append(f"zach-d-films: shots[{i}].start must be >= 0")
            if not _is_number(end) or (_is_number(start) and float(end) <= float(start)):
                errors.append(f"zach-d-films: shots[{i}].end must be > start")
            if _is_number(duration_sec) and _is_number(end) and float(end) > float(duration_sec) + 1e-6:
                errors.append(f"zach-d-films: shots[{i}].end exceeds duration_sec")
            name_or_desc = shot.get("name") or shot.get("id") or shot.get("description")
            if not isinstance(name_or_desc, str) or not name_or_desc.strip():
                errors.append(f"zach-d-films: shots[{i}] must include non-empty 'name', 'id', or 'description'")

    if not isinstance(captions, list) or len(captions) == 0:
        errors.append("zach-d-films: 'captions' must be a non-empty list")
    else:
        for i, cap in enumerate(captions):
            if isinstance(cap, dict):
                c_start = cap.get("start")
                c_text = cap.get("text")
            elif isinstance(cap, list) and len(cap) >= 2:
                c_start, c_text = cap[0], cap[1]
            else:
                errors.append(f"zach-d-films: captions[{i}] must be {{start, text}} or [start, text]")
                continue
            if not _is_number(c_start) or float(c_start) < 0:
                errors.append(f"zach-d-films: captions[{i}].start must be >= 0")
            if not isinstance(c_text, str) or not c_text.strip():
                errors.append(f"zach-d-films: captions[{i}].text must be a non-empty string")
            else:
                word_count = len(c_text.strip().split())
                if not (1 <= word_count <= 3):
                    errors.append(
                        f"zach-d-films: captions[{i}] must follow 1-3 word rhythm (got {word_count} words: {c_text!r})"
                    )
    return errors


def _validate_sfx_kit_cues(spec: dict[str, Any]) -> list[str]:
    """Validate optional `sfx_kit` cues (wyzowl/sfx-kit v1.0.0) across all Engine B styles."""
    sfx_kit = spec.get("sfx_kit")
    if sfx_kit is None:
        return []
    errors: list[str] = []
    if not isinstance(sfx_kit, list):
        return ["sfx_kit: must be a list of cue objects when provided"]
    for idx, cue in enumerate(sfx_kit):
        if not isinstance(cue, dict):
            errors.append(f"sfx_kit[{idx}]: must be a JSON object")
            continue
        sound_id = cue.get("sound_id")
        if not isinstance(sound_id, str) or not sound_id.strip():
            errors.append(f"sfx_kit[{idx}].sound_id must be a non-empty string")
        t_event = cue.get("t_event")
        if not _is_number(t_event) or float(t_event) < 0.0:
            errors.append(f"sfx_kit[{idx}].t_event must be a finite number >= 0")
        if "rate" in cue and cue["rate"] is not None:
            if not _is_number(cue["rate"]) or float(cue["rate"]) <= 0.0:
                errors.append(f"sfx_kit[{idx}].rate must be a finite number > 0")
        if "overlaps_voiceover" in cue and not isinstance(cue["overlaps_voiceover"], bool):
            errors.append(f"sfx_kit[{idx}].overlaps_voiceover must be a boolean")
        if "extra_gain_db" in cue and cue["extra_gain_db"] is not None:
            if not _is_number(cue["extra_gain_db"]) or not (-30.0 <= float(cue["extra_gain_db"]) <= 12.0):
                errors.append(f"sfx_kit[{idx}].extra_gain_db must be in [-30.0, 12.0]")
        if "trim_end_sec" in cue and cue["trim_end_sec"] is not None:
            if not _is_number(cue["trim_end_sec"]) or float(cue["trim_end_sec"]) <= 0.0:
                errors.append(f"sfx_kit[{idx}].trim_end_sec must be a finite number > 0")
    return errors


_STYLE_VALIDATORS = {
    "breakdown": _validate_breakdown,
    "map-route": _validate_map_route,
    "graph": _validate_graph,
    "zach-d-films": _validate_zach_d_films,
}


def validate_engine_b_spec(
    spec: dict[str, Any],
    style: str | None = None,
    spec_path: Path | None = None,
) -> dict[str, Any]:
    """Validate an Engine B spec dictionary across style rules and HaRiSystem OPSEC guards."""
    errors: list[str] = []
    if spec_path is not None:
        errors.extend(check_no_symlinks_in_path(spec_path))

    if not isinstance(spec, dict):
        return {"ok": False, "style": style, "errors": [*errors, "spec root must be a JSON object"]}

    resolved_style = (style or spec.get("style") or "").strip()
    if resolved_style not in _STYLE_VALIDATORS:
        errors.append(
            f"Unsupported or missing 'style': {resolved_style!r}. Expected one of: {', '.join(SUPPORTED_STYLES)}"
        )
    else:
        errors.extend(_STYLE_VALIDATORS[resolved_style](spec))

    errors.extend(_validate_sfx_kit_cues(spec))
    errors.extend(check_opsec(spec))
    return {
        "ok": len(errors) == 0,
        "style": resolved_style,
        "errors": errors,
    }


def validate_spec_file(spec_path: Path, style: str | None = None) -> dict[str, Any]:
    """Load and validate an Engine B JSON spec file with symlink rejection."""
    sym_errors = check_no_symlinks_in_path(spec_path)
    if sym_errors:
        return {"ok": False, "style": style, "errors": sym_errors}
    if not spec_path.is_file():
        return {"ok": False, "style": style, "errors": [f"Spec file not found: {spec_path}"]}
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "style": style, "errors": [f"Failed to parse JSON spec: {exc}"]}
    return validate_engine_b_spec(spec, style=style, spec_path=spec_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Engine B ContentCreator handoff specs")
    parser.add_argument("--spec", type=Path, required=True, help="Path to Engine B spec JSON")
    parser.add_argument("--style", choices=SUPPORTED_STYLES, default=None, help="Override spec style")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report")
    args = parser.parse_args(argv)

    report = validate_spec_file(args.spec, style=args.style)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    elif report["ok"]:
        print(f"Engine B spec OK (style={report['style']})")
    else:
        print(f"Engine B spec FAILED (style={report['style']}):")
        for err in report["errors"]:
            print(f"  - {err}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
