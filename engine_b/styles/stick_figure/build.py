#!/usr/bin/env python3
"""Engine B /stick-figure (`stick_figure_experimental`) CLI builder & planner.

Ported from artemnovitckii/claude-animation-skills@e225238a715e5533c0c8f1579eb159a2b849760a (MIT)
with STRICT removal of 1 GB local voice/ASR model downloads (0% gTTS, 0% paid API).
Audio is wired to free cloud/neural TTS (OmniVoice / edge-tts EN 0.95x) + wyzowl/sfx-kit (CC0-1.0).
Strictly isolated as an experimental lane separate from locked HaRiEN V2 TOV 4-Mascot Gouache assets.

Usage:
    python3 build.py <spec.json> [--dry-run] [--aspect 9:16|16:9] [--sfx-kit-dir <dir>]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ENGINE_B_ROOT = HERE.parents[1]
if str(ENGINE_B_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_B_ROOT))

from kit import anim  # noqa: E402
from spec_validator import validate_engine_b_spec  # noqa: E402


def build_stick_figure_plan(
    spec_path: Path,
    *,
    dry_run: bool = True,
    aspect_override: str | None = None,
    sfx_kit_dir: Path | None = None,
    clean_master: bool = True,
    out_video: Path | None = None,
) -> dict[str, Any]:
    if spec_path.is_symlink():
        raise RuntimeError(f"Symlink spec path is forbidden: {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if aspect_override:
        spec["aspect"] = aspect_override

    val = validate_engine_b_spec(spec, style="stick_figure_experimental", spec_path=spec_path)
    if not val["ok"]:
        raise ValueError("Invalid stick-figure spec: " + "; ".join(val["errors"]))

    aspect, width, height = anim.resolve_aspect_canvas(spec)
    duration_sec = float(spec.get("duration_sec") or 15.0)
    fps = int(spec.get("fps") or 30)
    out_mp4 = out_video or spec_path.with_suffix(".mp4")

    plan: dict[str, Any] = {
        "mode": "dry_run" if dry_run else "render",
        "style": "stick_figure_experimental",
        "spec_path": str(spec_path.resolve()),
        "aspect": aspect,
        "width": width,
        "height": height,
        "fps": fps,
        "duration_sec": duration_sec,
        "clean_master_zero_text": bool(clean_master),
        "tts_route": "OmniVoice / edge-tts EN 0.95x (0% gTTS, 0% paid API, 0% local 1GB models)",
        "brand_isolation": "experimental_lane_strictly_separate_from_4_mascot_gouache",
        "output": str(out_mp4),
        "renderer": str(HERE / "engine" / "render.mjs"),
    }

    if spec.get("sfx_kit") or spec.get("sfx_kit_cues"):
        resolved_kit = sfx_kit_dir
        if resolved_kit is None and os.environ.get("WYZOWL_SFX_KIT_DIR", "").strip():
            resolved_kit = Path(os.environ["WYZOWL_SFX_KIT_DIR"].strip())
        if resolved_kit is not None:
            plan["sfx_kit"] = anim.plan_engine_b_sfx_audio(spec, resolved_kit, target_lufs=-14.1)

    if not dry_run:
        cmd = [
            "node",
            str(HERE / "engine" / "render.mjs"),
            "video",
            str(out_mp4),
            "--aspect",
            aspect,
            "--fps",
            str(fps),
            "--duration",
            str(duration_sec),
        ]
        if clean_master:
            cmd.append("--clean-master")
        else:
            cmd.append("--with-captions")
        subprocess.run(cmd, check=True)
    return plan


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print("usage: build.py <spec.json> [--dry-run] [--aspect 9:16|16:9] [--sfx-kit-dir <dir>] [--out <mp4>]")
        return 0

    dry_run = "--dry-run" in args
    aspect_override: str | None = None
    sfx_kit_dir: Path | None = None
    out_video: Path | None = None
    clean_master = "--with-captions" not in args
    skip: set[int] = set()
    for flag in ("--aspect", "--sfx-kit-dir", "--out"):
        if flag in args:
            idx = args.index(flag)
            if idx + 1 >= len(args):
                sys.exit(f"error: {flag} requires a value")
            val = args[idx + 1]
            if flag == "--aspect":
                aspect_override = val
            elif flag == "--sfx-kit-dir":
                sfx_kit_dir = Path(val)
            elif flag == "--out":
                out_video = Path(val)
            skip.update({idx, idx + 1})

    positional = [a for i, a in enumerate(args) if i not in skip and not a.startswith("--")]
    if not positional:
        sys.exit("error: missing <spec.json> path")

    plan = build_stick_figure_plan(
        Path(positional[0]),
        dry_run=dry_run,
        aspect_override=aspect_override,
        sfx_kit_dir=sfx_kit_dir,
        clean_master=clean_master,
        out_video=out_video,
    )
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
