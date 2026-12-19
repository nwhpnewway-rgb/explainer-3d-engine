#!/usr/bin/env python3
"""Engine B /vox (`vox_paper_collage`): paper-collage explainer scene with native 9:16 or 16:9 aspect.

Ported from artemnovitckii/claude-animation-skills@e225238a715e5533c0c8f1579eb159a2b849760a (MIT).

Usage:
    python3 build.py <spec.json> [--dry-run] [--snap 0.6,1.7,2.6,4.0] [--aspect 9:16|16:9]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ENGINE_B_ROOT = HERE.parents[1]
if str(ENGINE_B_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_B_ROOT))

from kit import anim  # noqa: E402

DEFAULTS: dict[str, Any] = {
    "title": ["Why planes", "avoid Tibet"],
    "highlight": "Tibet",
    "label": "avg 14,800 ft",
    "region": "TIBET",
    "from": "EUROPE",
    "to": "EAST ASIA",
    "accent": "#ffd800",
    "line": "#e0261c",
    "aspect": "9:16",
    "clean_master_zero_text": False,
    "world": json.loads((HERE / "world.json").read_text(encoding="utf-8")),
}


def check(spec: dict[str, Any]) -> None:
    title = spec["title"]
    if not isinstance(title, list) or not (1 <= len(title) <= 2):
        sys.exit('spec: "title" takes 1 or 2 short lines')
    if spec["highlight"] and not any(spec["highlight"] in line for line in title):
        sys.exit(
            f'spec: "highlight" must appear verbatim in title ({spec["highlight"]!r} not found)'
        )
    for k in ("accent", "line"):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(spec[k])):
            sys.exit(f'spec: "{k}" must be a 6-digit hex colour like #ffd800')


def duration_fn(spec: dict[str, Any]) -> float:
    raw = spec.get("duration_sec")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and float(raw) > 0:
        return float(raw)
    return 4.4


if __name__ == "__main__":
    anim.build(
        HERE / "template.html",
        DEFAULTS,
        duration_fn=duration_fn,
        three=True,
        gsap=False,
        check=check,
        style_name="vox_paper_collage",
    )
