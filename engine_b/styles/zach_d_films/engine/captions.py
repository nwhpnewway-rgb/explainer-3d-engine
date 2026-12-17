#!/usr/bin/env python3
"""Turns word timings into the CAPTIONS list for src/shots.js: 1 to 3 words per caption, broken at punctuation.

Usage:
    python3 captions.py <voiceover.words.json>
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SMALL = {
    "a",
    "an",
    "the",
    "at",
    "to",
    "of",
    "in",
    "on",
    "and",
    "or",
    "but",
    "for",
    "with",
    "by",
    "it",
    "is",
    "like",
    "as",
    "so",
}


def chunks(words: list[dict[str, Any]], maxw: int = 3, maxc: int = 18) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for i, w in enumerate(words):
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        stop = re.search(r"[.,?!;:]$", w["w"])
        dangling = w["w"].lower() in SMALL and i + 1 < len(words) and len(cur) < maxw + 1
        if stop or ((len(cur) >= maxw or len(text) >= maxc) and not dangling):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def format_captions_js(words: list[dict[str, Any]]) -> str:
    if not words:
        return "export const CAPTIONS = [];\nexport const DURATION = 0.00;\n"
    lines = ["export const CAPTIONS = ["]
    groups = chunks(words)
    for i, g in enumerate(groups):
        text = re.sub(r"[.,;:]+$", "", " ".join(x["w"] for x in g)).replace("'", "\\'")
        end = f", {g[-1]['e'] + 0.3:.2f}" if i == len(groups) - 1 else ""
        lines.append(f"  [{g[0]['s']:.2f}, '{text}'{end}],")
    lines.append("];")
    lines.append(f"export const DURATION = {words[-1]['e'] + 0.5:.2f};")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        sys.exit(__doc__)
    src = Path(args[0])
    if src.is_symlink():
        sys.exit(f"Symlink input path is forbidden: {src}")
    words = json.loads(src.read_text(encoding="utf-8"))
    sys.stdout.write(format_captions_js(words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
