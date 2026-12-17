#!/usr/bin/env python3
"""Pure-stdlib word timing alignment for Engine B captions.

Refactored from artemnovitckii/claude-animation-skills@53f914f7c694b4d4db707e34ebf9af5b3fc18814
with heavy local ASR models completely removed. Consumes word-boundary JSON produced by
HaRiSystem TTS engines (OmniVoice, VieNeu-TTS, edge-tts) or estimates proportional timings
from an approved script + duration, outputting [{"w", "s", "e"}] for captions.py.

Usage:
    python3 kit/words.py --boundaries <word_boundaries.json> [--script <script.txt|json>] --out <out.words.json>
    python3 kit/words.py --script <script.txt|json> --duration 30.0 --out <out.words.json>
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any


def _norm(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def follow_script(heard: list[list[Any]], script: str) -> list[list[Any]]:
    """Respell heard words as written in the script while preserving heard start times."""
    sw = script.split()
    if not sw:
        return []
    sm = difflib.SequenceMatcher(
        a=[_norm(w) for w in sw],
        b=[_norm(str(w[0])) for w in heard],
        autojunk=False,
    )
    start: list[float | None] = [None] * len(sw)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            start[blk.a + k] = float(heard[blk.b + k][1])
    for i in range(len(sw)):
        if start[i] is None:
            lo = next((j for j in range(i - 1, -1, -1) if start[j] is not None), None)
            hi = next((j for j in range(i + 1, len(sw)) if start[j] is not None), None)
            if lo is not None and hi is not None:
                lo_t = float(start[lo])  # type: ignore[arg-type]
                hi_t = float(start[hi])  # type: ignore[arg-type]
                start[i] = lo_t + (hi_t - lo_t) * (i - lo) / (hi - lo)
            elif lo is not None:
                start[i] = float(start[lo]) + 0.3  # type: ignore[arg-type]
            else:
                start[i] = 0.0
    return [[w, float(t or 0.0)] for w, t in zip(sw, start, strict=True)]


def from_word_boundaries(
    boundaries: list[dict[str, Any]],
    script: str | None = None,
    total_duration: float | None = None,
) -> list[dict[str, Any]]:
    """Normalize OmniVoice / VieNeu-TTS / edge-tts word boundaries into [{"w", "s", "e"}]."""
    heard: list[list[Any]] = []
    max_end = 0.0
    for item in boundaries:
        if "w" in item and "s" in item:
            word = str(item["w"]).strip()
            s = float(item["s"])
            e = float(item.get("e", s + 0.35))
        else:
            word = str(item.get("word") or item.get("text") or "").strip()
            if "offset_ms" in item:
                s = float(item["offset_ms"]) / 1000.0
                dur = float(item.get("duration_ms", 350.0)) / 1000.0
                e = s + dur
            else:
                s = float(item.get("start_sec", item.get("start", 0.0)))
                e = float(item.get("end_sec", item.get("end", s + 0.35)))
        if word:
            heard.append([word, s])
            max_end = max(max_end, e)

    aligned = follow_script(heard, script) if script else heard
    dur = float(total_duration) if total_duration is not None else max_end
    out: list[dict[str, Any]] = []
    for i, (w, t) in enumerate(aligned):
        next_t = float(aligned[i + 1][1]) if i + 1 < len(aligned) else dur
        end_t = max(float(t) + 0.05, min(next_t, float(t) + 1.2))
        out.append({"w": str(w), "s": round(float(t), 3), "e": round(end_t, 3)})
    return out


def estimate_word_timings(script: str, duration_sec: float) -> list[dict[str, Any]]:
    """Estimate proportional word timings from script text and target duration (pure stdlib)."""
    words = [w for w in script.split() if w.strip()]
    if not words or duration_sec <= 0:
        return []
    weights = [max(2, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in words]
    total_w = float(sum(weights))
    cursor = 0.0
    out: list[dict[str, Any]] = []
    for word, weight in zip(words, weights, strict=True):
        span = (weight / total_w) * duration_sec
        start = cursor
        end = min(duration_sec, start + min(span, 1.2))
        out.append({"w": word, "s": round(start, 3), "e": round(max(end, start + 0.05), 3)})
        cursor += span
    return out


def _read_script(path: Path) -> str:
    if path.is_symlink():
        raise RuntimeError(f"Symlink script path is forbidden: {path}")
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return " ".join(str(x) for x in parsed)
    return raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Engine B pure-stdlib word timing alignment")
    parser.add_argument("--boundaries", type=Path, help="Word boundary JSON from edge-tts / VieNeu-TTS / OmniVoice")
    parser.add_argument("--script", type=Path, help="Script text or JSON sentence list")
    parser.add_argument("--duration", type=float, default=None, help="Total audio duration in seconds")
    parser.add_argument("--out", type=Path, required=True, help="Output .words.json path")
    args = parser.parse_args(argv)

    script_text = _read_script(args.script) if args.script else None
    if args.boundaries:
        if args.boundaries.is_symlink():
            raise RuntimeError(f"Symlink boundaries path is forbidden: {args.boundaries}")
        raw_b = json.loads(args.boundaries.read_text(encoding="utf-8"))
        words = from_word_boundaries(raw_b, script=script_text, total_duration=args.duration)
    elif script_text and args.duration:
        words = estimate_word_timings(script_text, args.duration)
    else:
        parser.error("Provide --boundaries <json> or both --script and --duration.")
        return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(words, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({len(words)} words)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
