#!/usr/bin/env python3
"""Pinned CC0-1.0 `wyzowl/sfx-kit` v1.0.0 loader, verifier, and FFmpeg cue planner.

Pure Python 3.12 stdlib only (`0%` third-party dependencies, `0%` committed `.wav` binaries,
`0%` symlinks, `0%` VPS media storage). Shared across Engine A (`post/`), Engine B (`engine_b/`),
and Engine C (`engine_c_doc/`).

CLI usage:
    python3 sfx_kit/wyzowl_sfx.py fetch --cache-dir <dir> [--verify-all] [--json]
    python3 sfx_kit/wyzowl_sfx.py verify --cache-dir <dir> [--verify-all] [--sound-id <id>] [--json]
    python3 sfx_kit/wyzowl_sfx.py list --cache-dir <dir> [--category <cat>] [--tag <tag>] [--json]
    python3 sfx_kit/wyzowl_sfx.py plan --cache-dir <dir> --sound-id <id> --t-event <sec> [--rate <r>] [--overlaps-voiceover] [--json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SFX_KIT_REPO = "wyzowl/sfx-kit"
SFX_KIT_VERSION = "1.0.0"
SFX_KIT_COMMIT = "92780e7ab0cdfb557497a988089c47f46e8c7412"
SFX_KIT_LICENSE = "CC0-1.0"
SFX_KIT_TARBALL_URL = (
    "https://github.com/wyzowl/sfx-kit/archive/"
    "92780e7ab0cdfb557497a988089c47f46e8c7412.tar.gz"
)
SFX_KIT_TARBALL_SHA256 = (
    "b8e5d7c65b72fc25d84b38a1f9df53f87eb59fb66f2583fbd4af6fa200776054"
)
SFX_KIT_SOUNDS_JSON_SHA256 = (
    "67f4debfc7077d15391a896bac71a5d12c5c596dc194564e6054a844a98c9726"
)
SFX_KIT_HF_MIRROR = "https://huggingface.co/datasets/wyzowl/sfx-kit"

SFX_KIT_SAMPLE_RATE = 48000
SFX_KIT_CACHE_KEY_PREFIX = f"wyzowl-sfx-kit-{SFX_KIT_COMMIT}"
SFX_KIT_ENV_DIR = "WYZOWL_SFX_KIT_DIR"

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_PAD_RE = re.compile(r"^\[[A-Za-z0-9_]+\]$")
_ON_TOP_OF_SPEECH_PREFIX = "On top of speech"


class SfxKitError(ValueError):
    """Base fail-closed error for wyzowl/sfx-kit operations."""


class SfxKitSecurityError(SfxKitError):
    """Raised on path traversal, symlink violation, or unsafe archive member."""


class SfxKitIntegrityError(SfxKitError):
    """Raised on SHA-256 verification failure or malformed manifest."""


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def sha256_file(path: str | Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a regular file."""
    p = Path(path)
    if p.is_symlink():
        raise SfxKitSecurityError(f"Refusing to hash symlink: {p}")
    if not p.is_file():
        raise SfxKitError(f"File not found for SHA-256 verification: {p}")
    digest = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_no_symlinks_in_path(path: Path, *, stop_at: Path | None = None) -> None:
    """Fail closed if path or any parent (down to stop_at or filesystem root) is a symlink."""
    cur = path
    visited: set[Path] = set()
    stop_norm = stop_at.resolve() if stop_at is not None and stop_at.exists() else None
    while cur not in visited:
        visited.add(cur)
        if cur.is_symlink():
            raise SfxKitSecurityError(f"Forbidden symlink detected at {cur}")
        if stop_norm is not None and cur.exists() and cur.resolve() == stop_norm:
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent


def assert_no_symlinks_in_tree(root: Path) -> None:
    """Walk directory tree without following symlinks and fail closed if any symlink exists."""
    if root.is_symlink():
        raise SfxKitSecurityError(f"SFX kit root cannot be a symlink: {root}")
    if not root.is_dir():
        raise SfxKitError(f"SFX kit root directory not found: {root}")
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in dirnames + filenames:
            entry = base / name
            if entry.is_symlink():
                raise SfxKitSecurityError(f"Forbidden symlink inside SFX kit directory: {entry}")


def resolve_safe_kit_path(kit_root: str | Path, rel_path: str) -> Path:
    """Resolve a manifest-relative path strictly inside kit_root (0 traversal, 0 symlinks).

    Uses both segment-by-segment `is_symlink()` checks and `os.path.realpath()` containment.
    """
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise SfxKitSecurityError("Relative asset path must be a non-empty string")
    if "\x00" in rel_path or "\\" in rel_path:
        raise SfxKitSecurityError(f"Unsafe characters in relative asset path: {rel_path!r}")
    if rel_path.startswith("/") or (len(rel_path) >= 2 and rel_path[1] == ":"):
        raise SfxKitSecurityError(f"Absolute asset path is forbidden: {rel_path!r}")

    parts = rel_path.split("/")
    for seg in parts:
        if seg in ("", ".", ".."):
            raise SfxKitSecurityError(f"Path traversal or empty segment forbidden: {rel_path!r}")

    root = Path(kit_root)
    if root.is_symlink():
        raise SfxKitSecurityError(f"SFX kit root cannot be a symlink: {root}")
    if not root.is_dir():
        raise SfxKitError(f"SFX kit root directory not found: {root}")

    real_root = os.path.realpath(root)
    cur = root
    for seg in parts:
        cur = cur / seg
        if cur.is_symlink():
            raise SfxKitSecurityError(f"Forbidden symlink in asset path: {cur}")

    real_target = os.path.realpath(cur)
    if real_target == real_root or not real_target.startswith(real_root + os.sep):
        raise SfxKitSecurityError(
            f"Asset path escapes kit root via realpath containment check: {rel_path!r}"
        )
    return cur


@dataclass(frozen=True)
class PlannedSfxCue:
    """Deterministic FFmpeg placement and voiceover ducking plan for one wyzowl/sfx-kit cue."""

    sound_id: str
    wav_path: Path | None
    input_index: int
    output_pad: str
    t_event: float
    sync_at: float
    rate: float
    effective_sync_at: float
    t_start: float
    adelay_ms: int
    trim_start_sec: float
    trim_end_sec: float | None
    overlaps_voiceover: bool
    under_voiceover_db: float
    gain_db: float
    speech_overlap_warning: bool
    warnings: tuple[str, ...]
    filter_chain: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "sound_id": self.sound_id,
            "wav_path": str(self.wav_path) if self.wav_path is not None else None,
            "input_index": self.input_index,
            "output_pad": self.output_pad,
            "t_event": self.t_event,
            "sync_at": self.sync_at,
            "rate": self.rate,
            "effective_sync_at": self.effective_sync_at,
            "t_start": self.t_start,
            "adelay_ms": self.adelay_ms,
            "trim_start_sec": self.trim_start_sec,
            "trim_end_sec": self.trim_end_sec,
            "overlaps_voiceover": self.overlaps_voiceover,
            "under_voiceover_db": self.under_voiceover_db,
            "gain_db": self.gain_db,
            "speech_overlap_warning": self.speech_overlap_warning,
            "warnings": list(self.warnings),
            "filter_chain": self.filter_chain,
        }


def validate_adapt_rate(sound: dict[str, Any], rate: float) -> float:
    """Validate optional rate scaling strictly within `sound['adapt']['rate']` (`[min_rate, max_rate]`)."""
    if not _is_finite_number(rate) or float(rate) <= 0.0:
        raise SfxKitError(f"Invalid rate {rate!r}; expected finite number > 0.0")
    r = float(rate)

    adapt = sound.get("adapt")
    bounds = adapt.get("rate") if isinstance(adapt, dict) else None
    if bounds is None:
        min_rate, max_rate = 1.0, 1.0
    elif (
        isinstance(bounds, (list, tuple))
        and len(bounds) == 2
        and _is_finite_number(bounds[0])
        and _is_finite_number(bounds[1])
        and float(bounds[0]) > 0.0
        and float(bounds[1]) >= float(bounds[0])
    ):
        min_rate, max_rate = float(bounds[0]), float(bounds[1])
    else:
        raise SfxKitIntegrityError(
            f"Malformed adapt.rate for sound {sound.get('id')!r}: {bounds!r}"
        )

    if r < min_rate - 1e-9 or r > max_rate + 1e-9:
        raise SfxKitError(
            f"Rate {r} out of allowed adapt.rate range [{min_rate}, {max_rate}] "
            f"for sound {sound.get('id')!r}"
        )
    return r


def plan_sfx_cue(
    sound: dict[str, Any],
    *,
    t_event: float,
    input_index: int = 1,
    output_pad: str = "[sfx0]",
    rate: float = 1.0,
    overlaps_voiceover: bool = False,
    extra_gain_db: float = 0.0,
    trim_end_sec: float | None = None,
    wav_path: Path | None = None,
    sample_rate: int = SFX_KIT_SAMPLE_RATE,
) -> PlannedSfxCue:
    """Compute exact FFmpeg placement, rate scaling, trim/delay, and voiceover ducking filter.

    Implements `sounds.json` `how_to_use.place` and `how_to_use.levels`:
      - Validate `rate` strictly inside `adapt.rate` (`[min_rate, max_rate]`).
      - `t_start = t_event - (sync.at / rate)`
      - If `t_start >= 0`: `adelay_ms = round(t_start * 1000)`, `trim_start_sec = 0.0`,
        emit `adelay={adelay_ms}:all=1`.
      - If `t_start < 0`: `adelay_ms = 0`, `trim_start_sec = round(-t_start, 6)`,
        emit `atrim=start={trim_start_sec:.6f},asetpts=PTS-STARTPTS` starting at `t=0`.
      - Apply `under_voiceover_db` gain via `volume={gain_db}dB` when `overlaps_voiceover=True`.
      - Emit non-fatal `speech_overlap_warning=True` when any `avoid_for` entry starts with
        `"On top of speech"` and `overlaps_voiceover=True`.
      - Normalize sample rate via `aresample=48000` (or `sample_rate`).
    """
    if not isinstance(sound, dict):
        raise SfxKitError("sound metadata must be a dictionary")
    sound_id = sound.get("id")
    if not isinstance(sound_id, str) or not sound_id.strip():
        raise SfxKitIntegrityError("sound metadata missing valid 'id'")

    if isinstance(input_index, bool) or not isinstance(input_index, int) or input_index < 0:
        raise SfxKitError(f"Invalid input_index {input_index!r}; expected integer >= 0")
    if not isinstance(output_pad, str) or not _SAFE_PAD_RE.fullmatch(output_pad):
        raise SfxKitError(f"Invalid output_pad {output_pad!r}; expected format like '[sfx0]'")
    if not _is_finite_number(t_event) or float(t_event) < 0.0:
        raise SfxKitError(f"Invalid t_event {t_event!r}; expected finite number >= 0.0")
    if not _is_finite_number(extra_gain_db) or not (-30.0 <= float(extra_gain_db) <= 12.0):
        raise SfxKitError(
            f"Invalid extra_gain_db {extra_gain_db!r}; expected finite number in [-30.0, 12.0]"
        )
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or not (8000 <= sample_rate <= 192000):
        raise SfxKitError(f"Invalid sample_rate {sample_rate!r}; expected integer in [8000, 192000]")

    sync_obj = sound.get("sync")
    if not isinstance(sync_obj, dict) or not _is_finite_number(sync_obj.get("at")) or float(sync_obj["at"]) < 0.0:
        raise SfxKitIntegrityError(f"Malformed sync.at for sound {sound_id!r}")
    sync_at = float(sync_obj["at"])

    validated_rate = validate_adapt_rate(sound, rate)
    effective_sync_at = sync_at / validated_rate
    t_event_f = float(t_event)
    t_start = t_event_f - effective_sync_at

    if t_start >= 0.0:
        adelay_ms = int(round(t_start * 1000.0))
        trim_start_sec = 0.0
    else:
        adelay_ms = 0
        trim_start_sec = round(-t_start, 6)

    scaled_trim_end: float | None = None
    if trim_end_sec is not None:
        if not _is_finite_number(trim_end_sec) or float(trim_end_sec) <= 0.0:
            raise SfxKitError(f"Invalid trim_end_sec {trim_end_sec!r}; expected finite number > 0.0")
        scaled_trim_end = round(float(trim_end_sec) / validated_rate, 6)
        if scaled_trim_end <= trim_start_sec:
            raise SfxKitError(
                f"Scaled trim_end_sec ({scaled_trim_end}s) must exceed trim_start_sec ({trim_start_sec}s)"
            )

    raw_uv_db = sound.get("under_voiceover_db", 0.0)
    if not _is_finite_number(raw_uv_db):
        raise SfxKitIntegrityError(f"Malformed under_voiceover_db for sound {sound_id!r}: {raw_uv_db!r}")
    uv_db = float(raw_uv_db)

    overlaps_vo = bool(overlaps_voiceover)
    gain_db = round((uv_db if overlaps_vo else 0.0) + float(extra_gain_db), 4)

    avoid_for = sound.get("avoid_for") or []
    speech_reasons = [
        str(entry)
        for entry in avoid_for
        if isinstance(entry, str) and entry.startswith(_ON_TOP_OF_SPEECH_PREFIX)
    ]
    speech_overlap_warning = bool(overlaps_vo and speech_reasons)
    warnings: list[str] = []
    if speech_overlap_warning:
        warnings.append(
            f"Non-fatal speech-overlap warning for sound '{sound_id}' at t_event={t_event_f:.3f}s: "
            f"{'; '.join(speech_reasons)}"
        )

    ops: list[str] = []
    if abs(validated_rate - 1.0) > 1e-9:
        scaled_sr = max(1, int(round(sample_rate * validated_rate)))
        ops.append(f"asetrate={scaled_sr}")
        ops.append(f"aresample={sample_rate}")
    else:
        ops.append(f"aresample={sample_rate}")

    if t_start < 0.0:
        if scaled_trim_end is not None:
            ops.append(f"atrim=start={trim_start_sec:.6f}:end={scaled_trim_end:.6f}")
        else:
            ops.append(f"atrim=start={trim_start_sec:.6f}")
        ops.append("asetpts=PTS-STARTPTS")
    elif scaled_trim_end is not None:
        ops.append(f"atrim=end={scaled_trim_end:.6f}")
        ops.append("asetpts=PTS-STARTPTS")

    if abs(gain_db) > 1e-9:
        ops.append(f"volume={gain_db:g}dB")

    if t_start >= 0.0:
        ops.append(f"adelay={adelay_ms}:all=1")

    filter_chain = f"[{input_index}:a]{','.join(ops)}{output_pad}"

    return PlannedSfxCue(
        sound_id=sound_id,
        wav_path=wav_path,
        input_index=input_index,
        output_pad=output_pad,
        t_event=round(t_event_f, 6),
        sync_at=round(sync_at, 6),
        rate=validated_rate,
        effective_sync_at=round(effective_sync_at, 6),
        t_start=round(t_start, 6),
        adelay_ms=adelay_ms,
        trim_start_sec=trim_start_sec,
        trim_end_sec=scaled_trim_end,
        overlaps_voiceover=overlaps_vo,
        under_voiceover_db=uv_db,
        gain_db=gain_db,
        speech_overlap_warning=speech_overlap_warning,
        warnings=tuple(warnings),
        filter_chain=filter_chain,
    )


def build_sfx_kit_mix_graph(
    *,
    sfx_cues: Sequence[PlannedSfxCue],
    voice_stream: str = "[0:a]",
    has_music_bed: bool = False,
    music_stream: str = "[1:a]",
    music_duck_mode: str = "sidechain",
    bgm_volume: float = 0.12,
    loudnorm_filter: str | None = None,
    target_lufs: float = -14.1,
    lra: float = 7.0,
    true_peak: float = -1.5,
    output_pad: str = "[aout]",
) -> tuple[str, str]:
    """Compose a unified FFmpeg filter_complex preserving voiceover, ducking, SFX cues, and LUFS.

    Supports both:
      - Engine A / Tier-5 Post (`target_lufs=-14.1`, `lra=7.0`, fixed or sidechain BGM ducking,
        or pass-2 `loudnorm_filter`).
      - Engine B / Engine C (`target_lufs=-16.0`, `lra=11.0`, sidechain auto-ducking).
    """
    if not _is_finite_number(target_lufs) or not (-24.0 <= float(target_lufs) <= -10.0):
        raise SfxKitError(f"Invalid target_lufs {target_lufs!r}; expected finite number in [-24.0, -10.0]")
    if music_duck_mode not in ("sidechain", "volume"):
        raise SfxKitError(f"Invalid music_duck_mode {music_duck_mode!r}; expected 'sidechain' or 'volume'")
    if not _SAFE_PAD_RE.fullmatch(output_pad):
        raise SfxKitError(f"Invalid output_pad {output_pad!r}")

    chains: list[str] = []
    if has_music_bed:
        if music_duck_mode == "sidechain":
            chains.append(f"{voice_stream}aresample={SFX_KIT_SAMPLE_RATE},asplit=2[vo_sc][vo]")
            chains.append(
                f"{music_stream}aresample={SFX_KIT_SAMPLE_RATE}[bgm_rs]"
            )
            chains.append(
                "[bgm_rs][vo_sc]sidechaincompress=threshold=0.02:ratio=6:attack=25:release=320[ducked]"
            )
            chains.append(
                "[ducked][vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[base]"
            )
        else:
            chains.append(f"{voice_stream}aresample={SFX_KIT_SAMPLE_RATE}[vo]")
            chains.append(
                f"{music_stream}aresample={SFX_KIT_SAMPLE_RATE},volume={float(bgm_volume):.3f}[bgm]"
            )
            chains.append(
                "[vo][bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[base]"
            )
    else:
        chains.append(f"{voice_stream}aresample={SFX_KIT_SAMPLE_RATE}[base]")

    effective_loudnorm = (
        loudnorm_filter
        if loudnorm_filter is not None
        else f"loudnorm=I={float(target_lufs):.1f}:TP={float(true_peak):.1f}:LRA={float(lra):g}"
    )

    if sfx_cues:
        sfx_pads: list[str] = []
        for cue in sfx_cues:
            chains.append(cue.filter_chain)
            sfx_pads.append(cue.output_pad)
        mix_inputs = "[base]" + "".join(sfx_pads)
        total_inputs = 1 + len(sfx_pads)
        chains.append(
            f"{mix_inputs}amix=inputs={total_inputs}:duration=first:dropout_transition=2:normalize=0[premaster]"
        )
        chains.append(f"[premaster]{effective_loudnorm}{output_pad}")
    else:
        chains.append(f"[base]{effective_loudnorm}{output_pad}")

    return (";".join(chains), output_pad)


class SfxKitCatalog:
    """Fail-closed loader and resolver for `wyzowl/sfx-kit` `sounds.json` & `.wav` files."""

    def __init__(
        self,
        kit_root: Path,
        manifest: dict[str, Any],
        sounds_by_id: dict[str, dict[str, Any]],
        manifest_sha256: str,
    ) -> None:
        self.kit_root = kit_root
        self.manifest = manifest
        self._sounds_by_id = sounds_by_id
        self.manifest_sha256 = manifest_sha256

    @classmethod
    def from_dir(
        cls,
        kit_root: str | Path,
        *,
        verify_manifest_sha256: bool = True,
        expected_manifest_sha256: str | None = SFX_KIT_SOUNDS_JSON_SHA256,
    ) -> SfxKitCatalog:
        """Load `sounds.json` from kit_root with zero-symlink and SHA-256 verification."""
        root = Path(kit_root)
        if root.is_symlink():
            raise SfxKitSecurityError(f"SFX kit root cannot be a symlink: {root}")
        if not root.is_dir():
            raise SfxKitError(f"SFX kit directory not found: {root}")

        manifest_path = resolve_safe_kit_path(root, "sounds.json")
        if not manifest_path.is_file():
            raise SfxKitError(f"sounds.json not found inside SFX kit root: {manifest_path}")

        actual_sha = sha256_file(manifest_path)
        if verify_manifest_sha256 and expected_manifest_sha256 is not None:
            expected = expected_manifest_sha256.strip().lower()
            if actual_sha != expected:
                raise SfxKitIntegrityError(
                    f"sounds.json SHA-256 mismatch: expected {expected}, got {actual_sha}"
                )

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SfxKitIntegrityError(f"Failed to parse sounds.json: {exc}") from exc

        if not isinstance(manifest, dict) or not isinstance(manifest.get("sounds"), list):
            raise SfxKitIntegrityError("sounds.json must be a JSON object with a 'sounds' list")

        sounds_by_id: dict[str, dict[str, Any]] = {}
        for idx, entry in enumerate(manifest["sounds"]):
            if not isinstance(entry, dict):
                raise SfxKitIntegrityError(f"sounds[{idx}] must be an object")
            sid = entry.get("id")
            if not isinstance(sid, str) or not sid.strip():
                raise SfxKitIntegrityError(f"sounds[{idx}] missing valid 'id'")
            if sid in sounds_by_id:
                raise SfxKitIntegrityError(f"Duplicate sound id {sid!r} in sounds.json")
            sounds_by_id[sid] = entry

        return cls(
            kit_root=root,
            manifest=manifest,
            sounds_by_id=sounds_by_id,
            manifest_sha256=actual_sha,
        )

    @property
    def sound_count(self) -> int:
        return len(self._sounds_by_id)

    def get(self, sound_id: str) -> dict[str, Any]:
        """Lookup a sound metadata dictionary by exact `id`."""
        if not isinstance(sound_id, str) or sound_id not in self._sounds_by_id:
            raise SfxKitError(f"Unknown wyzowl/sfx-kit sound id: {sound_id!r}")
        return self._sounds_by_id[sound_id]

    def list_categories(self) -> list[str]:
        """Return sorted unique category identifiers present in the catalog."""
        return sorted(
            {
                str(s["category"])
                for s in self._sounds_by_id.values()
                if isinstance(s.get("category"), str) and s["category"].strip()
            }
        )

    def find(
        self,
        *,
        category: str | None = None,
        tags: Sequence[str] | None = None,
        match_all_tags: bool = True,
    ) -> list[dict[str, Any]]:
        """Filter catalog sounds by category and/or tags (case-insensitive)."""
        want_cat = category.strip().lower() if isinstance(category, str) and category.strip() else None
        want_tags = {
            str(t).strip().lower()
            for t in (tags or ())
            if isinstance(t, str) and t.strip()
        }

        matched: list[dict[str, Any]] = []
        for sound in self._sounds_by_id.values():
            if want_cat is not None:
                s_cat = str(sound.get("category") or "").strip().lower()
                if s_cat != want_cat:
                    continue
            if want_tags:
                s_tags = {
                    str(t).strip().lower()
                    for t in (sound.get("tags") or ())
                    if isinstance(t, str)
                }
                if match_all_tags:
                    if not want_tags.issubset(s_tags):
                        continue
                elif not (want_tags & s_tags):
                    continue
            matched.append(sound)
        return sorted(matched, key=lambda item: str(item["id"]))

    def resolve_wav_path(self, sound_id: str, *, verify_sha256: bool = True) -> Path:
        """Resolve `.wav` file strictly inside `kit_root` and verify SHA-256 fail-closed."""
        sound = self.get(sound_id)
        rel_file = sound.get("file")
        if not isinstance(rel_file, str) or not rel_file.lower().endswith(".wav"):
            raise SfxKitIntegrityError(f"Invalid .wav file path for sound {sound_id!r}: {rel_file!r}")

        wav_path = resolve_safe_kit_path(self.kit_root, rel_file)
        if not wav_path.is_file():
            raise SfxKitError(f"WAV file missing for sound {sound_id!r}: {wav_path}")

        if verify_sha256:
            expected_sha = sound.get("sha256")
            if not isinstance(expected_sha, str) or not _SHA256_HEX_RE.fullmatch(expected_sha.strip().lower()):
                raise SfxKitIntegrityError(
                    f"Missing or malformed sha256 digest in sounds.json for sound {sound_id!r}"
                )
            actual_sha = sha256_file(wav_path)
            if actual_sha != expected_sha.strip().lower():
                raise SfxKitIntegrityError(
                    f"SHA-256 verification failed for sound {sound_id!r} ({rel_file}): "
                    f"expected {expected_sha.strip().lower()}, got {actual_sha}"
                )
        return wav_path

    def verify_wavs(self, *, sound_ids: Sequence[str] | None = None) -> dict[str, Any]:
        """Verify SHA-256 and containment for requested sound IDs (or all sounds when None)."""
        target_ids = list(sound_ids) if sound_ids is not None else sorted(self._sounds_by_id)
        for sid in target_ids:
            self.resolve_wav_path(sid, verify_sha256=True)
        return {
            "ok": True,
            "verified_count": len(target_ids),
            "manifest_sha256": self.manifest_sha256,
        }

    def plan_cue(
        self,
        sound_id: str,
        *,
        t_event: float,
        input_index: int = 1,
        output_pad: str = "[sfx0]",
        rate: float = 1.0,
        overlaps_voiceover: bool = False,
        extra_gain_db: float = 0.0,
        trim_end_sec: float | None = None,
        verify_sha256: bool = True,
        sample_rate: int = SFX_KIT_SAMPLE_RATE,
    ) -> PlannedSfxCue:
        """Resolve & verify `.wav` and build exact FFmpeg placement plan for a sound cue."""
        sound = self.get(sound_id)
        wav_path = self.resolve_wav_path(sound_id, verify_sha256=verify_sha256)
        return plan_sfx_cue(
            sound,
            t_event=t_event,
            input_index=input_index,
            output_pad=output_pad,
            rate=rate,
            overlaps_voiceover=overlaps_voiceover,
            extra_gain_db=extra_gain_db,
            trim_end_sec=trim_end_sec,
            wav_path=wav_path,
            sample_rate=sample_rate,
        )


def _safe_strip_tar_member(member_name: str, expected_prefix: str | None) -> str | None:
    """Strip single top-level directory from a GitHub tarball member and reject traversal."""
    if "\x00" in member_name or "\\" in member_name:
        raise SfxKitSecurityError(f"Unsafe characters in tar member: {member_name!r}")
    normalized = member_name.lstrip("./")
    if not normalized or member_name.startswith("/"):
        raise SfxKitSecurityError(f"Absolute or empty tar member forbidden: {member_name!r}")

    parts = [p for p in normalized.split("/") if p]
    if any(p in (".", "..") for p in parts):
        raise SfxKitSecurityError(f"Path traversal member forbidden in tarball: {member_name!r}")

    if expected_prefix is not None:
        if parts[0] != expected_prefix:
            raise SfxKitSecurityError(
                f"Unexpected top-level prefix in tarball member {member_name!r}; expected {expected_prefix!r}"
            )
        rel_parts = parts[1:]
    else:
        rel_parts = parts

    if not rel_parts:
        return None
    return "/".join(rel_parts)


def extract_verified_tarball(
    tarball_path: str | Path,
    dest_dir: str | Path,
    *,
    expected_tarball_sha256: str = SFX_KIT_TARBALL_SHA256,
    expected_sounds_json_sha256: str | None = SFX_KIT_SOUNDS_JSON_SHA256,
    verify_all_wavs: bool = False,
    verify_sound_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Verify tarball SHA-256, safely extract without symlinks/traversal, and verify manifest/WAVs."""
    tb_path = Path(tarball_path)
    actual_tb_sha = sha256_file(tb_path)
    expected_tb = expected_tarball_sha256.strip().lower()
    if actual_tb_sha != expected_tb:
        raise SfxKitIntegrityError(
            f"Tarball SHA-256 mismatch for {tb_path}: expected {expected_tb}, got {actual_tb_sha}"
        )

    dest = Path(dest_dir)
    if dest.is_symlink():
        raise SfxKitSecurityError(f"Destination cache directory cannot be a symlink: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)

    staging_root = Path(tempfile.mkdtemp(prefix="wyzowl_sfx_extract_", dir=str(dest.parent)))
    try:
        staging_real = os.path.realpath(staging_root)
        extracted_files = 0
        with tarfile.open(tb_path, mode="r:gz") as tf:
            members = tf.getmembers()
            if not members:
                raise SfxKitIntegrityError("Tarball is empty")

            top_prefixes: set[str] = set()
            for m in members:
                raw_name = m.name.lstrip("./")
                if not raw_name:
                    continue
                top_prefixes.add(raw_name.split("/", 1)[0])
            single_prefix = next(iter(top_prefixes)) if len(top_prefixes) == 1 else None

            for member in members:
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise SfxKitSecurityError(
                        f"Forbidden non-regular tar member (symlink/link/device): {member.name!r}"
                    )
                if not (member.isfile() or member.isdir()):
                    raise SfxKitSecurityError(f"Unsupported tar member type: {member.name!r}")

                rel = _safe_strip_tar_member(member.name, single_prefix)
                if rel is None:
                    continue
                target = staging_root / Path(*rel.split("/"))
                target_real = os.path.realpath(target)
                if not target_real.startswith(staging_real + os.sep):
                    raise SfxKitSecurityError(f"Tar member escapes staging directory: {member.name!r}")

                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    src_fh = tf.extractfile(member)
                    if src_fh is None:
                        raise SfxKitIntegrityError(f"Unable to read tar member bytes: {member.name!r}")
                    with src_fh, target.open("wb") as out_fh:
                        shutil.copyfileobj(src_fh, out_fh)
                    extracted_files += 1

        assert_no_symlinks_in_tree(staging_root)
        catalog = SfxKitCatalog.from_dir(
            staging_root,
            verify_manifest_sha256=(expected_sounds_json_sha256 is not None),
            expected_manifest_sha256=expected_sounds_json_sha256,
        )
        verified_wav_count = 0
        if verify_all_wavs:
            verified_wav_count = catalog.verify_wavs()["verified_count"]
        elif verify_sound_ids:
            verified_wav_count = catalog.verify_wavs(sound_ids=verify_sound_ids)["verified_count"]

        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(staging_root), str(dest))
    except Exception:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)
        raise

    return {
        "ok": True,
        "cache_dir": str(dest),
        "cache_hit": False,
        "repo": SFX_KIT_REPO,
        "version": SFX_KIT_VERSION,
        "commit": SFX_KIT_COMMIT,
        "license": SFX_KIT_LICENSE,
        "tarball_sha256": actual_tb_sha,
        "sounds_json_sha256": catalog.manifest_sha256,
        "sound_count": catalog.sound_count,
        "extracted_files": extracted_files,
        "verified_wav_count": verified_wav_count,
    }


def ensure_sfx_kit(
    cache_dir: str | Path,
    *,
    tarball_url: str = SFX_KIT_TARBALL_URL,
    expected_tarball_sha256: str = SFX_KIT_TARBALL_SHA256,
    expected_sounds_json_sha256: str = SFX_KIT_SOUNDS_JSON_SHA256,
    verify_all_wavs: bool = False,
    verify_sound_ids: Sequence[str] | None = None,
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    """Ensure pinned `wyzowl/sfx-kit` v1.0.0 exists in cache_dir with SHA-256 verification.

    - Fast path on valid cache hit (zero network calls).
    - Downloads pinned GitHub tarball over HTTPS on cache miss, verifies tarball SHA-256 and
      `sounds.json` SHA-256, and emits an explicit Hugging Face mirror fallback notice on error.
    """
    dest = Path(cache_dir)
    if dest.is_symlink():
        raise SfxKitSecurityError(f"Cache directory cannot be a symlink: {dest}")

    manifest_path = dest / "sounds.json"
    if dest.is_dir() and manifest_path.is_file():
        assert_no_symlinks_in_tree(dest)
        catalog = SfxKitCatalog.from_dir(
            dest,
            verify_manifest_sha256=True,
            expected_manifest_sha256=expected_sounds_json_sha256,
        )
        verified_wav_count = 0
        if verify_all_wavs:
            verified_wav_count = catalog.verify_wavs()["verified_count"]
        elif verify_sound_ids:
            verified_wav_count = catalog.verify_wavs(sound_ids=verify_sound_ids)["verified_count"]
        return {
            "ok": True,
            "cache_dir": str(dest),
            "cache_hit": True,
            "repo": SFX_KIT_REPO,
            "version": SFX_KIT_VERSION,
            "commit": SFX_KIT_COMMIT,
            "license": SFX_KIT_LICENSE,
            "sounds_json_sha256": catalog.manifest_sha256,
            "sound_count": catalog.sound_count,
            "verified_wav_count": verified_wav_count,
        }

    if not isinstance(tarball_url, str) or not tarball_url.startswith("https://"):
        raise SfxKitSecurityError(f"Refusing non-HTTPS tarball URL: {tarball_url!r}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_tarball_name = tempfile.mkstemp(
        prefix="wyzowl_sfx_kit_", suffix=".tar.gz", dir=str(dest.parent)
    )
    os.close(fd)
    tmp_tarball = Path(tmp_tarball_name)
    try:
        req = urllib.request.Request(
            tarball_url,
            headers={"User-Agent": f"explainer-3d-sfx-kit/{SFX_KIT_VERSION}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp, tmp_tarball.open("wb") as out_fh:  # nosec B310 - scheme strictly validated to https:// above
                shutil.copyfileobj(resp, out_fh)
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError(
                f"Failed to download {SFX_KIT_REPO} v{SFX_KIT_VERSION} ({SFX_KIT_COMMIT}) from "
                f"{tarball_url}: {exc}. Fallback mirror available at {SFX_KIT_HF_MIRROR} "
                f"(verify sounds.json SHA-256 == {expected_sounds_json_sha256})."
            ) from exc

        return extract_verified_tarball(
            tmp_tarball,
            dest,
            expected_tarball_sha256=expected_tarball_sha256,
            expected_sounds_json_sha256=expected_sounds_json_sha256,
            verify_all_wavs=verify_all_wavs,
            verify_sound_ids=verify_sound_ids,
        )
    finally:
        if tmp_tarball.exists():
            tmp_tarball.unlink()


def get_pin_metadata() -> dict[str, str]:
    """Return immutable provenance metadata for manifests and notices."""
    return {
        "repo": SFX_KIT_REPO,
        "version": SFX_KIT_VERSION,
        "commit": SFX_KIT_COMMIT,
        "license": SFX_KIT_LICENSE,
        "tarball_url": SFX_KIT_TARBALL_URL,
        "tarball_sha256": SFX_KIT_TARBALL_SHA256,
        "sounds_json_sha256": SFX_KIT_SOUNDS_JSON_SHA256,
        "hf_mirror": SFX_KIT_HF_MIRROR,
    }


def _emit_output(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pinned wyzowl/sfx-kit v1.0.0 (CC0-1.0) fetch, SHA-256 verify, and FFmpeg cue planner."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="Fetch and verify wyzowl/sfx-kit into cache directory")
    p_fetch.add_argument("--cache-dir", type=Path, required=True, help="Target cache directory")
    p_fetch.add_argument("--verify-all", action="store_true", help="Verify SHA-256 of all WAV files")
    p_fetch.add_argument("--sound-id", action="append", default=None, help="Verify specific sound ID(s)")
    p_fetch.add_argument("--json", action="store_true", dest="as_json")

    p_verify = sub.add_parser("verify", help="Verify an already-cached wyzowl/sfx-kit directory")
    p_verify.add_argument("--cache-dir", type=Path, required=True, help="Cached kit directory")
    p_verify.add_argument("--verify-all", action="store_true", help="Verify SHA-256 of all WAV files")
    p_verify.add_argument("--sound-id", action="append", default=None, help="Verify specific sound ID(s)")
    p_verify.add_argument(
        "--no-manifest-pin",
        action="store_true",
        help="Skip pinned sounds.json SHA-256 check (for custom/synthetic test catalogs only)",
    )
    p_verify.add_argument("--json", action="store_true", dest="as_json")

    p_list = sub.add_parser("list", help="Filter sounds by category and/or tags")
    p_list.add_argument("--cache-dir", type=Path, required=True)
    p_list.add_argument("--category", default=None)
    p_list.add_argument("--tag", action="append", default=None)
    p_list.add_argument("--any-tag", action="store_true", help="Match any tag instead of all tags")
    p_list.add_argument("--no-manifest-pin", action="store_true")
    p_list.add_argument("--json", action="store_true", dest="as_json")

    p_plan = sub.add_parser("plan", help="Plan FFmpeg placement and voiceover ducking for one sound")
    p_plan.add_argument("--cache-dir", type=Path, required=True)
    p_plan.add_argument("--sound-id", required=True)
    p_plan.add_argument("--t-event", type=float, required=True)
    p_plan.add_argument("--rate", type=float, default=1.0)
    p_plan.add_argument("--input-index", type=int, default=1)
    p_plan.add_argument("--output-pad", default="[sfx0]")
    p_plan.add_argument("--overlaps-voiceover", action="store_true")
    p_plan.add_argument("--extra-gain-db", type=float, default=0.0)
    p_plan.add_argument("--trim-end-sec", type=float, default=None)
    p_plan.add_argument("--no-manifest-pin", action="store_true")
    p_plan.add_argument("--json", action="store_true", dest="as_json")

    args = parser.parse_args(argv)

    try:
        if args.command == "fetch":
            res = ensure_sfx_kit(
                args.cache_dir,
                verify_all_wavs=args.verify_all,
                verify_sound_ids=args.sound_id,
            )
            _emit_output(res, args.as_json)
            return 0

        if args.command == "verify":
            assert_no_symlinks_in_tree(args.cache_dir)
            catalog = SfxKitCatalog.from_dir(
                args.cache_dir,
                verify_manifest_sha256=not args.no_manifest_pin,
            )
            if args.verify_all:
                v_res = catalog.verify_wavs()
            elif args.sound_id:
                v_res = catalog.verify_wavs(sound_ids=args.sound_id)
            else:
                v_res = {"ok": True, "verified_count": 0, "manifest_sha256": catalog.manifest_sha256}
            v_res["sound_count"] = catalog.sound_count
            v_res["cache_dir"] = str(args.cache_dir)
            _emit_output(v_res, args.as_json)
            return 0

        if args.command == "list":
            catalog = SfxKitCatalog.from_dir(
                args.cache_dir,
                verify_manifest_sha256=not args.no_manifest_pin,
            )
            hits = catalog.find(
                category=args.category,
                tags=args.tag,
                match_all_tags=not args.any_tag,
            )
            _emit_output(
                {
                    "ok": True,
                    "count": len(hits),
                    "sounds": [
                        {
                            "id": s["id"],
                            "category": s.get("category"),
                            "file": s.get("file"),
                            "tags": s.get("tags", []),
                            "sync_at": (s.get("sync") or {}).get("at"),
                            "under_voiceover_db": s.get("under_voiceover_db"),
                        }
                        for s in hits
                    ],
                },
                args.as_json,
            )
            return 0

        if args.command == "plan":
            catalog = SfxKitCatalog.from_dir(
                args.cache_dir,
                verify_manifest_sha256=not args.no_manifest_pin,
            )
            planned = catalog.plan_cue(
                args.sound_id,
                t_event=args.t_event,
                input_index=args.input_index,
                output_pad=args.output_pad,
                rate=args.rate,
                overlaps_voiceover=args.overlaps_voiceover,
                extra_gain_db=args.extra_gain_db,
                trim_end_sec=args.trim_end_sec,
                verify_sha256=True,
            )
            _emit_output({"ok": True, "cue": planned.to_dict()}, args.as_json)
            return 0
    except (SfxKitError, RuntimeError) as exc:
        err = {"ok": False, "error": str(exc)}
        if getattr(args, "as_json", False):
            print(json.dumps(err, indent=2, ensure_ascii=False))
        else:
            print(f"wyzowl/sfx-kit error: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
