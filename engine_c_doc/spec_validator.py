#!/usr/bin/env python3
"""Fail-closed pure-stdlib validator for Engine C Netflix-style documentary storyboards.

Enforces:
  - Schema version lock (`engine_c_netflix_doc_v1`)
  - Structural invariants (project metadata, aspect ratio, 30fps, 1..12 chapters)
  - $0 Free Forever audio policy (rejects paid TTS/music engines and copyrighted BGM)
  - Valid investigative visual modules and procedural micro-SFX cues
  - OPSEC hygiene (zero secrets, private host paths, personal emails, hardcoded Drive IDs, or vessel IDs)
  - Zero-symlink input file checks

Usage:
    python3 engine_blueprint/engine_c_doc/spec_validator.py --spec <storyboard.json> [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

DOC_SCHEMA_VERSION = "engine_c_netflix_doc_v1"

VALID_DOC_MODULES = frozenset(
    {
        "red_string_map",
        "dossier_stamp",
        "cctv_35mm",
        "polaroid_board",
        "verdict_seal",
    }
)

VALID_MICRO_SFX = frozenset(
    {
        "paper_flip",
        "stamp_thud",
        "cctv_click",
        "typewriter_tick",
        "map_pin_ping",
        "sub_boom",
    }
)

ALLOWED_VOICE_ENGINES = frozenset(
    {
        "vieneu_tts",
        "omnivoice",
        "original",
        "royalty_free",
    }
)

FORBIDDEN_PAID_AUDIO_ENGINES = frozenset(
    {
        "gemini_tts",
        "lyria",
        "google_lyria",
        "elevenlabs",
        "openai_tts",
    }
)

VALID_ASPECTS = frozenset({"16:9", "9:16"})

_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")

_SECRET_PATTERNS = [
    re.compile(r"\b" + prefix + r"[A-Za-z0-9_-]{8,}\b")
    for prefix in ("ghp_", "github_pat_", "ibk_", "ibsec_", "xoxb-", "xapp-", "AIza", "AKIA", "sk-")
] + [re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")]

_PRIVATE_PATH_PATTERNS = [
    re.compile(r"(?:^|[\s\"'(=:])/home/[A-Za-z0-9._-]+"),
    re.compile(r"(?:^|[\s\"'(=:])/Users/[A-Za-z0-9._-]+"),
    re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+"),
    re.compile(r"(?:^|[\s\"'(=:])/root/(?:\S*)"),
]

_VESSEL_ID_PATTERNS = [
    re.compile(r"\bIMO[\s:-]*\d{7}\b", re.IGNORECASE),
    re.compile(r"\bMMSI[\s:-]*\d{9}\b", re.IGNORECASE),
    re.compile(r"\bM/?V\s+[A-Z][A-Za-z0-9-]{2,}\b"),
    re.compile(r"\bM/?T\s+[A-Z][A-Za-z0-9-]{2,}\b"),
]

_PERSONAL_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook)\.com\b",
    re.IGNORECASE,
)

_DRIVE_URL_RE = re.compile(
    r"(?:drive|docs)\.google\.com/(?:drive/folders|spreadsheets/d|file/d)/[A-Za-z0-9_-]{20,}"
)

_DRIVE_ID_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_-])1(?=[A-Za-z0-9_-]{31,43}(?![A-Za-z0-9_-]))"
    r"(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*[a-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{32,43}"
)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _iter_strings(obj: Any, prefix: str = "$") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, str):
        found.append((prefix, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_iter_strings(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, dict):
        for key, value in obj.items():
            found.extend(_iter_strings(key, f"{prefix}.<key:{key}>"))
            found.extend(_iter_strings(value, f"{prefix}.{key}"))
    return found


def check_no_symlinks_in_path(path: Path) -> None:
    """Fail closed if the path or any existing parent directory is a symlink."""
    cur = path
    visited: set[Path] = set()
    while cur not in visited:
        visited.add(cur)
        if cur.is_symlink():
            raise ValueError(f"OPSEC symlink guard: path contains forbidden symlink at {cur}")
        parent = cur.parent
        if parent == cur:
            break
        cur = parent


def _scan_opsec(spec: dict[str, Any]) -> None:
    """Fail closed on secret tokens, private host paths, personal emails, Drive IDs, or vessel IDs."""
    for loc, text in _iter_strings(spec):
        for pat in _SECRET_PATTERNS:
            if pat.search(text):
                raise ValueError(f"OPSEC secret token pattern detected at {loc}")
        for pat in _PRIVATE_PATH_PATTERNS:
            if pat.search(text):
                raise ValueError(f"OPSEC private host path detected at {loc}")
        for pat in _VESSEL_ID_PATTERNS:
            if pat.search(text):
                raise ValueError(f"OPSEC restricted vessel/IMO/MMSI identifier detected at {loc}")
        if _PERSONAL_EMAIL_RE.search(text):
            raise ValueError(f"OPSEC personal email detected at {loc}")
        if _DRIVE_URL_RE.search(text) or _DRIVE_ID_TOKEN_RE.search(text):
            raise ValueError(f"OPSEC hardcoded Google Drive URL/ID detected at {loc}")


def validate_doc_storyboard(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate an Engine C investigative documentary storyboard spec (fail-closed).

    Raises ValueError on any schema, audio policy, structural, or OPSEC violation.
    Returns a deterministic validation summary dictionary when valid.
    """
    if not isinstance(spec, dict):
        raise ValueError("Storyboard spec must be a JSON object")

    schema_version = spec.get("schema_version")
    if schema_version != DOC_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema_version {schema_version!r}; expected {DOC_SCHEMA_VERSION!r}"
        )

    project_id = spec.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("'project_id' must be a non-empty string")
    project_id = project_id.strip()
    if ".." in project_id or "/" in project_id or "\\" in project_id or not _PROJECT_ID_RE.fullmatch(project_id):
        raise ValueError(
            f"Invalid 'project_id' {project_id!r}; expected alphanumeric slug [A-Za-z0-9._-] (2..64 chars)"
        )

    title = spec.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("'title' must be a non-empty string")

    aspect = spec.get("aspect")
    if not isinstance(aspect, str) or aspect not in VALID_ASPECTS:
        raise ValueError(f"Invalid 'aspect' {aspect!r}; expected one of {sorted(VALID_ASPECTS)}")

    fps = spec.get("fps")
    if isinstance(fps, bool) or fps != 30:
        raise ValueError(f"Invalid 'fps' {fps!r}; Engine C requires fps == 30")

    audio = spec.get("audio")
    if not isinstance(audio, dict):
        raise ValueError("'audio' must be a JSON object")

    raw_voice_engine = audio.get("voice_engine")
    if not isinstance(raw_voice_engine, str) or not raw_voice_engine.strip():
        raise ValueError("'audio.voice_engine' must be a non-empty string")
    voice_engine = raw_voice_engine.strip().lower()
    if voice_engine in FORBIDDEN_PAID_AUDIO_ENGINES:
        raise ValueError(
            f"Forbidden paid audio engine {voice_engine!r} violates $0 Free Forever policy "
            f"(allowed: {sorted(ALLOWED_VOICE_ENGINES)})"
        )
    if voice_engine not in ALLOWED_VOICE_ENGINES:
        raise ValueError(
            f"Unsupported 'audio.voice_engine' {voice_engine!r}; "
            f"expected one of {sorted(ALLOWED_VOICE_ENGINES)}"
        )

    for aux_key in ("music_engine", "bgm_engine", "sfx_engine"):
        aux_val = audio.get(aux_key)
        if isinstance(aux_val, str) and aux_val.strip().lower() in FORBIDDEN_PAID_AUDIO_ENGINES:
            raise ValueError(
                f"Forbidden paid audio engine {aux_val.strip().lower()!r} in 'audio.{aux_key}' "
                "violates $0 Free Forever policy"
            )

    if audio.get("copyrighted_bgm") is not False:
        raise ValueError("'audio.copyrighted_bgm' must be strictly false")

    target_lufs = audio.get("target_lufs", -16.0)
    if target_lufs is None:
        target_lufs = -16.0
    if not _is_finite_number(target_lufs) or not (-20.0 <= float(target_lufs) <= -12.0):
        raise ValueError(
            f"Invalid 'audio.target_lufs' {target_lufs!r}; expected finite number in [-20.0, -12.0]"
        )

    chapters = spec.get("chapters")
    if not isinstance(chapters, list) or not (1 <= len(chapters) <= 12):
        raise ValueError("'chapters' must be a list with 1 to 12 chapter objects")

    seen_ids: set[str] = set()
    total_duration_sec = 0.0
    sfx_count = 0
    sfx_kit_count = 0

    for idx, chapter in enumerate(chapters):
        if not isinstance(chapter, dict):
            raise ValueError(f"chapters[{idx}] must be a JSON object")

        chap_id = chapter.get("id")
        if not isinstance(chap_id, str) or not chap_id.strip():
            raise ValueError(f"chapters[{idx}].id must be a non-empty string")
        chap_id = chap_id.strip()
        if chap_id in seen_ids:
            raise ValueError(f"Duplicate chapter id {chap_id!r} at chapters[{idx}]")
        seen_ids.add(chap_id)

        module = chapter.get("module")
        if not isinstance(module, str) or module not in VALID_DOC_MODULES:
            raise ValueError(
                f"Invalid chapters[{idx}].module {module!r}; expected one of {sorted(VALID_DOC_MODULES)}"
            )

        duration_sec = chapter.get("duration_sec")
        if not _is_finite_number(duration_sec) or not (1.5 <= float(duration_sec) <= 90.0):
            raise ValueError(
                f"Invalid chapters[{idx}].duration_sec {duration_sec!r}; expected finite number in [1.5, 90.0]"
            )
        total_duration_sec += float(duration_sec)

        headline = chapter.get("headline")
        if not isinstance(headline, str) or not headline.strip():
            raise ValueError(f"chapters[{idx}].headline must be a non-empty string")

        if module == "polaroid_board" and "cards" in chapter and chapter["cards"] is not None:
            cards = chapter["cards"]
            if not isinstance(cards, list) or not (1 <= len(cards) <= 4):
                raise ValueError(f"chapters[{idx}].cards for polaroid_board must have 1 to 4 cards")

        sfx_list = chapter.get("sfx")
        if sfx_list is not None:
            if not isinstance(sfx_list, list):
                raise ValueError(f"chapters[{idx}].sfx must be a list when provided")
            for cue_idx, cue in enumerate(sfx_list):
                if not isinstance(cue, dict):
                    raise ValueError(f"chapters[{idx}].sfx[{cue_idx}] must be a JSON object")
                cue_name = cue.get("name")
                if not isinstance(cue_name, str) or cue_name not in VALID_MICRO_SFX:
                    raise ValueError(
                        f"Invalid SFX cue name {cue_name!r} at chapters[{idx}].sfx[{cue_idx}]; "
                        f"expected one of {sorted(VALID_MICRO_SFX)}"
                    )
                offset_sec = cue.get("offset_sec")
                if not _is_finite_number(offset_sec) or float(offset_sec) < 0.0:
                    raise ValueError(
                        f"Invalid SFX offset_sec {offset_sec!r} at chapters[{idx}].sfx[{cue_idx}]; "
                        "expected finite number >= 0.0"
                    )
                sfx_count += 1

        sfx_kit_list = chapter.get("sfx_kit")
        if sfx_kit_list is not None:
            if not isinstance(sfx_kit_list, list):
                raise ValueError(f"chapters[{idx}].sfx_kit must be a list when provided")
            for cue_idx, cue in enumerate(sfx_kit_list):
                if not isinstance(cue, dict):
                    raise ValueError(f"chapters[{idx}].sfx_kit[{cue_idx}] must be a JSON object")
                sound_id = cue.get("sound_id")
                if not isinstance(sound_id, str) or not sound_id.strip():
                    raise ValueError(
                        f"Invalid sfx_kit sound_id {sound_id!r} at chapters[{idx}].sfx_kit[{cue_idx}]"
                    )
                offset_sec = cue.get("offset_sec")
                if not _is_finite_number(offset_sec) or float(offset_sec) < 0.0:
                    raise ValueError(
                        f"Invalid sfx_kit offset_sec {offset_sec!r} at chapters[{idx}].sfx_kit[{cue_idx}]; "
                        "expected finite number >= 0.0"
                    )
                if "rate" in cue and cue["rate"] is not None:
                    if not _is_finite_number(cue["rate"]) or float(cue["rate"]) <= 0.0:
                        raise ValueError(
                            f"Invalid sfx_kit rate {cue['rate']!r} at chapters[{idx}].sfx_kit[{cue_idx}]; "
                            "expected finite number > 0.0"
                        )
                if "overlaps_voiceover" in cue and not isinstance(cue["overlaps_voiceover"], bool):
                    raise ValueError(
                        f"Invalid sfx_kit overlaps_voiceover at chapters[{idx}].sfx_kit[{cue_idx}]; "
                        "expected boolean"
                    )
                if "extra_gain_db" in cue and cue["extra_gain_db"] is not None:
                    if not _is_finite_number(cue["extra_gain_db"]) or not (
                        -30.0 <= float(cue["extra_gain_db"]) <= 12.0
                    ):
                        raise ValueError(
                            f"Invalid sfx_kit extra_gain_db {cue['extra_gain_db']!r} "
                            f"at chapters[{idx}].sfx_kit[{cue_idx}]; expected number in [-30.0, 12.0]"
                        )
                if "trim_end_sec" in cue and cue["trim_end_sec"] is not None:
                    if not _is_finite_number(cue["trim_end_sec"]) or float(cue["trim_end_sec"]) <= 0.0:
                        raise ValueError(
                            f"Invalid sfx_kit trim_end_sec {cue['trim_end_sec']!r} "
                            f"at chapters[{idx}].sfx_kit[{cue_idx}]; expected finite number > 0.0"
                        )
                sfx_kit_count += 1

    _scan_opsec(spec)

    summary_out: dict[str, Any] = {
        "ok": True,
        "project_id": project_id,
        "aspect": aspect,
        "fps": 30,
        "chapter_count": len(chapters),
        "total_duration_sec": round(total_duration_sec, 3),
        "sfx_count": sfx_count,
    }
    if sfx_kit_count > 0:
        summary_out["sfx_kit_count"] = sfx_kit_count
    return summary_out


def validate_doc_storyboard_file(spec_path: str | Path) -> dict[str, Any]:
    """Load and validate a storyboard JSON file with symlink rejection."""
    path = Path(spec_path)
    check_no_symlinks_in_path(path)
    if not path.is_file():
        raise ValueError(f"Storyboard spec file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Failed to read/parse JSON storyboard {path}: {exc}") from exc
    return validate_doc_storyboard(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Engine C Netflix-style documentary storyboard specs."
    )
    parser.add_argument("--spec", type=Path, required=True, help="Path to doc_storyboard.json")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary")
    args = parser.parse_args(argv)

    try:
        summary = validate_doc_storyboard_file(args.spec)
    except ValueError as exc:
        if args.as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        else:
            print(f"Engine C storyboard validation FAILED: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(
            f"Engine C storyboard OK: project_id={summary['project_id']} "
            f"aspect={summary['aspect']} chapters={summary['chapter_count']} "
            f"duration={summary['total_duration_sec']}s sfx={summary['sfx_count']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
