#!/usr/bin/env python3
"""Demo Showcase Renderer for Public GHA Matrix (Clips #1–#4, 0% secrets, native aspect).

Supports Clips #1–#4:
  - Clip #1: `MAP_LIGHT` (`demo_01_map_light_diomede_30s`)
  - Clip #2: `vox_paper_collage` (`demo_02_vox_planes_avoid_tibet_20s`)
  - Clip #3: `ENGINE_A_DARK_BLUEPRINT_XRAY` (`demo_03_engine_a_reefer_dark_blueprint_25s`)
  - Clip #4: `stick_figure_experimental` (`demo_04_stick_figure_harien_idiom_15s`)

Strict Fail-Closed Guardrails:
  - REFUSES Clip #5 / `anthropic_locked_horizon` / `MAC_MINI_M4_PRO_GPU` on CPU matrix.
  - REFUSES forbidden IP styles (`kurzgesagt`, `ps2`, `sims`, `roblox`, `minecraft`).
  - REFUSES `gTTS` and 1 GB local Kokoro/Parakeet downloads.
  - Native declarative `aspect: "9:16" | "16:9"` (`1080x1920` or `1920x1080`, NO cropping).
  - Honors `disable_zeromeridian_watermark: true` (`0%` ZeroMeridian watermark on `demo_03`
    in BOTH Clean Master AND EN Burned-Sub outputs).
  - Neutral ISO source footer on `demo_03` (`Source: ISO 668 · ISO 1496-2 · Refrigerated Container Handbook`).
  - Outputs BOTH `<spec_id>_clean_master_0pct_text.mp4` (`0%` text, `0%` watermark, 48 kHz audio),
    `<spec_id>_en_burned_sub.mp4` (clean EN burned subtitles in safe-frame, 48 kHz audio),
    and `<spec_id>_qa_sheet.png` (6-frame contact sheet), verified via `ffprobe`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

BLUEPRINT_ROOT = Path(__file__).resolve().parent.parent
if __package__ and __package__.startswith("engine_blueprint."):
    from engine_blueprint.engine_b.kit.anim import (
        ASPECT_CANVAS,
        GPU_ONLY_STYLES,
        MAC_GPU_ROUTE,
        resolve_aspect_canvas,
    )
    from engine_blueprint.engine_b.spec_validator import FORBIDDEN_IP_STYLES
    from engine_blueprint.post.tts_synth import (
        assert_not_gtts,
        build_active_word_ass_from_boundaries,
        distribute_words_across_window,
        probe_wav_duration_ms,
    )
    from engine_blueprint.sfx_kit.wyzowl_sfx import (
        SFX_KIT_SAMPLE_RATE,
        SfxKitCatalog,
        build_sfx_kit_mix_graph,
    )
else:
    if str(BLUEPRINT_ROOT) not in sys.path:
        sys.path.append(str(BLUEPRINT_ROOT))
    from engine_b.kit.anim import (  # noqa: E402
        ASPECT_CANVAS,
        GPU_ONLY_STYLES,
        MAC_GPU_ROUTE,
        resolve_aspect_canvas,
    )
    from engine_b.spec_validator import FORBIDDEN_IP_STYLES  # noqa: E402
    from post.tts_synth import (  # noqa: E402
        assert_not_gtts,
        build_active_word_ass_from_boundaries,
        distribute_words_across_window,
        probe_wav_duration_ms,
    )
    from sfx_kit.wyzowl_sfx import (  # noqa: E402
        SFX_KIT_SAMPLE_RATE,
        SfxKitCatalog,
        build_sfx_kit_mix_graph,
    )

SUPPORTED_SHOWCASE_STYLES = (
    "MAP_LIGHT",
    "vox_paper_collage",
    "ENGINE_A_DARK_BLUEPRINT_XRAY",
    "stick_figure_experimental",
)

FORBIDDEN_SHOWCASE_TTS_RE = re.compile(
    r"\b(?:gtts|google[\s_-]*tts|kokoro|parakeet|elevenlabs|sherpa)\b",
    re.IGNORECASE,
)

SHIPPING_LINE_RE = re.compile(
    r"\b(?:Maersk|CMA\s+CGM|COSCO|Hapag[\s-]?Lloyd|Evergreen\s+Marine|Yang\s+Ming|ZIM\s+Integrated)\b",
    re.IGNORECASE,
)


def is_watermark_disabled_for_spec(spec: dict[str, Any]) -> bool:
    """Return True when ZeroMeridian watermark MUST be disabled (e.g. demo_03 / NWL neutral)."""
    art = spec.get("art_direction_override")
    if isinstance(art, dict) and art.get("disable_zeromeridian_watermark") is True:
        return True
    profile = str(spec.get("brand_profile") or "").strip().lower()
    if profile in ("nwl_neutral_no_zeromeridian_wm", "nwl_tpl04", "xray_civilian", "clean"):
        return True
    style = str(spec.get("style") or "").strip().upper()
    if style == "ENGINE_A_DARK_BLUEPRINT_XRAY":
        return True
    return False


def validate_showcase_spec_for_gha_matrix(
    spec: dict[str, Any],
    *,
    aspect_override: str | None = None,
) -> dict[str, Any]:
    """Fail-closed validation of a Demo Showcase spec before GHA public matrix rendering."""
    spec_id = str(spec.get("spec_id") or "").strip()
    if not spec_id:
        raise ValueError("Demo showcase spec missing non-empty 'spec_id'")

    style = str(spec.get("style") or "").strip()
    style_lower = style.lstrip("/").lower()
    if style_lower in FORBIDDEN_IP_STYLES or any(f in style_lower for f in FORBIDDEN_IP_STYLES):
        raise ValueError(f"Forbidden IP style rejected fail-closed: {style!r}")

    route = str(spec.get("engine_route") or "").strip()
    if route == MAC_GPU_ROUTE or style_lower in GPU_ONLY_STYLES or spec.get("demo_order") == 5:
        raise RuntimeError(
            f"Refusing to run '{spec_id}' (style={style!r}, engine_route={route!r}) on GHA CPU-only matrix. "
            f"Clip #5 / /anthropic requires {MAC_GPU_ROUTE} via scripts/render_demo05_anthropic_mac_gpu.py."
        )

    if style not in SUPPORTED_SHOWCASE_STYLES:
        raise ValueError(
            f"Unsupported GHA matrix showcase style {style!r}; expected one of {SUPPORTED_SHOWCASE_STYLES}"
        )

    effective_spec = dict(spec)
    if aspect_override:
        effective_spec["aspect"] = aspect_override
        w_ov, h_ov = ASPECT_CANVAS[aspect_override]
        effective_spec["resolution"] = f"{w_ov}x{h_ov}"

    aspect, width, height = resolve_aspect_canvas(effective_spec)
    fps = int(spec.get("fps") or 30)
    if fps != 30:
        raise ValueError(f"Demo showcase requires 30fps, got {fps}")
    duration_sec = float(spec.get("duration_sec") or 0.0)
    if not (5.0 <= duration_sec <= 90.0):
        raise ValueError(f"Demo showcase duration_sec out of [5, 90] range: {duration_sec}")

    narration_en = str(spec.get("narration_en") or "").strip()
    if not narration_en:
        raise ValueError(f"Spec '{spec_id}' missing non-empty 'narration_en'")

    raw_dump = json.dumps(spec, ensure_ascii=False)
    if SHIPPING_LINE_RE.search(raw_dump):
        raise ValueError(f"OPSEC shipping line name detected in spec '{spec_id}'")

    wm_disabled = is_watermark_disabled_for_spec(spec)
    footer_en = None
    footer_obj = spec.get("footer_source_text")
    if isinstance(footer_obj, dict) and isinstance(footer_obj.get("en"), str):
        footer_en = footer_obj["en"].strip() or None

    return {
        "spec_id": spec_id,
        "style": style,
        "engine_route": route or "GHA_PUBLIC_MATRIX",
        "aspect": aspect,
        "width": width,
        "height": height,
        "fps": fps,
        "duration_sec": duration_sec,
        "watermark_disabled": wm_disabled,
        "footer_source_en": footer_en,
        "sfx_cue_count": len(spec.get("sfx_kit_cues") or []),
    }


def _generate_offline_cadence_wav(
    out_wav: Path,
    *,
    duration_sec: float,
    word_count: int,
    sample_rate: int = SFX_KIT_SAMPLE_RATE,
) -> float:
    """Pure-stdlib offline fallback voice-cadence audio (48 kHz stereo PCM, 0% gTTS/paid/1GB models)."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    nframes = max(1, int(round(duration_sec * sample_rate)))
    syllable_hz = max(1.5, min(4.2, word_count / max(1.0, duration_sec)))
    buf = bytearray(nframes * 4)
    for i in range(nframes):
        t = i / float(sample_rate)
        # Gentle speech-cadence warm formant envelope (non-silent, clean under SFX)
        env = 0.5 * (1.0 + math.sin(2.0 * math.pi * syllable_hz * t))
        fade_in = min(1.0, t / 0.15)
        fade_out = min(1.0, max(0.0, (duration_sec - t) / 0.25))
        carrier = (
            0.55 * math.sin(2.0 * math.pi * 174.61 * t)
            + 0.30 * math.sin(2.0 * math.pi * 261.63 * t)
            + 0.15 * math.sin(2.0 * math.pi * 349.23 * t)
        )
        sample = int(round(2800.0 * env * fade_in * fade_out * carrier))
        struct.pack_into("<hh", buf, i * 4, sample, sample)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return (nframes / float(sample_rate)) * 1000.0


def synthesize_en_voiceover(
    spec: dict[str, Any],
    *,
    out_dir: Path,
    tts_engine: str = "edge-tts",
    external_wav: Path | None = None,
) -> dict[str, Any]:
    """Synthesize EN voiceover via free neural edge-tts with clean offline fallback (0% gTTS/Kokoro/Parakeet)."""
    assert_not_gtts(tts_engine, context="tts_engine")
    if FORBIDDEN_SHOWCASE_TTS_RE.search(tts_engine):
        raise ValueError(
            f"Forbidden TTS engine '{tts_engine}': 0% gTTS, 0% paid API, 0% 1 GB local Kokoro/Parakeet."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    vo_wav = out_dir / "voiceover_en_raw.wav"
    narration = str(spec["narration_en"]).strip()
    duration_sec = float(spec["duration_sec"])
    style = str(spec.get("style") or "")
    rate_str = "-5%" if style == "stick_figure_experimental" else "+0%"
    voice = "en-US-AndrewMultilingualNeural"

    if external_wav is not None:
        if not external_wav.is_file():
            raise FileNotFoundError(f"External voiceover WAV not found: {external_wav}")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(external_wav),
                "-ar",
                str(SFX_KIT_SAMPLE_RATE),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(vo_wav),
            ],
            check=True,
        )
        dur_ms = probe_wav_duration_ms(vo_wav)
        bounds = distribute_words_across_window(narration, 200.0, min(dur_ms, duration_sec * 1000.0 - 200.0))
        return {"engine": "prerecorded_wav", "wav_path": vo_wav, "duration_ms": dur_ms, "boundaries": bounds}

    if tts_engine == "edge-tts":
        try:
            import edge_tts  # type: ignore

            async def _run_edge() -> tuple[bytes, list[dict[str, Any]]]:
                try:
                    comm = edge_tts.Communicate(text=narration, voice=voice, rate=rate_str, boundary="WordBoundary")
                except TypeError:
                    comm = edge_tts.Communicate(text=narration, voice=voice, rate=rate_str)
                chunks = bytearray()
                wbounds: list[dict[str, Any]] = []
                async for ch in comm.stream():
                    ctype = ch.get("type")
                    if ctype == "audio":
                        chunks.extend(ch["data"])
                    elif ctype == "WordBoundary":
                        offset_ms = float(ch.get("offset", 0)) / 10_000.0
                        dur_m = max(40.0, float(ch.get("duration", 0)) / 10_000.0)
                        wtxt = str(ch.get("text", "")).strip()
                        if wtxt:
                            wbounds.append(
                                {
                                    "word": wtxt,
                                    "start_ms": round(offset_ms, 2),
                                    "duration_ms": round(dur_m, 2),
                                    "end_ms": round(offset_ms + dur_m, 2),
                                }
                            )
                return bytes(chunks), wbounds

            mp3_bytes, raw_bounds = asyncio.run(_run_edge())
            if mp3_bytes:
                tmp_mp3 = out_dir / "voiceover_en_raw.mp3"
                tmp_mp3.write_bytes(mp3_bytes)
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-loglevel",
                        "error",
                        "-i",
                        str(tmp_mp3),
                        "-ar",
                        str(SFX_KIT_SAMPLE_RATE),
                        "-ac",
                        "2",
                        "-c:a",
                        "pcm_s16le",
                        str(vo_wav),
                    ],
                    check=True,
                )
                dur_ms = probe_wav_duration_ms(vo_wav)
                bounds = raw_bounds or distribute_words_across_window(narration, 150.0, dur_ms)
                return {
                    "engine": "edge-tts",
                    "voice": voice,
                    "rate": rate_str,
                    "wav_path": vo_wav,
                    "duration_ms": dur_ms,
                    "boundaries": bounds,
                }
        except Exception as exc:
            print(f"[showcase] edge-tts unavailable/rate-limited ({exc}); falling back cleanly offline", file=sys.stderr)

    # Clean offline fallback #1: espeak-ng (lightweight system TTS if installed, 0% gTTS, 0% 1GB models)
    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak_bin and tts_engine != "offline_fallback":
        raw_espeak = out_dir / "voiceover_espeak.wav"
        speed_wpm = "155" if style == "stick_figure_experimental" else "165"
        proc = subprocess.run(
            [espeak_bin, "-s", speed_wpm, "-w", str(raw_espeak), narration],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and raw_espeak.is_file() and raw_espeak.stat().st_size > 100:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(raw_espeak),
                    "-ar",
                    str(SFX_KIT_SAMPLE_RATE),
                    "-ac",
                    "2",
                    "-c:a",
                    "pcm_s16le",
                    str(vo_wav),
                ],
                check=True,
            )
            dur_ms = probe_wav_duration_ms(vo_wav)
            bounds = distribute_words_across_window(narration, 150.0, dur_ms)
            return {"engine": "espeak-ng-fallback", "wav_path": vo_wav, "duration_ms": dur_ms, "boundaries": bounds}

    # Clean offline fallback #2: deterministic pure-stdlib 48 kHz cadence bed
    dur_ms = _generate_offline_cadence_wav(
        vo_wav,
        duration_sec=max(2.0, duration_sec - 0.6),
        word_count=len(narration.split()),
    )
    bounds = distribute_words_across_window(narration, 250.0, max(1000.0, duration_sec * 1000.0 - 400.0))
    return {"engine": "offline_cadence_fallback", "wav_path": vo_wav, "duration_ms": dur_ms, "boundaries": bounds}


def mix_voiceover_and_sfx_48khz(
    *,
    vo_wav: Path,
    spec: dict[str, Any],
    sfx_kit_dir: Path | None,
    out_wav: Path,
    ambient_loop_wav: Path | None = None,
) -> dict[str, Any]:
    """Mix EN voiceover (+ optional CC0 ambient loop) + wyzowl/sfx-kit cues at 48 kHz stereo (-14.1 LUFS)."""
    duration_sec = float(spec["duration_sec"])
    raw_cues = spec.get("sfx_kit_cues") or spec.get("sfx_kit") or []
    planned_cues = []
    warnings: list[str] = []

    has_music = ambient_loop_wav is not None and ambient_loop_wav.is_file()
    start_idx = 2 if has_music else 1

    if raw_cues and sfx_kit_dir is not None:
        catalog = SfxKitCatalog.from_dir(sfx_kit_dir, verify_manifest_sha256=True)
        for idx, cue in enumerate(raw_cues):
            pc = catalog.plan_cue(
                str(cue["sound_id"]),
                t_event=float(cue["t_event"]),
                input_index=start_idx + idx,
                output_pad=f"[sfx_{idx}]",
                rate=float(cue.get("rate", 1.0)),
                overlaps_voiceover=bool(cue.get("overlaps_voiceover", True)),
                extra_gain_db=float(cue.get("extra_gain_db", 0.0)),
                trim_end_sec=float(cue["trim_end_sec"]) if cue.get("trim_end_sec") is not None else None,
                verify_sha256=True,
            )
            planned_cues.append(pc)
            warnings.extend(pc.warnings)

    # First pad/trim voiceover cleanly to exact duration_sec at 48 kHz stereo
    padded_vo = out_wav.parent / f"{out_wav.stem}_vo_padded.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(vo_wav),
            "-af",
            f"aresample={SFX_KIT_SAMPLE_RATE},apad=whole_dur={duration_sec:.3f},atrim=0:{duration_sec:.3f}",
            "-ar",
            str(SFX_KIT_SAMPLE_RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(padded_vo),
        ],
        check=True,
    )

    filter_complex, out_pad = build_sfx_kit_mix_graph(
        sfx_cues=planned_cues,
        voice_stream="[0:a]",
        has_music_bed=has_music,
        music_stream="[1:a]",
        music_duck_mode="sidechain",
        target_lufs=-14.1,
        lra=7.0,
        output_pad="[aout]",
    )

    cmd: list[str] = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(padded_vo)]
    if has_music and ambient_loop_wav is not None:
        cmd.extend(["-stream_loop", "-1", "-t", f"{duration_sec:.3f}", "-i", str(ambient_loop_wav)])
    for pc in planned_cues:
        assert pc.wav_path is not None
        cmd.extend(["-i", str(pc.wav_path)])
    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            out_pad,
            "-t",
            f"{duration_sec:.3f}",
            "-ar",
            str(SFX_KIT_SAMPLE_RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ]
    )
    subprocess.run(cmd, check=True)
    return {
        "mixed_wav": str(out_wav),
        "sample_rate": SFX_KIT_SAMPLE_RATE,
        "cue_count": len(planned_cues),
        "warnings": warnings,
        "filter_complex": filter_complex,
    }


def _append_iso_footer_to_ass(ass_text: str, footer_text: str, duration_sec: float, canvas_height: int) -> str:
    """Append a crisp neutral ISO source footer line to ASS script (demo_03 EN burned-sub ONLY)."""
    total_cs = int(round(duration_sec * 100.0))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    m = (total_s // 60) % 60
    h = total_s // 3600
    end_ts = f"{h}:{m:02d}:{s:02d}.{cs:02d}"
    footer_margin_v = max(48, int(round(canvas_height * 0.045)))
    safe_footer = footer_text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    style_line = (
        f"Style: IsoFooter,DejaVu Sans,28,&H00E2E8F0,&H00E2E8F0,&H000A1628,&H80000000,"
        f"0,0,0,0,100,100,0,0,1,2,0,2,48,48,{footer_margin_v},1"
    )
    event_line = f"Dialogue: 1,0:00:00.00,{end_ts},IsoFooter,,0,0,0,,{safe_footer}"
    out = ass_text.replace("\n[Events]\n", f"\n{style_line}\n\n[Events]\n", 1)
    return out.rstrip("\n") + "\n" + event_line + "\n"


def _render_html_page_frames_to_mp4(
    *,
    serve_dir: Path,
    entry_query: str,
    width: int,
    height: int,
    fps: int,
    duration_sec: float,
    out_silent_mp4: Path,
    seek_expr: str,
    ready_expr: str,
) -> None:
    """Drive Playwright Chromium (SwiftShader WebGL) over local HTTP server and pipe PNGs into FFmpeg."""
    total_frames = max(1, int(round(duration_sec * fps)))
    driver_js = f"""
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import {{ spawn }} from 'node:child_process';
import {{ pathToFileURL }} from 'node:url';

const serveRoot = path.resolve({json.dumps(str(serve_dir))});
const outMp4 = path.resolve({json.dumps(str(out_silent_mp4))});
const W = {width}, H = {height}, FPS = {fps}, TOTAL = {total_frames};
const MIME = {{
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
}};

const server = http.createServer((req, res) => {{
  const clean = decodeURIComponent((req.url || '/').split('?')[0]);
  const norm = path.posix.normalize('/' + clean).slice(1) || 'index.html';
  const fp = path.resolve(serveRoot, norm);
  if (fp !== serveRoot && !fp.startsWith(serveRoot + path.sep)) {{
    res.writeHead(403); res.end(); return;
  }}
  fs.readFile(fp, (err, data) => {{
    if (err) {{ res.writeHead(404); res.end(); return; }}
    res.writeHead(200, {{ 'Content-Type': MIME[path.extname(fp).toLowerCase()] || 'application/octet-stream' }});
    res.end(data);
  }});
}});

await new Promise((r) => server.listen(0, '127.0.0.1', r));
const {{ port }} = server.address();

const nmRoot = path.resolve({json.dumps(str(BLUEPRINT_ROOT / "engine_b" / "node_modules"))});
const pwEntry = path.join(nmRoot, 'playwright', 'index.mjs');
const {{ chromium }} = await import(fs.existsSync(pwEntry) ? pathToFileURL(pwEntry).href : 'playwright');

const browser = await chromium.launch({{
  headless: true,
  args: [
    '--no-sandbox',
    '--disable-setuid-sandbox',
    '--use-gl=angle',
    '--use-angle=swiftshader',
    '--enable-webgl',
    '--enable-unsafe-swiftshader',
    '--ignore-gpu-blocklist',
  ],
}});

try {{
  const page = await browser.newPage({{ viewport: {{ width: W, height: H }}, deviceScaleFactor: 1 }});
  await page.goto(`http://127.0.0.1:${{port}}/{entry_query}`, {{ waitUntil: 'load', timeout: 60000 }});
  await page.waitForFunction(() => Boolean({ready_expr}), {{ timeout: 30000 }});

  fs.mkdirSync(path.dirname(outMp4), {{ recursive: true }});
  const ff = spawn('ffmpeg', [
    '-y', '-loglevel', 'error',
    '-f', 'image2pipe', '-vcodec', 'png', '-framerate', String(FPS), '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
    '-r', String(FPS), '-movflags', '+faststart', '-an', outMp4,
  ], {{ stdio: ['pipe', 'inherit', 'inherit'] }});

  for (let f = 0; f < TOTAL; f++) {{
    const t = f / FPS;
    await page.evaluate((ts) => {{ {seek_expr} }}, t);
    const png = await page.screenshot({{ type: 'png' }});
    if (!ff.stdin.write(png)) {{
      await new Promise((r) => ff.stdin.once('drain', r));
    }}
  }}
  ff.stdin.end();
  const code = await new Promise((r) => ff.on('close', r));
  if (code !== 0) throw new Error(`ffmpeg exited ${{code}}`);
}} finally {{
  await browser.close();
  server.close();
}}
"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False, encoding="utf-8") as fh:
        fh.write(driver_js)
        driver_path = Path(fh.name)
    try:
        subprocess.run(["node", str(driver_path)], check=True)
    finally:
        driver_path.unlink(missing_ok=True)


def _render_clip_silent_visuals(
    spec: dict[str, Any],
    meta: dict[str, Any],
    out_silent_mp4: Path,
) -> None:
    """Render native-aspect 0%-text Clean Master visual track for Clips #1–#4."""
    style = meta["style"]
    width = meta["width"]
    height = meta["height"]
    fps = meta["fps"]
    duration_sec = meta["duration_sec"]
    aspect = meta["aspect"]

    three_src = BLUEPRINT_ROOT / "engine_b" / "node_modules" / "three" / "build" / "three.module.js"

    if style == "MAP_LIGHT":
        with tempfile.TemporaryDirectory(prefix="showcase_map_light_") as tmp:
            work = Path(tmp)
            tpl = (BLUEPRINT_ROOT / "stages" / "map_light_diomede_showcase.html").read_text(encoding="utf-8")
            html = (
                tpl.replace("__SPEC__", json.dumps(spec, ensure_ascii=False).replace("</", "<\\/"))
                .replace("__WIDTH__", str(width))
                .replace("__HEIGHT__", str(height))
                .replace("__DURATION__", f"{duration_sec:.3f}")
            )
            (work / "index.html").write_text(html, encoding="utf-8")
            (work / "vendor" / "three").mkdir(parents=True, exist_ok=True)
            shutil.copy2(three_src, work / "vendor" / "three" / "three.module.js")
            _render_html_page_frames_to_mp4(
                serve_dir=work,
                entry_query="index.html?clean=1",
                width=width,
                height=height,
                fps=fps,
                duration_sec=duration_sec,
                out_silent_mp4=out_silent_mp4,
                seek_expr="window.__renderAt(ts);",
                ready_expr="window.__mapLightReady && window.__renderAt",
            )
        return

    if style == "vox_paper_collage":
        with tempfile.TemporaryDirectory(prefix="showcase_vox_") as tmp:
            work = Path(tmp)
            vox_dir = BLUEPRINT_ROOT / "engine_b" / "styles" / "vox"
            vox_spec = dict(spec)
            vox_spec.setdefault("title", ["Why planes", "avoid Tibet"])
            vox_spec.setdefault("highlight", "Tibet")
            vox_spec.setdefault("label", "avg 4,500 m")
            vox_spec.setdefault("region", "TIBET")
            vox_spec.setdefault("from", "EUROPE")
            vox_spec.setdefault("to", "EAST ASIA")
            vox_spec.setdefault("accent", "#ffd800")
            vox_spec.setdefault("line", "#e0261c")
            vox_spec["clean_master_zero_text"] = True
            vox_spec["world"] = json.loads((vox_dir / "world.json").read_text(encoding="utf-8"))

            tpl = (vox_dir / "template.html").read_text(encoding="utf-8")
            html = (
                tpl.replace("__SPEC__", json.dumps(vox_spec, ensure_ascii=False).replace("</", "<\\/"))
                .replace("__WIDTH__", str(width))
                .replace("__HEIGHT__", str(height))
                .replace("__DURATION__", f"{duration_sec:.3f}")
            )
            (work / "index.html").write_text(html, encoding="utf-8")
            (work / "vendor" / "three").mkdir(parents=True, exist_ok=True)
            shutil.copy2(three_src, work / "vendor" / "three" / "three.module.js")
            _render_html_page_frames_to_mp4(
                serve_dir=work,
                entry_query="index.html?clean=1",
                width=width,
                height=height,
                fps=fps,
                duration_sec=duration_sec,
                out_silent_mp4=out_silent_mp4,
                seek_expr="window.__renderAt(ts);",
                ready_expr="window.__built && window.__renderAt",
            )
        return

    if style == "ENGINE_A_DARK_BLUEPRINT_XRAY":
        with tempfile.TemporaryDirectory(prefix="showcase_engine_a_") as tmp:
            work = Path(tmp)
            clean_html = work / "index.html"
            subprocess.run(
                [
                    "node",
                    str(BLUEPRINT_ROOT / "engine_a" / "scripts" / "build.mjs"),
                    "--clean-master",
                    "--aspect",
                    aspect,
                    "--spec-id",
                    meta["spec_id"],
                    "--out",
                    str(clean_html),
                ],
                check=True,
            )
            # Map 25s showcase cleanly across the 44s 4-beat reefer physics timeline
            scale_factor = 44.0 / max(1.0, duration_sec)
            _render_html_page_frames_to_mp4(
                serve_dir=work,
                entry_query="index.html?clean=1&ui=0&audio=0",
                width=width,
                height=height,
                fps=fps,
                duration_sec=duration_sec,
                out_silent_mp4=out_silent_mp4,
                seek_expr=f"window.__engineA.seekTime(ts * {scale_factor:.6f});",
                ready_expr="window.__engineA",
            )
        return

    if style == "stick_figure_experimental":
        subprocess.run(
            [
                "node",
                str(BLUEPRINT_ROOT / "engine_b" / "styles" / "stick_figure" / "engine" / "render.mjs"),
                "video",
                str(out_silent_mp4),
                "--aspect",
                aspect,
                "--fps",
                str(fps),
                "--duration",
                str(duration_sec),
                "--clean-master",
            ],
            check=True,
        )
        return

    raise ValueError(f"Unsupported style: {style}")


def ffprobe_verify_mp4(
    mp4_path: Path,
    *,
    expected_width: int,
    expected_height: int,
    expected_fps: int = 30,
    expected_duration_sec: float,
    duration_tolerance_sec: float = 1.5,
    expected_sample_rate: int = SFX_KIT_SAMPLE_RATE,
) -> dict[str, Any]:
    """Fail-closed ffprobe verification of exact dimensions, fps, duration, 48kHz audio, and non-zero size."""
    if not mp4_path.is_file() or mp4_path.stat().st_size <= 0:
        raise RuntimeError(f"Rendered MP4 missing or zero-size: {mp4_path}")

    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    streams = info.get("streams") or []
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    astreams = [s for s in streams if s.get("codec_type") == "audio"]
    if not vstreams:
        raise RuntimeError(f"No video stream found in {mp4_path}")
    if not astreams:
        raise RuntimeError(f"No audio stream found in {mp4_path}")

    v = vstreams[0]
    a = astreams[0]
    w = int(v["width"])
    h = int(v["height"])
    rate_str = str(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1")
    num, _, den = rate_str.partition("/")
    fps_val = float(num) / max(1.0, float(den or 1.0))
    dur_val = float((info.get("format") or {}).get("duration") or v.get("duration") or 0.0)
    sr_val = int(a.get("sample_rate") or 0)
    size_bytes = mp4_path.stat().st_size

    errors: list[str] = []
    if w != expected_width or h != expected_height:
        errors.append(f"dimensions {w}x{h} != expected {expected_width}x{expected_height}")
    if abs(fps_val - expected_fps) > 0.5:
        errors.append(f"fps {fps_val:.2f} != expected {expected_fps}")
    if abs(dur_val - expected_duration_sec) > duration_tolerance_sec:
        errors.append(
            f"duration {dur_val:.2f}s outside {expected_duration_sec:.2f}s ± {duration_tolerance_sec:.2f}s"
        )
    if sr_val != expected_sample_rate:
        errors.append(f"audio sample_rate {sr_val} != expected {expected_sample_rate}")

    if errors:
        raise RuntimeError(f"ffprobe QA verification failed for {mp4_path.name}: {'; '.join(errors)}")

    return {
        "ok": True,
        "path": str(mp4_path),
        "size_bytes": size_bytes,
        "width": w,
        "height": h,
        "fps": round(fps_val, 3),
        "duration_sec": round(dur_val, 3),
        "audio_sample_rate": sr_val,
    }


def render_qa_contact_sheet_6frame(video_mp4: Path, out_png: Path, *, width: int, height: int) -> Path:
    """Render a 6-frame (3x2) QA contact sheet PNG via FFmpeg."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    dur = max(1.0, float(probe.stdout.strip()))
    tile_w = 360 if width < height else 480
    tile_h = 640 if width < height else 270
    fps_sample = 6.0 / dur
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(video_mp4),
            "-vf",
            f"fps={fps_sample:.6f},scale={tile_w}:{tile_h},tile=3x2",
            "-frames:v",
            "1",
            str(out_png),
        ],
        check=True,
    )
    if not out_png.is_file() or out_png.stat().st_size <= 0:
        raise RuntimeError(f"Failed to generate QA contact sheet: {out_png}")
    return out_png


def run_demo_showcase(
    spec_path: Path,
    *,
    out_dir: Path,
    sfx_kit_dir: Path | None = None,
    aspect_override: str | None = None,
    tts_engine: str = "edge-tts",
    external_wav: Path | None = None,
    watermark_png: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and optionally render a Demo Showcase clip (Clips #1–#4)."""
    if spec_path.is_symlink():
        raise RuntimeError(f"Symlink spec path is forbidden: {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    meta = validate_showcase_spec_for_gha_matrix(spec, aspect_override=aspect_override)
    assert_not_gtts(tts_engine, context="tts_engine")
    if FORBIDDEN_SHOWCASE_TTS_RE.search(tts_engine):
        raise ValueError(f"Forbidden TTS engine: {tts_engine!r}")

    out_dir.mkdir(parents=True, exist_ok=True)
    spec_id = meta["spec_id"]
    clean_mp4 = out_dir / f"{spec_id}_clean_master_0pct_text.mp4"
    burned_mp4 = out_dir / f"{spec_id}_en_burned_sub.mp4"
    qa_sheet_png = out_dir / f"{spec_id}_qa_sheet.png"
    report_json = out_dir / f"{spec_id}_qa_report.json"

    # Never apply watermark when disabled (e.g. demo_03)
    effective_wm: Path | None = None
    if not meta["watermark_disabled"] and watermark_png is not None and watermark_png.is_file():
        effective_wm = watermark_png

    plan: dict[str, Any] = {
        "mode": "dry_run" if dry_run else "live_render",
        **meta,
        "tts_engine": tts_engine,
        "watermark_applied_clean_master": False,
        "watermark_applied_en_burned_sub": effective_wm is not None,
        "outputs": {
            "clean_master_mp4": str(clean_mp4),
            "en_burned_sub_mp4": str(burned_mp4),
            "qa_sheet_png": str(qa_sheet_png),
        },
    }

    if dry_run:
        report_json.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        return plan

    with tempfile.TemporaryDirectory(prefix=f"showcase_{spec_id}_") as tmp:
        tmp_dir = Path(tmp)
        silent_mp4 = tmp_dir / "silent_clean.mp4"
        mixed_wav = tmp_dir / "mixed_48khz.wav"
        sub_ass = tmp_dir / "subtitles_en.ass"

        # 1. Synthesize EN voiceover (edge-tts -> clean offline fallback)
        vo_info = synthesize_en_voiceover(
            spec, out_dir=tmp_dir, tts_engine=tts_engine, external_wav=external_wav
        )
        # 2. Mix voiceover + wyzowl/sfx-kit cues at 48 kHz stereo (-14.1 LUFS)
        resolved_kit = sfx_kit_dir
        if resolved_kit is None and os.environ.get("WYZOWL_SFX_KIT_DIR", "").strip():
            resolved_kit = Path(os.environ["WYZOWL_SFX_KIT_DIR"].strip())
        mix_info = mix_voiceover_and_sfx_48khz(
            vo_wav=vo_info["wav_path"],
            spec=spec,
            sfx_kit_dir=resolved_kit,
            out_wav=mixed_wav,
        )
        # 3. Render native-aspect 0%-text Clean Master visual frames
        _render_clip_silent_visuals(spec, meta, silent_mp4)

        # 4. Mux Clean Master MP4 (0% burned text, 0% watermark, 48 kHz stereo audio)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(silent_mp4),
                "-i",
                str(mixed_wav),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                str(SFX_KIT_SAMPLE_RATE),
                "-ac",
                "2",
                "-shortest",
                "-movflags",
                "+faststart",
                str(clean_mp4),
            ],
            check=True,
        )

        # 5. Build EN Active-Word ASS subtitles (+ neutral ISO footer on demo_03 ONLY)
        ass_text = build_active_word_ass_from_boundaries(
            vo_info["boundaries"],
            spec={
                "spec_id": spec_id,
                "render_config": {"font_family": "DejaVu Sans"},
                "acts": [],
            },
            lang="en",
            canvas_width=meta["width"],
            canvas_height=meta["height"],
        )
        if meta["footer_source_en"]:
            ass_text = _append_iso_footer_to_ass(
                ass_text, meta["footer_source_en"], meta["duration_sec"], meta["height"]
            )
        sub_ass.write_text(ass_text, encoding="utf-8")

        # 6. Render EN burned-sub MP4 (watermark ONLY when enabled, NEVER on demo_03!)
        esc_ass = str(sub_ass).replace("\\", "/").replace(":", "\\:")
        if effective_wm is not None:
            vf = (
                f"[0:v]ass='{esc_ass}'[vsub];"
                f"[2:v]format=rgba,scale=270:-1:flags=lanczos,colorchannelmixer=aa=0.80[wm];"
                "[vsub][wm]overlay=48:110:format=auto[vout]"
            )
            burn_cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(silent_mp4),
                "-i",
                str(mixed_wav),
                "-i",
                str(effective_wm),
                "-filter_complex",
                vf,
                "-map",
                "[vout]",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(meta["fps"]),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                str(SFX_KIT_SAMPLE_RATE),
                "-ac",
                "2",
                "-shortest",
                "-movflags",
                "+faststart",
                str(burned_mp4),
            ]
        else:
            burn_cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(silent_mp4),
                "-i",
                str(mixed_wav),
                "-vf",
                f"ass='{esc_ass}'",
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(meta["fps"]),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                str(SFX_KIT_SAMPLE_RATE),
                "-ac",
                "2",
                "-shortest",
                "-movflags",
                "+faststart",
                str(burned_mp4),
            ]
        subprocess.run(burn_cmd, check=True)

        # 7. Generate 6-frame QA contact sheet PNG
        render_qa_contact_sheet_6frame(burned_mp4, qa_sheet_png, width=meta["width"], height=meta["height"])

        # 8. Fail-closed ffprobe verification on BOTH MP4 outputs
        probe_clean = ffprobe_verify_mp4(
            clean_mp4,
            expected_width=meta["width"],
            expected_height=meta["height"],
            expected_fps=meta["fps"],
            expected_duration_sec=meta["duration_sec"],
        )
        probe_burned = ffprobe_verify_mp4(
            burned_mp4,
            expected_width=meta["width"],
            expected_height=meta["height"],
            expected_fps=meta["fps"],
            expected_duration_sec=meta["duration_sec"],
        )

        plan["audio"] = {
            "tts_used": vo_info["engine"],
            "sfx_cue_count": mix_info["cue_count"],
            "sample_rate": SFX_KIT_SAMPLE_RATE,
        }
        plan["ffprobe"] = {
            "clean_master": probe_clean,
            "en_burned_sub": probe_burned,
        }
        plan["qa_sheet_bytes"] = qa_sheet_png.stat().st_size
        plan["ok"] = True
        report_json.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render Demo Showcase Clips #1–#4 (Public GHA Matrix)")
    parser.add_argument("--spec", type=Path, required=True, help="Path to Demo Showcase JSON spec (Clips #1–#4)")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for MP4s & QA sheet")
    parser.add_argument("--sfx-kit-dir", type=Path, default=None, help="Path to verified wyzowl/sfx-kit cache dir")
    parser.add_argument("--aspect", choices=("9:16", "16:9"), default=None, help="Override native aspect")
    parser.add_argument("--tts-engine", default="edge-tts", help="edge-tts (default), prerecorded_wav, offline_fallback")
    parser.add_argument("--external-wav", type=Path, default=None, help="Optional pre-rendered EN voiceover WAV")
    parser.add_argument("--watermark-png", type=Path, default=None, help="Optional transparent PNG watermark (disabled on demo_03)")
    parser.add_argument("--dry-run", action="store_true", help="Validate spec & emit render plan without rendering")
    args = parser.parse_args(argv)

    res = run_demo_showcase(
        args.spec,
        out_dir=args.out_dir,
        sfx_kit_dir=args.sfx_kit_dir,
        aspect_override=args.aspect,
        tts_engine=args.tts_engine,
        external_wav=args.external_wav,
        watermark_png=args.watermark_png,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
