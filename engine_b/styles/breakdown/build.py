#!/usr/bin/env python3
"""Engine B /breakdown: spec.json -> 3D exploded view with 6 labelled layers (1080x1920, 4.2 s).

Usage:
    python3 build.py <spec.json> [--dry-run] [--snap 1.0,3.6]
"""

from __future__ import annotations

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
    "title": "Phone",
    "subtitle": "Exploded view",
    "labels": [
        ["Cover glass", "toughened · 0.6 mm"],
        ["OLED display", "6.3 in · 120 Hz"],
        ["Titanium frame", "grade 5 · 7.8 mm"],
        ["Logic board", "3 nm chip · 8 GB"],
        ["Battery", "3,582 mAh"],
        ["Back glass", "matte · magnet ring"],
    ],
    "time": "9:41",
    "date": "Saturday 1 November",
    "accent": "#F08A5D",
}


def check(spec: dict[str, Any]) -> None:
    lb = spec["labels"]
    if not isinstance(lb, list) or len(lb) != 6 or not all(isinstance(x, list) and 1 <= len(x) <= 2 for x in lb):
        sys.exit('spec: "labels" needs 6 entries, top layer first, each ["Name", "short note"] (use ["", ""] to hide)')
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(spec["accent"])):
        sys.exit('spec: "accent" must be a hex colour like "#F08A5D"')
    for name, *note in lb:
        if len(str(name)) > 16 or (note and len(str(note[0])) > 22):
            print(f'note: "{name}" is long for the label column (names ~16, notes ~22 characters)')


if __name__ == "__main__":
    anim.build(HERE / "template.html", DEFAULTS, duration_fn=lambda _s: 4.2, three=True, gsap=False, check=check)
