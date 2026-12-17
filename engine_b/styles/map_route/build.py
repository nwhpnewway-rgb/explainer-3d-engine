#!/usr/bin/env python3
"""Engine B /map-route: spec.json -> white 3D city route with pin drop & ETA card (1080x1920, 4 s).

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
    "destination": None,
    "minutes": None,
    "distance": None,
    "unit": "km",
    "places": ["North Quay", "Botanic Gardens", "Market Hall", "Elm Park", "The Canal"],
    "accent": "#2f7cf6",
    "seed": 7,
}


def check(spec: dict[str, Any]) -> None:
    if not spec["destination"] or spec["minutes"] is None or spec["distance"] is None:
        sys.exit('spec: "destination", "minutes" and "distance" are required')
    if spec["unit"] not in ("km", "mi"):
        sys.exit('spec: "unit" must be "km" or "mi"')
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(spec["accent"])):
        sys.exit('spec: "accent" must be a hex colour like "#2f7cf6"')
    if len(str(spec["destination"])) > 26:
        print("note: a destination over ~26 characters makes a wide card; shorten it if the sheet looks cramped")
    spec["places"] = (list(spec["places"]) + [""] * 5)[:5]


if __name__ == "__main__":
    anim.build(HERE / "template.html", DEFAULTS, duration_fn=lambda _s: 4.0, three=True, gsap=False, check=check)
