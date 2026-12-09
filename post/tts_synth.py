#!/usr/bin/env python3
"""Bilingual Neural TTS Synthesizer & WordBoundary Active-Word ASS Generator.

OPSEC & Quality Invariants:
  - 0% gTTS: strictly fail-closed if gTTS / gtts is requested in CLI, config,
    or director spec. Never imports gtts.
  - Default cloud-free neural engine: `edge-tts`
      * EN default voice: en-US-AndrewMultilingualNeural
      * VN default voice: vi-VN-NamMinhNeural
  - Captures real `WordBoundary` millisecond offsets & durations to generate
    synchronized Active-Word highlight `.ass` subtitles (`Be Vietnam Pro`,
    0% '~' tilde in Vietnamese).
  - Supports optional `vieneu_cpu` hook and pre-rendered external WAV
    (`prerecorded_wav` / `--external-wav`) with clean sentence/segment word
    timing distribution so CI requires zero heavy model downloads.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

DEFAULT_TTS_ENGINE = "edge-tts"
DEFAULT_FONT_FAMILY = "Be Vietnam Pro"
DEFAULT_VOICES: dict[str, str] = {
    "en": "en-US-AndrewMultilingualNeural",
    "vi": "vi-VN-NamMinhNeural",
}
SUPPORTED_TTS_ENGINES = (
    "edge-tts",
    "vieneu_cpu",
    "prerecorded_wav",
    "VieNeu-TTS v3 Turbo",
)
FORBIDDEN_GTTS_RE = re.compile(r"(?:^|[^a-z])g[\s_-]*tts(?:$|[^a-z])|google[\s_-]*tts", re.IGNORECASE)


def assert_not_gtts(engine: str | None, context: str = "tts_engine") -> str:
    """Fail-closed guard rejecting gTTS / gtts across CLI, config, and spec."""
    raw = str(engine or "").strip()
    if not raw:
        return DEFAULT_TTS_ENGINE
    if "gtts" in raw.lower() or FORBIDDEN_GTTS_RE.search(raw):
        raise ValueError(
            f"0% gTTS policy violation in {context}: engine '{raw}' is strictly forbidden."
        )
    return raw


def resolve_voice(lang: str, voice_override: str | None = None) -> str:
    """Resolve neural voice identifier for EN or VI."""
    norm = lang.strip().lower()
    if norm not in DEFAULT_VOICES:
        raise ValueError(f"Unsupported TTS language '{lang}' (expected 'en' or 'vi')")
    if voice_override and voice_override.strip():
        assert_not_gtts(voice_override, context="voice")
        return voice_override.strip()
    return DEFAULT_VOICES[norm]


def _format_ass_time_ms(ms: float) -> str:
    total_cs = max(0, int(round(ms / 10.0)))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _validate_vi_tilde(text: str, lang: str, context: str) -> None:
    if lang == "vi" and "~" in text:
        raise ValueError(
            f"Be Vietnam Pro compatibility error: '~' character found in Vietnamese text ({context})"
        )


def distribute_words_across_window(
    text: str,
    start_ms: float,
    end_ms: float,
    *,
    highlight_words: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Distribute word timestamps proportionally by character weight across [start_ms, end_ms]."""
    tokens = [tok for tok in text.strip().split() if tok]
    if not tokens:
        return []
    hi = {w.strip().lower() for w in (highlight_words or set()) if w.strip()}
    span = max(float(len(tokens) * 50.0), float(end_ms) - float(start_ms))
    weights = [max(1, len(tok.strip(",.?!:;\"'()[]"))) for tok in tokens]
    total_w = float(sum(weights))

    out: list[dict[str, Any]] = []
    cursor = float(start_ms)
    for idx, (tok, w) in enumerate(zip(tokens, weights)):
        dur = (span * (w / total_w)) if idx < len(tokens) - 1 else max(50.0, float(start_ms) + span - cursor)
        clean = tok.strip(",.?!:;\"'()[]").lower()
        out.append(
            {
                "word": tok,
                "start_ms": round(cursor, 2),
                "duration_ms": round(max(40.0, dur), 2),
                "end_ms": round(cursor + max(40.0, dur), 2),
                "highlight": clean in hi or tok.lower() in hi,
            }
        )
        cursor += dur
    return out


def build_fallback_word_boundaries_from_spec(
    spec: dict[str, Any],
    lang: str,
    total_duration_ms: float | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic millisecond word boundaries from spec subtitle cues or act narrations."""
    boundaries: list[dict[str, Any]] = []
    acts = spec.get("acts") or []
    spec_dur_ms = float(spec.get("target_duration_sec") or 0.0) * 1000.0
    scale = 1.0
    if total_duration_ms and total_duration_ms > 0 and spec_dur_ms > 0:
        scale = total_duration_ms / spec_dur_ms

    for act in acts:
        cues = act.get("subtitles") or []
        if cues:
            for cue in cues:
                txt = str((cue.get("text") or {}).get(lang, "")).strip()
                if not txt:
                    continue
                _validate_vi_tilde(txt, lang, f"{act.get('name')}.subtitles")
                s_ms = float(cue["start_sec"]) * 1000.0 * scale
                e_ms = float(cue["end_sec"]) * 1000.0 * scale
                hi = set((cue.get("highlight_words") or {}).get(lang, []) or [])
                boundaries.extend(
                    distribute_words_across_window(txt, s_ms, e_ms, highlight_words=hi)
                )
        else:
            narr = str((act.get("narration") or {}).get(lang, "")).strip()
            if narr:
                _validate_vi_tilde(narr, lang, f"{act.get('name')}.narration")
                s_ms = float(act.get("start_sec", 0.0)) * 1000.0 * scale
                e_ms = float(act.get("end_sec", 0.0)) * 1000.0 * scale
                boundaries.extend(distribute_words_across_window(narr, s_ms, e_ms))
    return boundaries


def build_active_word_ass_from_boundaries(
    word_boundaries: list[dict[str, Any]],
    *,
    spec: dict[str, Any],
    lang: str,
    canvas_width: int = 1080,
    canvas_height: int = 1920,
    max_words_per_cue: int = 4,
    max_chars_per_cue: int = 28,
) -> str:
    """Render synchronized Active-Word Highlight ASS script from millisecond word boundaries."""
    font_family = (spec.get("render_config") or {}).get("font_family") or DEFAULT_FONT_FAMILY
    margin_v = int(round(canvas_height * 0.35))
    font_size = 62 if canvas_width == 1080 else 54

    # Collect spec highlight vocabulary for extra orange accent emphasis
    highlight_vocab: set[str] = set()
    for act in spec.get("acts") or []:
        for cue in act.get("subtitles") or []:
            for w in (cue.get("highlight_words") or {}).get(lang, []) or []:
                if isinstance(w, str) and w.strip():
                    highlight_vocab.add(w.strip().lower())

    lines = [
        "[Script Info]",
        f"Title: {spec.get('spec_id', 'explainer')}_{lang}",
        "ScriptType: v4.00+",
        f"PlayResX: {canvas_width}",
        f"PlayResY: {canvas_height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: ActiveWord,{font_family},{font_size},&H0000D4FF,&H00FFFFFF,&H000A1628,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,4,1,2,48,48,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    # Group sequential word boundaries into punchy 3-4 word vertical-video subtitle lines
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in word_boundaries:
        word = str(item.get("word") or item.get("text") or "").strip()
        if not word:
            continue
        _validate_vi_tilde(word, lang, "word_boundary")
        start_ms = float(item.get("start_ms", 0.0))
        dur_ms = float(
            item.get("duration_ms")
            if item.get("duration_ms") is not None
            else max(50.0, float(item.get("end_ms", start_ms + 120.0)) - start_ms)
        )
        end_ms = float(item.get("end_ms", start_ms + dur_ms))
        normalized_item = {
            "word": word,
            "start_ms": start_ms,
            "duration_ms": max(40.0, dur_ms),
            "end_ms": max(start_ms + 40.0, end_ms),
            "highlight": bool(item.get("highlight", False)),
        }
        if current:
            prev_end = current[-1]["end_ms"]
            projected_chars = sum(len(x["word"]) + 1 for x in current) + len(word)
            gap_ms = start_ms - prev_end
            if (
                len(current) >= max_words_per_cue
                or projected_chars > max_chars_per_cue
                or gap_ms > 550.0
                or current[-1]["word"].endswith((".", "?", "!"))
            ):
                groups.append(current)
                current = []
        current.append(normalized_item)
    if current:
        groups.append(current)

    for grp in groups:
        cue_start = grp[0]["start_ms"]
        cue_end = max(grp[-1]["end_ms"], cue_start + 120.0)
        styled_tokens: list[str] = []
        cursor_ms = cue_start
        for item in grp:
            # Absorb brief inter-word pause into karaoke timing without introducing double-spaces
            lead_gap = max(0.0, item["start_ms"] - cursor_ms)
            lead_tag = ""
            if lead_gap >= 20.0:
                lead_cs = max(1, int(round(lead_gap / 10.0)))
                lead_tag = f"{{\\k{lead_cs}}}"
            word_cs = max(4, int(round(item["duration_ms"] / 10.0)))
            raw_word = item["word"]
            esc_word = _escape_ass_text(raw_word)
            stripped = raw_word.strip(",.?!:;\"'()[]").lower()
            is_hi = item["highlight"] or stripped in highlight_vocab or raw_word.lower() in highlight_vocab
            if is_hi:
                styled_tokens.append(
                    f"{lead_tag}{{\\kf{word_cs}\\c&H001673F9&}}{esc_word}{{\\c&H0000D4FF&}}"
                )
            else:
                styled_tokens.append(f"{lead_tag}{{\\kf{word_cs}}}{esc_word}")
            cursor_ms = item["end_ms"]
        ass_text = " ".join(styled_tokens)
        lines.append(
            f"Dialogue: 0,{_format_ass_time_ms(cue_start)},{_format_ass_time_ms(cue_end)},ActiveWord,,0,0,0,,{ass_text}"
        )

    return "\n".join(lines) + "\n"


def probe_wav_duration_ms(wav_path: Path) -> float:
    """Measure WAV audio duration in milliseconds via stdlib wave (or ffprobe fallback)."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return (frames / float(rate)) * 1000.0
    except wave.Error:
        pass
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"Unable to measure audio duration for {wav_path}: {proc.stderr.strip()}")
    return float(proc.stdout.strip()) * 1000.0


async def _edge_tts_synthesize_segment(
    text: str,
    voice: str,
    out_mp3: Path,
    rate: str = "+0%",
) -> list[dict[str, Any]]:
    """Synthesize a single narration segment with edge-tts and capture WordBoundary ms events."""
    try:
        import edge_tts  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "edge-tts package is not installed; install via `pip install edge-tts` or pass --external-wav."
        ) from exc

    # Prefer explicit WordBoundary mode when supported by the installed edge-tts version
    try:
        comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
    except TypeError:
        comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)

    audio_chunks = bytearray()
    boundaries: list[dict[str, Any]] = []
    async for chunk in comm.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_chunks.extend(chunk["data"])
        elif ctype == "WordBoundary":
            # edge-tts emits 100-nanosecond ticks -> convert to milliseconds
            offset_ms = float(chunk.get("offset", 0)) / 10_000.0
            dur_ms = float(chunk.get("duration", 0)) / 10_000.0
            word_txt = str(chunk.get("text", "")).strip()
            if word_txt:
                boundaries.append(
                    {
                        "word": word_txt,
                        "start_ms": round(offset_ms, 2),
                        "duration_ms": round(max(40.0, dur_ms), 2),
                        "end_ms": round(offset_ms + max(40.0, dur_ms), 2),
                    }
                )
    if not audio_chunks:
        raise RuntimeError(f"edge-tts returned empty audio stream for voice '{voice}'")
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(bytes(audio_chunks))
    return boundaries


def _convert_audio_to_pcm_wav(src_audio: Path, out_wav: Path, sample_rate: int = 48000) -> float:
    """Convert MP3/WAV audio to 48kHz 16-bit stereo PCM WAV via FFmpeg and return duration in ms."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_audio),
        "-ar",
        str(sample_rate),
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg WAV conversion failed: {proc.stderr.strip()}")
    return probe_wav_duration_ms(out_wav)


def _concat_wav_segments_with_gaps(
    segment_wavs: list[tuple[Path, float]],
    out_wav: Path,
    sample_rate: int = 48000,
) -> float:
    """Concatenate segment WAVs with deterministic inter-act silence padding into one episode WAV."""
    if not segment_wavs:
        raise ValueError("No audio segments provided to concatenate")

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if len(segment_wavs) == 1:
        shutil.copyfile(segment_wavs[0][0], out_wav)
        return probe_wav_duration_ms(out_wav)

    with tempfile.TemporaryDirectory(prefix="tts_concat_") as tmp:
        tmp_dir = Path(tmp)
        concat_entries: list[str] = []
        for idx, (wav_path, pad_after_ms) in enumerate(segment_wavs):
            concat_entries.append(f"file '{wav_path.resolve().as_posix()}'")
            if pad_after_ms >= 20.0:
                gap_wav = tmp_dir / f"gap_{idx:03d}.wav"
                gap_sec = pad_after_ms / 1000.0
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"anullsrc=r={sample_rate}:cl=stereo",
                        "-t",
                        f"{gap_sec:.3f}",
                        "-c:a",
                        "pcm_s16le",
                        str(gap_wav),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                concat_entries.append(f"file '{gap_wav.resolve().as_posix()}'")

        list_file = tmp_dir / "concat.txt"
        list_file.write_text("\n".join(concat_entries) + "\n", encoding="utf-8")
        proc = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-ar",
                str(sample_rate),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg TTS segment concat failed: {proc.stderr.strip()}")
    return probe_wav_duration_ms(out_wav)


def synthesize_bilingual_track(
    spec: dict[str, Any],
    *,
    lang: str,
    out_dir: Path,
    engine: str = DEFAULT_TTS_ENGINE,
    voice: str | None = None,
    rate: str = "+0%",
    external_wav: Path | None = None,
    narration_segments: list[dict[str, Any]] | None = None,
    canvas_width: int = 1080,
    canvas_height: int = 1920,
) -> dict[str, Any]:
    """Synthesize spoken WAV + WordBoundary JSON + Active-Word ASS for one language (0% gTTS)."""
    assert_not_gtts(engine, context="engine")
    spec_rc_engine = (spec.get("render_config") or {}).get("tts_engine")
    if spec_rc_engine:
        assert_not_gtts(str(spec_rc_engine), context="spec.render_config.tts_engine")

    norm_lang = lang.strip().lower()
    if norm_lang not in ("en", "vi"):
        raise ValueError(f"Unsupported language '{lang}' (expected 'en' or 'vi')")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_wav = out_dir / f"tts_{norm_lang}.wav"
    out_bounds = out_dir / f"word_boundaries_{norm_lang}.json"
    out_ass = out_dir / f"subtitles_{norm_lang}.ass"

    resolved_voice = resolve_voice(norm_lang, voice)
    engine_key = engine.strip().lower()

    # Path A: Pre-rendered external WAV hook (offline smoke tests or external VieNeu-TTS WAV)
    if external_wav is not None or engine_key == "prerecorded_wav":
        if external_wav is None or not Path(external_wav).is_file():
            raise FileNotFoundError(
                f"External pre-rendered WAV not found: {external_wav}"
            )
        dur_ms = _convert_audio_to_pcm_wav(Path(external_wav), out_wav)
        boundaries = build_fallback_word_boundaries_from_spec(
            spec, norm_lang, total_duration_ms=dur_ms
        )
        source_mode = "prerecorded_wav"
    elif engine_key in ("vieneu_cpu", "vieneu-tts v3 turbo"):
        vieneu_cmd = os.environ.get("VIENEU_TTS_CMD", "").strip()
        if not vieneu_cmd:
            raise RuntimeError(
                "vieneu_cpu requested without VIENEU_TTS_CMD or --external-wav; "
                "use --engine edge-tts for cloud-free neural synthesis or supply --external-wav."
            )
        full_text = " ".join(
            str(seg.get("text", "")).strip()
            for seg in (narration_segments or [])
            if str(seg.get("text", "")).strip()
        )
        if not full_text:
            full_text = " ".join(
                str((act.get("narration") or {}).get(norm_lang, "")).strip()
                for act in (spec.get("acts") or [])
            ).strip()
        text_file = out_dir / f"tts_input_{norm_lang}.txt"
        text_file.write_text(full_text, encoding="utf-8")
        proc = subprocess.run(
            [vieneu_cmd, "--lang", norm_lang, "--input-text", str(text_file), "--out-wav", str(out_wav)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not out_wav.is_file():
            raise RuntimeError(f"vieneu_cpu synthesis failed: {proc.stderr.strip()}")
        dur_ms = probe_wav_duration_ms(out_wav)
        boundaries = build_fallback_word_boundaries_from_spec(
            spec, norm_lang, total_duration_ms=dur_ms
        )
        source_mode = "vieneu_cpu"
    elif engine_key == "edge-tts":
        # Normalize segments using render_hud_sub_tts if caller did not pre-normalize
        if narration_segments is None:
            import render_hud_sub_tts as post_mod

            segs = []
            for act in spec.get("acts") or []:
                raw_text = str((act.get("narration") or {}).get(norm_lang, "")).strip()
                if not raw_text:
                    continue
                spoken = post_mod.normalize_narration_for_tts(raw_text, spec, act, norm_lang)
                segs.append(
                    {
                        "act": act.get("name", "Act"),
                        "start_sec": float(act.get("start_sec", 0.0)),
                        "end_sec": float(act.get("end_sec", 0.0)),
                        "text": spoken,
                    }
                )
        else:
            segs = list(narration_segments)

        if not segs:
            raise ValueError(f"No narration segments found for lang='{norm_lang}'")

        all_boundaries: list[dict[str, Any]] = []
        seg_wav_entries: list[tuple[Path, float]] = []
        cursor_ms = 0.0

        with tempfile.TemporaryDirectory(prefix=f"edge_tts_{norm_lang}_") as tmp:
            tmp_dir = Path(tmp)
            for idx, seg in enumerate(segs):
                spoken_text = str(seg.get("text", "")).strip()
                if not spoken_text:
                    continue
                seg_mp3 = tmp_dir / f"seg_{idx:02d}.mp3"
                seg_wav = tmp_dir / f"seg_{idx:02d}.wav"
                raw_bounds = asyncio.run(
                    _edge_tts_synthesize_segment(
                        spoken_text, voice=resolved_voice, out_mp3=seg_mp3, rate=rate
                    )
                )
                seg_dur_ms = _convert_audio_to_pcm_wav(seg_mp3, seg_wav)
                if raw_bounds:
                    for b in raw_bounds:
                        all_boundaries.append(
                            {
                                "word": b["word"],
                                "start_ms": round(cursor_ms + float(b["start_ms"]), 2),
                                "duration_ms": float(b["duration_ms"]),
                                "end_ms": round(cursor_ms + float(b["end_ms"]), 2),
                                "act": seg.get("act"),
                            }
                        )
                else:
                    # Fallback word distribution if voice returned no WordBoundary frames
                    all_boundaries.extend(
                        distribute_words_across_window(
                            spoken_text, cursor_ms, cursor_ms + seg_dur_ms
                        )
                    )
                # Subtle natural 180ms pause between acts
                gap_ms = 180.0 if idx < len(segs) - 1 else 0.0
                seg_wav_entries.append((seg_wav, gap_ms))
                cursor_ms += seg_dur_ms + gap_ms

            dur_ms = _concat_wav_segments_with_gaps(seg_wav_entries, out_wav)
        boundaries = all_boundaries
        source_mode = "edge-tts"
    else:
        raise ValueError(
            f"Unsupported TTS engine '{engine}'; allowed: {SUPPORTED_TTS_ENGINES}"
        )

    ass_text = build_active_word_ass_from_boundaries(
        boundaries,
        spec=spec,
        lang=norm_lang,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
    )
    out_ass.write_text(ass_text, encoding="utf-8")

    bounds_payload = {
        "schema_version": "1.0.0",
        "spec_id": spec.get("spec_id"),
        "lang": norm_lang,
        "engine": source_mode,
        "voice": resolved_voice,
        "gtts_blocked": True,
        "duration_ms": round(dur_ms, 2),
        "word_count": len(boundaries),
        "words": boundaries,
    }
    out_bounds.write_text(json.dumps(bounds_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "lang": norm_lang,
        "engine": source_mode,
        "voice": resolved_voice,
        "gtts_blocked": True,
        "wav_path": str(out_wav),
        "ass_path": str(out_ass),
        "word_boundaries_path": str(out_bounds),
        "duration_ms": round(dur_ms, 2),
        "word_count": len(boundaries),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bilingual Neural TTS & Active-Word ASS Synthesizer (0% gTTS)"
    )
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--lang", required=True, choices=("en", "vi"))
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--engine", default=DEFAULT_TTS_ENGINE, help="edge-tts (default), vieneu_cpu, or prerecorded_wav (0% gTTS)")
    parser.add_argument("--voice", default=None, help="Override neural voice name")
    parser.add_argument("--rate", default="+0%", help="Speech rate adjustment for edge-tts")
    parser.add_argument("--external-wav", type=Path, default=None, help="Pre-rendered WAV hook")
    args = parser.parse_args(argv)

    assert_not_gtts(args.engine, context="--engine")
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    aspect = spec.get("aspect_ratio", "9:16")
    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)

    res = synthesize_bilingual_track(
        spec,
        lang=args.lang,
        out_dir=args.out_dir,
        engine=args.engine,
        voice=args.voice,
        rate=args.rate,
        external_wav=args.external_wav,
        canvas_width=width,
        canvas_height=height,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
