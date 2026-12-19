#!/usr/bin/env python3
"""Engine B /anthropic (`anthropic_locked_horizon`): locked-horizon procedural shader film.

Ported from artemnovitckii/claude-animation-skills@e225238a715e5533c0c8f1579eb159a2b849760a (MIT).

STRICT GPU GUARD:
  - MUST run ONLY with `engine_route: "MAC_MINI_M4_PRO_GPU"`.
  - Fail-closed refusal on GitHub Actions CPU-only runners (`GITHUB_ACTIONS=true`)
    and non-Apple-Silicon hosts for live renders.

Usage (on Mac mini M4 Pro GPU):
    python3 build.py <spec.json> [--dry-run] [--snap 1.0,15.0,25.0] [--aspect 16:9|9:16]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ENGINE_B_ROOT = HERE.parents[1]
if str(ENGINE_B_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_B_ROOT))

from kit import anim  # noqa: E402

BUILT_IN = ["savanna", "steppe", "sea", "dune", "ice", "orbit", "moon", "mars"]
DEFAULTS: dict[str, Any] = {
    "title": "",
    "worlds": ["sea", "dune", "ice"],
    "grain": 1,
    "aspect": "16:9",
    "engine_route": anim.MAC_GPU_ROUTE,
    "clean_master_zero_text": True,
}


def check(spec: dict[str, Any]) -> None:
    if spec.get("engine_route") != anim.MAC_GPU_ROUTE:
        sys.exit(
            f"error: /anthropic requires engine_route='{anim.MAC_GPU_ROUTE}' "
            f"(got {spec.get('engine_route')!r}); CPU-only GHA runners are strictly forbidden."
        )
    worlds = spec.get("worlds") or []
    if not isinstance(worlds, list) or not (2 <= len(worlds) <= 10):
        sys.exit('spec: "worlds" takes a list of 2 to 10 world names')
    unknown = [x for x in worlds if x not in BUILT_IN]
    if unknown and not spec.get("template"):
        sys.exit(
            f'spec: unknown world(s) {", ".join(map(str, unknown))}. Built in: {", ".join(BUILT_IN)}'
        )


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
        three=False,
        gsap=False,
        check=check,
        style_name="anthropic_locked_horizon",
    )
