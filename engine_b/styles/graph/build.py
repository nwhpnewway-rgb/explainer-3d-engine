#!/usr/bin/env python3
"""Engine B /graph: spec.json -> smooth line graph with animated count-up (1080x1920, 4 s).

Usage:
    python3 build.py <spec.json> [--dry-run] [--snap 1.5,3.2]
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
    "label": "",
    "values": None,
    "labels": [],
    "final": None,
    "prefix": "",
    "suffix": "",
    "decimals": 0,
    "accent": "#2563EB",
    "dark": False,
}


def check(spec: dict[str, Any]) -> None:
    v = spec["values"]
    if not isinstance(v, list) or len(v) < 2 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in v):
        sys.exit('spec: "values" needs 2 or more numbers, all 0 or above')
    if max(v) <= 0:
        sys.exit("spec: at least one value must be above 0")
    if spec.get("accent") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(spec["accent"])):
        sys.exit('spec: "accent" must be a hex colour like "#2563EB"')


if __name__ == "__main__":
    anim.build(HERE / "template.html", DEFAULTS, duration_fn=lambda _s: 4.0, three=False, gsap=True, check=check)
