#!/usr/bin/env python3
"""Self-contained HTML5/SVG/CSS/JS compiler for Engine C Netflix-style investigative documentaries.

Pure Python 3.12 stdlib only (`argparse`, `html`, `json`, `pathlib`, `sys`, `typing`).
Renders all 5 investigative visual modules 100% offline (zero external CDNs, zero paid video credits):
  1. red_string_map  - Animated SVG red-string route & tactical pins across dark coordinate grid
  2. dossier_stamp   - Aged archival dossier card with yellow marker sweep & crimson rubber-stamp slam
  3. cctv_35mm       - Surveillance / 35mm grain frame with live timecode HUD, brackets, vignette & REC dot
  4. polaroid_board  - Dark cork/slate investigation board holding up to 4 captioned cards & red threads
  5. verdict_seal    - Closing judgment card with animated verdict seal emblem & staggered takeaways

Exposes deterministic frame seeking via `window.__DOC_SEEK__(timeSec)` and Hyperframes metadata tags.

Usage:
    python3 engine_blueprint/engine_c_doc/build_doc_html.py --spec <storyboard.json> --out-dir <dir> [--no-sfx]
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .audio_sfx import (
        build_autoduck_lufs_filter,
        generate_micro_sfx_wav,
        plan_engine_c_sfx_kit_cues,
    )
    from .spec_validator import (
        check_no_symlinks_in_path,
        validate_doc_storyboard,
    )
else:  # pragma: no cover - direct script execution
    from audio_sfx import (
        build_autoduck_lufs_filter,
        generate_micro_sfx_wav,
        plan_engine_c_sfx_kit_cues,
    )
    from spec_validator import (
        check_no_symlinks_in_path,
        validate_doc_storyboard,
    )

_ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
}


def _esc(value: Any) -> str:
    """HTML-escape any user-provided string with quotes escaped."""
    return html.escape("" if value is None else str(value), quote=True)


def _safe_json_for_script(payload: Any) -> str:
    """Serialize JSON safely for embedding inside a <script type="application/json"> element."""
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("</", "<\\/")
        .replace("<!--", "<\\!--")
    )


def _render_red_string_map(chapter: dict[str, Any], chap_idx: int) -> str:
    headline = _esc(chapter.get("headline", ""))
    subheadline = _esc(chapter.get("subheadline") or chapter.get("summary") or "TACTICAL CORRIDOR TRACE")
    route_label = _esc(chapter.get("route_label") or "VECTOR TRACE // ARCHIVE ROUTE")

    raw_pins = chapter.get("pins")
    if isinstance(raw_pins, list) and len(raw_pins) >= 2:
        pins = raw_pins[:5]
    else:
        pins = [
            {"label": "ORIGIN SECTOR", "x": 190, "y": 420, "note": "00:14 UTC"},
            {"label": "TRANSIT RELAY", "x": 540, "y": 230, "note": "02:47 UTC"},
            {"label": "TERMINAL ARCHIVE", "x": 860, "y": 350, "note": "05:19 UTC"},
        ]

    coords: list[tuple[float, float, str, str]] = []
    for idx, pin in enumerate(pins):
        if isinstance(pin, dict):
            px = float(pin.get("x", 180 + idx * 240))
            py = float(pin.get("y", 360 - (idx % 2) * 120))
            label = _esc(pin.get("label") or f"NODE {idx + 1}")
            note = _esc(pin.get("note") or "")
        else:
            px = 180.0 + idx * 240.0
            py = 300.0
            label = _esc(pin)
            note = ""
        px = max(80.0, min(960.0, px))
        py = max(80.0, min(480.0, py))
        coords.append((px, py, label, note))

    path_points = " ".join(
        f"{'M' if i == 0 else 'L'} {px:.1f} {py:.1f}" for i, (px, py, _, _) in enumerate(coords)
    )

    pin_svg_parts: list[str] = []
    for i, (px, py, label, note) in enumerate(coords):
        pin_svg_parts.append(
            f"""
            <g class="map-pin" data-pin-index="{i}" transform="translate({px:.1f},{py:.1f})">
              <circle class="map-pin-pulse" r="22" fill="none" stroke="#ef4444" stroke-width="2" />
              <circle r="8" fill="#ef4444" stroke="#fef2f2" stroke-width="2" />
              <rect x="14" y="-24" width="210" height="44" rx="4" fill="#0f172a" fill-opacity="0.92" stroke="#ef4444" stroke-opacity="0.65" />
              <text x="24" y="-6" fill="#f8fafc" font-size="14" font-weight="700" font-family="JetBrains Mono, monospace">{label}</text>
              <text x="24" y="12" fill="#f59e0b" font-size="11" font-family="JetBrains Mono, monospace">{note}</text>
            </g>"""
        )

    return f"""
    <section class="doc-chapter mod-red-string-map" data-chapter-index="{chap_idx}" data-module="red_string_map">
      <div class="chapter-header">
        <span class="badge-tag">MODULE 01 // RED STRING MAP</span>
        <h1 class="chapter-headline">{headline}</h1>
        <p class="chapter-sub">{subheadline}</p>
      </div>
      <div class="map-frame">
        <div class="map-hud-bar">
          <span>{route_label}</span>
          <span class="mono-amber">NODES: {len(coords):02d} // VECTOR LOCK</span>
        </div>
        <svg class="map-svg" viewBox="0 0 1040 560" role="img" aria-label="{headline}">
          <defs>
            <pattern id="tacGrid-{chap_idx}" width="52" height="52" patternUnits="userSpaceOnUse">
              <path d="M 52 0 L 0 0 0 52" fill="none" stroke="#1e293b" stroke-width="1" />
            </pattern>
            <filter id="redGlow-{chap_idx}">
              <feGaussianBlur stdDeviation="3.5" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>
          <rect width="1040" height="560" fill="#070b13" />
          <rect width="1040" height="560" fill="url(#tacGrid-{chap_idx})" />
          <line x1="0" y1="280" x2="1040" y2="280" stroke="#334155" stroke-dasharray="6 6" />
          <line x1="520" y1="0" x2="520" y2="560" stroke="#334155" stroke-dasharray="6 6" />
          <path class="red-string-path" d="{path_points}" fill="none" stroke="#ef4444" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" filter="url(#redGlow-{chap_idx})" />
          {"".join(pin_svg_parts)}
        </svg>
      </div>
    </section>"""


def _render_dossier_stamp(chapter: dict[str, Any], chap_idx: int) -> str:
    headline = _esc(chapter.get("headline", ""))
    stamp_text = _esc(chapter.get("stamp_text") or "CONFIDENTIAL")
    doc_id = _esc(chapter.get("document_id") or f"FILE-{chap_idx + 1:03d}-ARC")
    classification = _esc(chapter.get("classification") or "ARCHIVAL RECORD // LEVEL 3")
    summary = _esc(chapter.get("summary") or chapter.get("body") or "Verified ledger excerpt from investigative archive.")

    raw_highlights = chapter.get("highlights")
    if isinstance(raw_highlights, list) and raw_highlights:
        highlights = [_esc(h) for h in raw_highlights[:4]]
    else:
        highlights = [
            "Cross-referenced log entries show a 42-minute discrepancy.",
            "Secondary audit confirmed chain-of-custody signature mismatch.",
        ]

    hl_html = "".join(
        f"""
        <div class="dossier-line" data-hl-index="{i}">
          <span class="dossier-line-no">{i + 1:02d}</span>
          <span class="dossier-highlight-wrap">
            <span class="dossier-marker"></span>
            <span class="dossier-highlight-text">{line}</span>
          </span>
        </div>"""
        for i, line in enumerate(highlights)
    )

    return f"""
    <section class="doc-chapter mod-dossier-stamp" data-chapter-index="{chap_idx}" data-module="dossier_stamp">
      <div class="chapter-header">
        <span class="badge-tag">MODULE 02 // DOSSIER STAMP</span>
        <h1 class="chapter-headline">{headline}</h1>
      </div>
      <div class="dossier-stage">
        <article class="dossier-paper">
          <div class="dossier-tab">{doc_id}</div>
          <div class="dossier-meta">
            <span>{classification}</span>
            <span>REF: {doc_id}</span>
          </div>
          <h2 class="dossier-paper-title">{headline}</h2>
          <p class="dossier-summary">{summary}</p>
          <div class="dossier-lines">
            {hl_html}
          </div>
          <div class="rubber-stamp" aria-label="Stamp {stamp_text}">
            <span>{stamp_text}</span>
          </div>
        </article>
      </div>
    </section>"""


def _render_cctv_35mm(chapter: dict[str, Any], chap_idx: int) -> str:
    headline = _esc(chapter.get("headline", ""))
    camera_id = _esc(chapter.get("camera_id") or f"CAM-{chap_idx + 1:02d}")
    location = _esc(chapter.get("location") or "SECTOR NORTH GATE")
    timestamp_label = _esc(chapter.get("timestamp_label") or "2024-11-18")
    telemetry = _esc(chapter.get("telemetry") or "35MM // ISO 1600 // F/2.8 // MONO AUDIO")
    summary = _esc(chapter.get("summary") or "Timestamped surveillance feed reconstructed from cold-case logs.")

    return f"""
    <section class="doc-chapter mod-cctv-35mm" data-chapter-index="{chap_idx}" data-module="cctv_35mm">
      <div class="chapter-header">
        <span class="badge-tag">MODULE 03 // CCTV 35MM</span>
        <h1 class="chapter-headline">{headline}</h1>
      </div>
      <div class="cctv-viewport">
        <div class="cctv-scanlines"></div>
        <div class="cctv-vignette"></div>
        <span class="cctv-corner tl"></span>
        <span class="cctv-corner tr"></span>
        <span class="cctv-corner bl"></span>
        <span class="cctv-corner br"></span>
        <div class="cctv-top-hud">
          <div class="cctv-rec"><span class="rec-dot"></span> REC // {camera_id}</div>
          <div class="cctv-clock">{timestamp_label} <span class="cctv-live-tc">00:00:00:00</span></div>
        </div>
        <div class="cctv-center-reticle">
          <div class="cctv-reticle-box">
            <span class="cctv-loc-tag">{location}</span>
            <p class="cctv-caption">{summary}</p>
          </div>
        </div>
        <div class="cctv-bottom-hud">
          <span>{telemetry}</span>
          <span class="cctv-frame-counter">FRAME 0000</span>
        </div>
      </div>
    </section>"""


def _render_polaroid_board(chapter: dict[str, Any], chap_idx: int) -> str:
    headline = _esc(chapter.get("headline", ""))
    summary = _esc(chapter.get("summary") or "Linked archival exhibits mounted on evidence slate.")

    raw_cards = chapter.get("cards")
    if isinstance(raw_cards, list) and raw_cards:
        cards = raw_cards[:4]
    else:
        cards = [
            {"title": "Exhibit A", "caption": "Manifest timestamp offset", "tag": "LOG-01"},
            {"title": "Exhibit B", "caption": "Warehouse gate log", "tag": "LOG-02"},
            {"title": "Exhibit C", "caption": "Audit checksum mismatch", "tag": "LOG-03"},
        ]

    tilts = (-3.2, 2.4, -2.1, 3.0)
    card_html_parts: list[str] = []
    for idx, card in enumerate(cards):
        if isinstance(card, dict):
            c_title = _esc(card.get("title") or f"Exhibit {idx + 1}")
            c_caption = _esc(card.get("caption") or "")
            c_tag = _esc(card.get("tag") or f"EV-{idx + 1:02d}")
            c_date = _esc(card.get("date") or "ARCHIVED")
        else:
            c_title = _esc(card)
            c_caption = ""
            c_tag = f"EV-{idx + 1:02d}"
            c_date = "ARCHIVED"
        tilt = tilts[idx % len(tilts)]
        card_html_parts.append(
            f"""
            <figure class="polaroid-card" data-card-index="{idx}" style="--tilt:{tilt}deg;">
              <span class="thumbtack"></span>
              <div class="polaroid-photo">
                <span class="polaroid-tag">{c_tag}</span>
                <div class="polaroid-photo-title">{c_title}</div>
                <span class="polaroid-date">{c_date}</span>
              </div>
              <figcaption class="polaroid-caption">{c_caption}</figcaption>
            </figure>"""
        )

    return f"""
    <section class="doc-chapter mod-polaroid-board" data-chapter-index="{chap_idx}" data-module="polaroid_board">
      <div class="chapter-header">
        <span class="badge-tag">MODULE 04 // POLAROID BOARD</span>
        <h1 class="chapter-headline">{headline}</h1>
        <p class="chapter-sub">{summary}</p>
      </div>
      <div class="board-surface">
        <svg class="board-strings" viewBox="0 0 1040 420" preserveAspectRatio="none" aria-hidden="true">
          <path class="board-thread" d="M 160 72 Q 360 155 440 82 T 780 90 T 910 190" fill="none" stroke="#ef4444" stroke-width="3.5" stroke-linecap="round" />
        </svg>
        <div class="polaroid-grid count-{len(cards)}">
          {"".join(card_html_parts)}
        </div>
      </div>
    </section>"""


def _render_verdict_seal(chapter: dict[str, Any], chap_idx: int) -> str:
    headline = _esc(chapter.get("headline", ""))
    seal_text = _esc(chapter.get("seal_text") or "CASE CLOSED")
    summary = _esc(chapter.get("summary") or "Final forensic determination compiled from verified records.")

    raw_takeaways = chapter.get("takeaways")
    if isinstance(raw_takeaways, list) and raw_takeaways:
        takeaways = [_esc(item) for item in raw_takeaways[:5]]
    else:
        takeaways = [
            "Every anomaly traced back to documented audit logs.",
            "Zero unverified claims entered the final record.",
        ]

    items_html = "".join(
        f'<li class="verdict-item" data-item-index="{i}"><span class="verdict-num">{i + 1:02d}</span><span>{txt}</span></li>'
        for i, txt in enumerate(takeaways)
    )

    return f"""
    <section class="doc-chapter mod-verdict-seal" data-chapter-index="{chap_idx}" data-module="verdict_seal">
      <div class="chapter-header">
        <span class="badge-tag">MODULE 05 // VERDICT SEAL</span>
        <h1 class="chapter-headline">{headline}</h1>
      </div>
      <div class="verdict-card">
        <div class="verdict-copy">
          <p class="verdict-summary">{summary}</p>
          <ol class="verdict-list">
            {items_html}
          </ol>
        </div>
        <div class="verdict-emblem" aria-label="Verdict seal {seal_text}">
          <svg viewBox="0 0 240 240" width="220" height="220">
            <circle cx="120" cy="120" r="106" fill="none" stroke="#ef4444" stroke-width="6" stroke-dasharray="10 6" />
            <circle cx="120" cy="120" r="90" fill="#1b0c12" stroke="#f59e0b" stroke-width="3" />
            <circle cx="120" cy="120" r="72" fill="none" stroke="#ef4444" stroke-width="1.5" stroke-opacity="0.7" />
            <text x="120" y="114" text-anchor="middle" fill="#f59e0b" font-size="13" font-weight="700" font-family="JetBrains Mono, monospace">FINAL DETERMINATION</text>
            <text x="120" y="138" text-anchor="middle" fill="#fef2f2" font-size="20" font-weight="800" font-family="JetBrains Mono, monospace">{seal_text}</text>
          </svg>
        </div>
      </div>
    </section>"""


_MODULE_RENDERERS = {
    "red_string_map": _render_red_string_map,
    "dossier_stamp": _render_dossier_stamp,
    "cctv_35mm": _render_cctv_35mm,
    "polaroid_board": _render_polaroid_board,
    "verdict_seal": _render_verdict_seal,
}


def build_doc_html(spec: dict[str, Any]) -> str:
    """Validate storyboard and emit self-contained offline HTML5/SVG/CSS/JS documentary player."""
    summary = validate_doc_storyboard(spec)
    aspect = summary["aspect"]
    width, height = _ASPECT_DIMENSIONS[aspect]
    fps = summary["fps"]
    total_duration = summary["total_duration_sec"]
    project_id = summary["project_id"]
    title = spec["title"]

    chapters_meta: list[dict[str, Any]] = []
    chapters_html: list[str] = []
    cursor = 0.0

    for idx, chapter in enumerate(spec["chapters"]):
        dur = float(chapter["duration_sec"])
        start_sec = round(cursor, 3)
        end_sec = round(cursor + dur, 3)
        cursor += dur
        mod = chapter["module"]
        chapters_meta.append(
            {
                "index": idx,
                "id": chapter["id"],
                "module": mod,
                "headline": chapter["headline"],
                "start_sec": start_sec,
                "end_sec": end_sec,
                "duration_sec": dur,
            }
        )
        chapters_html.append(_MODULE_RENDERERS[mod](chapter, idx))

    embed_meta = {
        "schema_version": spec["schema_version"],
        "project_id": project_id,
        "title": title,
        "aspect": aspect,
        "width": width,
        "height": height,
        "fps": fps,
        "total_duration_sec": total_duration,
        "chapters": chapters_meta,
    }
    safe_meta_json = _safe_json_for_script(embed_meta)
    aspect_cls = "aspect-vertical" if aspect == "9:16" else "aspect-landscape"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="hyperframes-fps" content="{fps}" />
  <meta name="hyperframes-duration" content="{total_duration}" />
  <meta name="hyperframes-width" content="{width}" />
  <meta name="hyperframes-height" content="{height}" />
  <title>{_esc(title)} // Engine C Documentary</title>
  <style>
    :root {{
      --bg-canvas: #090d16;
      --bg-card: #111827;
      --border-muted: #1f2937;
      --crimson: #ef4444;
      --amber: #f59e0b;
      --paper: #e7dec8;
      --paper-ink: #1c1917;
      --text-main: #f8fafc;
      --text-dim: #94a3b8;
      --font-sans: "Be Vietnam Pro", "Inter", "Liberation Sans", "DejaVu Sans", sans-serif;
      --font-mono: "JetBrains Mono", "Liberation Mono", "DejaVu Sans Mono", monospace;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      width: {width}px;
      height: {height}px;
      overflow: hidden;
      background: var(--bg-canvas);
      color: var(--text-main);
      font-family: var(--font-sans);
    }}
    .stage {{
      position: relative;
      width: {width}px;
      height: {height}px;
      background:
        radial-gradient(circle at 20% 15%, rgba(239, 68, 68, 0.09), transparent 46%),
        radial-gradient(circle at 82% 85%, rgba(245, 158, 11, 0.08), transparent 44%),
        var(--bg-canvas);
      padding: 56px 72px 72px;
      display: flex;
      flex-direction: column;
    }}
    .stage.aspect-vertical {{
      padding: 84px 52px 96px;
    }}
    .top-chrome {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-family: var(--font-mono);
      font-size: 16px;
      letter-spacing: 0.08em;
      color: var(--text-dim);
      border-bottom: 1px solid rgba(148, 163, 184, 0.22);
      padding-bottom: 14px;
      margin-bottom: 24px;
    }}
    .chrome-case {{ color: var(--text-main); font-weight: 700; }}
    .chrome-tc {{ color: var(--amber); font-weight: 700; }}
    .chapters-viewport {{
      position: relative;
      flex: 1;
      width: 100%;
    }}
    .doc-chapter {{
      position: absolute;
      inset: 0;
      display: none;
      flex-direction: column;
      gap: 24px;
      opacity: 0;
      transform: translateY(10px);
    }}
    .doc-chapter.is-active {{
      display: flex;
    }}
    .badge-tag {{
      display: inline-block;
      font-family: var(--font-mono);
      font-size: 14px;
      font-weight: 700;
      letter-spacing: 0.12em;
      color: var(--crimson);
      border: 1px solid rgba(239, 68, 68, 0.55);
      background: rgba(239, 68, 68, 0.12);
      padding: 6px 14px;
      border-radius: 4px;
      margin-bottom: 12px;
    }}
    .chapter-headline {{
      font-size: 52px;
      line-height: 1.12;
      font-weight: 800;
      letter-spacing: -0.02em;
      color: var(--text-main);
    }}
    .aspect-vertical .chapter-headline {{ font-size: 46px; }}
    .chapter-sub {{
      margin-top: 8px;
      font-size: 22px;
      color: var(--text-dim);
      max-width: 1120px;
    }}
    .map-frame {{
      flex: 1;
      display: flex;
      flex-direction: column;
      border: 1px solid rgba(239, 68, 68, 0.35);
      border-radius: 10px;
      overflow: hidden;
      background: #070b13;
    }}
    .map-hud-bar {{
      display: flex;
      justify-content: space-between;
      padding: 12px 20px;
      background: #0f172a;
      font-family: var(--font-mono);
      font-size: 14px;
      border-bottom: 1px solid var(--border-muted);
    }}
    .mono-amber {{ color: var(--amber); font-family: var(--font-mono); }}
    .map-svg {{ width: 100%; height: 100%; flex: 1; }}
    .dossier-stage {{
      flex: 1;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .dossier-paper {{
      position: relative;
      width: 100%;
      max-width: 1180px;
      background: var(--paper);
      color: var(--paper-ink);
      border-radius: 6px;
      padding: 44px 52px;
      box-shadow: 0 28px 65px rgba(0, 0, 0, 0.55);
      border: 1px solid #c7ba9b;
    }}
    .dossier-tab {{
      position: absolute;
      top: -28px;
      left: 36px;
      background: #d8ccb0;
      color: #44403c;
      font-family: var(--font-mono);
      font-size: 13px;
      font-weight: 700;
      padding: 6px 18px;
      border-radius: 6px 6px 0 0;
    }}
    .dossier-meta {{
      display: flex;
      justify-content: space-between;
      font-family: var(--font-mono);
      font-size: 14px;
      color: #57534e;
      border-bottom: 2px solid #292524;
      padding-bottom: 10px;
      margin-bottom: 22px;
    }}
    .dossier-paper-title {{ font-size: 32px; font-weight: 800; margin-bottom: 14px; }}
    .dossier-summary {{ font-size: 20px; line-height: 1.5; margin-bottom: 24px; color: #292524; }}
    .dossier-lines {{ display: flex; flex-direction: column; gap: 16px; }}
    .dossier-line {{ display: flex; align-items: baseline; gap: 16px; font-size: 22px; line-height: 1.4; }}
    .dossier-line-no {{ font-family: var(--font-mono); font-size: 14px; color: #78716c; font-weight: 700; }}
    .dossier-highlight-wrap {{ position: relative; display: inline-block; padding: 2px 8px; }}
    .dossier-marker {{
      position: absolute;
      inset: 0;
      background: rgba(245, 158, 11, 0.52);
      transform-origin: left center;
      transform: scaleX(0);
      z-index: 0;
    }}
    .dossier-highlight-text {{ position: relative; z-index: 1; font-weight: 600; }}
    .rubber-stamp {{
      position: absolute;
      right: 48px;
      bottom: 34px;
      border: 6px solid var(--crimson);
      color: var(--crimson);
      font-family: var(--font-mono);
      font-size: 36px;
      font-weight: 900;
      letter-spacing: 0.14em;
      padding: 10px 24px;
      border-radius: 6px;
      transform: rotate(-11deg) scale(2.2);
      opacity: 0;
      text-transform: uppercase;
    }}
    .cctv-viewport {{
      position: relative;
      flex: 1;
      border-radius: 10px;
      background: radial-gradient(circle at 50% 48%, #1e293b 0%, #090d16 74%);
      border: 1px solid #334155;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: 32px 38px;
      font-family: var(--font-mono);
    }}
    .cctv-scanlines {{
      position: absolute;
      inset: 0;
      pointer-events: none;
      background: repeating-linear-gradient(
        0deg,
        rgba(255, 255, 255, 0.03) 0px,
        rgba(255, 255, 255, 0.03) 2px,
        transparent 2px,
        transparent 5px
      );
    }}
    .cctv-vignette {{
      position: absolute;
      inset: 0;
      pointer-events: none;
      box-shadow: inset 0 0 140px rgba(0, 0, 0, 0.85);
    }}
    .cctv-corner {{
      position: absolute;
      width: 34px;
      height: 34px;
      border-color: rgba(248, 250, 252, 0.65);
      border-style: solid;
      border-width: 0;
    }}
    .cctv-corner.tl {{ top: 18px; left: 18px; border-top-width: 3px; border-left-width: 3px; }}
    .cctv-corner.tr {{ top: 18px; right: 18px; border-top-width: 3px; border-right-width: 3px; }}
    .cctv-corner.bl {{ bottom: 18px; left: 18px; border-bottom-width: 3px; border-left-width: 3px; }}
    .cctv-corner.br {{ bottom: 18px; right: 18px; border-bottom-width: 3px; border-right-width: 3px; }}
    .cctv-top-hud, .cctv-bottom-hud {{
      position: relative;
      z-index: 2;
      display: flex;
      justify-content: space-between;
      font-size: 18px;
      color: #e2e8f0;
    }}
    .cctv-rec {{ display: flex; align-items: center; gap: 10px; font-weight: 700; color: #fecaca; }}
    .rec-dot {{
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: var(--crimson);
      box-shadow: 0 0 12px var(--crimson);
    }}
    .cctv-center-reticle {{
      position: relative;
      z-index: 2;
      display: flex;
      justify-content: center;
      align-items: center;
    }}
    .cctv-reticle-box {{
      max-width: 920px;
      border: 1px dashed rgba(245, 158, 11, 0.7);
      background: rgba(9, 13, 22, 0.72);
      padding: 32px 40px;
      border-radius: 6px;
      text-align: center;
    }}
    .cctv-loc-tag {{
      display: inline-block;
      color: var(--amber);
      font-size: 15px;
      letter-spacing: 0.14em;
      margin-bottom: 12px;
    }}
    .cctv-caption {{ font-family: var(--font-sans); font-size: 28px; line-height: 1.4; color: #f8fafc; }}
    .board-surface {{
      position: relative;
      flex: 1;
      border-radius: 10px;
      background: radial-gradient(circle at 50% 50%, #1b2232 0%, #0e131f 100%);
      border: 1px solid #293548;
      padding: 42px 36px;
      display: flex;
      align-items: center;
      overflow: hidden;
    }}
    .board-strings {{
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      pointer-events: none;
      z-index: 1;
    }}
    .polaroid-grid {{
      position: relative;
      z-index: 2;
      width: 100%;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 28px;
      align-items: stretch;
    }}
    .polaroid-card {{
      position: relative;
      background: #f8fafc;
      color: #0f172a;
      padding: 16px 16px 26px;
      border-radius: 4px;
      box-shadow: 0 18px 36px rgba(0, 0, 0, 0.45);
      transform: rotate(var(--tilt, 0deg)) scale(0.92);
      opacity: 0;
    }}
    .thumbtack {{
      position: absolute;
      top: -8px;
      left: 50%;
      width: 18px;
      height: 18px;
      margin-left: -9px;
      border-radius: 50%;
      background: var(--crimson);
      box-shadow: 0 2px 6px rgba(0, 0, 0, 0.5);
    }}
    .polaroid-photo {{
      background: #111827;
      color: #f8fafc;
      min-height: 180px;
      padding: 18px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      border-radius: 2px;
      margin-bottom: 14px;
    }}
    .polaroid-tag {{ font-family: var(--font-mono); font-size: 13px; color: var(--amber); }}
    .polaroid-photo-title {{ font-size: 24px; font-weight: 800; line-height: 1.25; }}
    .polaroid-date {{ font-family: var(--font-mono); font-size: 12px; color: #94a3b8; }}
    .polaroid-caption {{ font-size: 17px; line-height: 1.35; font-weight: 600; color: #1e293b; }}
    .verdict-card {{
      flex: 1;
      border: 2px solid rgba(239, 68, 68, 0.45);
      background: linear-gradient(145deg, rgba(17, 24, 39, 0.96), rgba(9, 13, 22, 0.98));
      border-radius: 10px;
      padding: 44px 52px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 44px;
    }}
    .aspect-vertical .verdict-card {{ flex-direction: column; justify-content: center; }}
    .verdict-copy {{ flex: 1; }}
    .verdict-summary {{ font-size: 24px; color: #cbd5e1; margin-bottom: 28px; line-height: 1.45; }}
    .verdict-list {{ list-style: none; display: flex; flex-direction: column; gap: 18px; }}
    .verdict-item {{
      display: flex;
      align-items: baseline;
      gap: 16px;
      font-size: 24px;
      line-height: 1.35;
      opacity: 0;
      transform: translateX(-16px);
    }}
    .verdict-num {{ font-family: var(--font-mono); color: var(--amber); font-weight: 800; font-size: 18px; }}
    .verdict-emblem {{ transform: scale(1.6) rotate(-14deg); opacity: 0; flex-shrink: 0; }}
    .timeline-track {{
      position: absolute;
      left: 72px;
      right: 72px;
      bottom: 28px;
      height: 6px;
      background: rgba(148, 163, 184, 0.22);
      border-radius: 999px;
      overflow: hidden;
    }}
    .timeline-fill {{
      height: 100%;
      width: 0%;
      background: linear-gradient(90deg, var(--crimson), var(--amber));
    }}
  </style>
</head>
<body>
  <main class="stage {aspect_cls}" data-project-id="{_esc(project_id)}" data-aspect="{_esc(aspect)}">
    <header class="top-chrome">
      <span class="chrome-case">CASE // {_esc(project_id.upper())}</span>
      <span class="chrome-chapter" id="chrome-chapter">CH 01 / {len(chapters_meta):02d}</span>
      <span class="chrome-tc" id="chrome-tc">00:00:00:00</span>
    </header>
    <div class="chapters-viewport" id="chapters-viewport">
      {"".join(chapters_html)}
    </div>
    <div class="timeline-track" aria-hidden="true">
      <div class="timeline-fill" id="timeline-fill"></div>
    </div>
  </main>
  <script id="doc-storyboard-data" type="application/json">{safe_meta_json}</script>
  <script>
    (function () {{
      const metaEl = document.getElementById("doc-storyboard-data");
      const META = JSON.parse(metaEl.textContent || "{{}}");
      window.__DOC_META__ = META;

      const chapters = Array.from(document.querySelectorAll(".doc-chapter"));
      const tcEl = document.getElementById("chrome-tc");
      const chEl = document.getElementById("chrome-chapter");
      const fillEl = document.getElementById("timeline-fill");

      function clamp(v, lo, hi) {{
        return Math.max(lo, Math.min(hi, v));
      }}

      function easeOutCubic(x) {{
        const c = clamp(x, 0, 1);
        return 1 - Math.pow(1 - c, 3);
      }}

      function formatTimecode(sec, fps) {{
        const safe = Math.max(0, sec);
        const totalFrames = Math.floor(safe * fps + 1e-6);
        const f = totalFrames % fps;
        const totalSecs = Math.floor(totalFrames / fps);
        const s = totalSecs % 60;
        const m = Math.floor(totalSecs / 60) % 60;
        const h = Math.floor(totalSecs / 3600);
        const pad = (n) => String(n).padStart(2, "0");
        return pad(h) + ":" + pad(m) + ":" + pad(s) + ":" + pad(f);
      }}

      function updateModule(el, mod, p, timeSec, fps) {{
        const fade = easeOutCubic(clamp(p / 0.14, 0, 1));
        el.style.opacity = String(fade);
        el.style.transform = "translateY(" + ((1 - fade) * 14).toFixed(2) + "px)";

        if (mod === "red_string_map") {{
          const path = el.querySelector(".red-string-path");
          if (path && typeof path.getTotalLength === "function") {{
            const len = path.getTotalLength() || 1000;
            const drawP = easeOutCubic(clamp((p - 0.08) / 0.65, 0, 1));
            path.style.strokeDasharray = String(len);
            path.style.strokeDashoffset = String(len * (1 - drawP));
          }}
          const pins = el.querySelectorAll(".map-pin");
          pins.forEach(function (pin, i) {{
            const threshold = 0.08 + (i / Math.max(1, pins.length)) * 0.55;
            const localP = easeOutCubic(clamp((p - threshold) / 0.18, 0, 1));
            pin.style.opacity = String(localP);
          }});
        }} else if (mod === "dossier_stamp") {{
          const markers = el.querySelectorAll(".dossier-marker");
          markers.forEach(function (mk, i) {{
            const start = 0.12 + i * 0.16;
            const localP = easeOutCubic(clamp((p - start) / 0.22, 0, 1));
            mk.style.transform = "scaleX(" + localP.toFixed(4) + ")";
          }});
          const stamp = el.querySelector(".rubber-stamp");
          if (stamp) {{
            const slamP = easeOutCubic(clamp((p - 0.52) / 0.18, 0, 1));
            const scale = 2.2 - 1.2 * slamP;
            stamp.style.opacity = String(slamP);
            stamp.style.transform = "rotate(-11deg) scale(" + scale.toFixed(4) + ")";
          }}
        }} else if (mod === "cctv_35mm") {{
          const liveTc = el.querySelector(".cctv-live-tc");
          if (liveTc) liveTc.textContent = formatTimecode(timeSec, fps);
          const frameEl = el.querySelector(".cctv-frame-counter");
          if (frameEl) {{
            frameEl.textContent = "FRAME " + String(Math.floor(timeSec * fps)).padStart(4, "0");
          }}
          const recDot = el.querySelector(".rec-dot");
          if (recDot) {{
            recDot.style.opacity = Math.floor(timeSec * 2) % 2 === 0 ? "1" : "0.2";
          }}
        }} else if (mod === "polaroid_board") {{
          const cards = el.querySelectorAll(".polaroid-card");
          cards.forEach(function (card, i) {{
            const start = 0.08 + i * 0.14;
            const localP = easeOutCubic(clamp((p - start) / 0.2, 0, 1));
            const tilt = card.style.getPropertyValue("--tilt") || "0deg";
            card.style.opacity = String(localP);
            card.style.transform = "rotate(" + tilt + ") scale(" + (0.86 + 0.14 * localP).toFixed(4) + ")";
          }});
          const thread = el.querySelector(".board-thread");
          if (thread && typeof thread.getTotalLength === "function") {{
            const len = thread.getTotalLength() || 1200;
            const drawP = easeOutCubic(clamp((p - 0.22) / 0.58, 0, 1));
            thread.style.strokeDasharray = String(len);
            thread.style.strokeDashoffset = String(len * (1 - drawP));
          }}
        }} else if (mod === "verdict_seal") {{
          const items = el.querySelectorAll(".verdict-item");
          items.forEach(function (item, i) {{
            const start = 0.1 + i * 0.14;
            const localP = easeOutCubic(clamp((p - start) / 0.2, 0, 1));
            item.style.opacity = String(localP);
            item.style.transform = "translateX(" + ((1 - localP) * -18).toFixed(2) + "px)";
          }});
          const emblem = el.querySelector(".verdict-emblem");
          if (emblem) {{
            const sealP = easeOutCubic(clamp((p - 0.35) / 0.25, 0, 1));
            const scale = 1.6 - 0.6 * sealP;
            const rot = -14 + 8 * sealP;
            emblem.style.opacity = String(sealP);
            emblem.style.transform = "scale(" + scale.toFixed(4) + ") rotate(" + rot.toFixed(2) + "deg)";
          }}
        }}
      }}

      window.__DOC_SEEK__ = function (timeSec) {{
        const total = Number(META.total_duration_sec) || 1;
        const fps = Number(META.fps) || 30;
        const t = clamp(Number(timeSec) || 0, 0, total);
        const list = META.chapters || [];
        let activeIdx = 0;
        for (let i = 0; i < list.length; i++) {{
          if (t >= list[i].start_sec && (t < list[i].end_sec || i === list.length - 1)) {{
            activeIdx = i;
            break;
          }}
        }}
        const meta = list[activeIdx] || {{ id: "", module: "", start_sec: 0, duration_sec: 1 }};
        const chapterProgress = clamp((t - meta.start_sec) / Math.max(0.001, meta.duration_sec), 0, 1);

        chapters.forEach(function (el, idx) {{
          if (idx === activeIdx) {{
            el.classList.add("is-active");
            updateModule(el, meta.module, chapterProgress, t, fps);
          }} else {{
            el.classList.remove("is-active");
          }}
        }});

        if (tcEl) tcEl.textContent = formatTimecode(t, fps);
        if (chEl) {{
          chEl.textContent =
            "CH " + String(activeIdx + 1).padStart(2, "0") + " / " + String(list.length).padStart(2, "0");
        }}
        if (fillEl) {{
          fillEl.style.width = ((t / total) * 100).toFixed(3) + "%";
        }}

        return {{
          timeSec: t,
          frame: Math.floor(t * fps),
          chapterIndex: activeIdx,
          chapterId: meta.id,
          module: meta.module,
          chapterProgress: Number(chapterProgress.toFixed(4)),
          gsapAvailable: typeof window.gsap !== "undefined"
        }};
      }};

      window.__DOC_SEEK__(0);
    }})();
  </script>
</body>
</html>
"""


def compile_doc_project(
    spec_path: str | Path,
    out_dir: str | Path,
    *,
    generate_sfx: bool = True,
    sfx_kit_dir: str | Path | None = None,
    verify_sfx_manifest_sha256: bool = True,
) -> dict[str, Any]:
    """Compile a validated storyboard JSON into index.html, render_manifest.json, and procedural WAV SFX."""
    src_path = Path(spec_path)
    check_no_symlinks_in_path(src_path)
    if not src_path.is_file():
        raise ValueError(f"Storyboard spec file not found: {src_path}")

    try:
        spec = json.loads(src_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Failed to parse storyboard JSON {src_path}: {exc}") from exc

    summary = validate_doc_storyboard(spec)
    dest_dir = Path(out_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    html_content = build_doc_html(spec)
    html_path = dest_dir / "index.html"
    html_path.write_text(html_content, encoding="utf-8")

    width, height = _ASPECT_DIMENSIONS[summary["aspect"]]
    fps = summary["fps"]
    target_lufs = float(spec["audio"].get("target_lufs", -16.0) or -16.0)

    chapters_timeline: list[dict[str, Any]] = []
    sfx_timeline: list[dict[str, Any]] = []
    unique_sfx_names: list[str] = []
    cursor = 0.0

    for chapter in spec["chapters"]:
        dur = float(chapter["duration_sec"])
        start_sec = round(cursor, 3)
        end_sec = round(cursor + dur, 3)
        chapters_timeline.append(
            {
                "id": chapter["id"],
                "module": chapter["module"],
                "start_sec": start_sec,
                "end_sec": end_sec,
                "duration_sec": dur,
            }
        )
        for cue in chapter.get("sfx") or []:
            cue_name = cue["name"]
            abs_time = round(start_sec + float(cue["offset_sec"]), 3)
            sfx_timeline.append(
                {
                    "chapter_id": chapter["id"],
                    "name": cue_name,
                    "offset_sec": float(cue["offset_sec"]),
                    "timeline_sec": abs_time,
                    "wav_relpath": f"sfx/{cue_name}.wav",
                }
            )
            if cue_name not in unique_sfx_names:
                unique_sfx_names.append(cue_name)
        cursor += dur

    generated_sfx_files: list[str] = []
    if generate_sfx and unique_sfx_names:
        sfx_dir = dest_dir / "sfx"
        sfx_dir.mkdir(parents=True, exist_ok=True)
        for name in sorted(unique_sfx_names):
            wav_path = generate_micro_sfx_wav(name, sfx_dir / f"{name}.wav")
            generated_sfx_files.append(str(wav_path.relative_to(dest_dir).as_posix()))

    vo_only_cues = [(1 + idx, cue["timeline_sec"]) for idx, cue in enumerate(sfx_timeline)]
    with_bed_cues = [(2 + idx, cue["timeline_sec"]) for idx, cue in enumerate(sfx_timeline)]

    has_sfx_kit = any(bool(ch.get("sfx_kit")) for ch in spec["chapters"])
    resolved_kit_dir: Path | None = None
    if sfx_kit_dir is not None and str(sfx_kit_dir).strip():
        resolved_kit_dir = Path(sfx_kit_dir)
    elif os.environ.get("WYZOWL_SFX_KIT_DIR", "").strip():
        resolved_kit_dir = Path(os.environ["WYZOWL_SFX_KIT_DIR"].strip())

    kit_cues_vo: list[Any] = []
    kit_cues_bed: list[Any] = []
    kit_warnings: list[str] = []
    kit_meta: dict[str, Any] | None = None
    if has_sfx_kit:
        if resolved_kit_dir is None:
            raise ValueError(
                "Storyboard chapters declare 'sfx_kit' cues but no --sfx-kit-dir "
                "or WYZOWL_SFX_KIT_DIR was provided"
            )
        kit_cues_vo, kit_warnings, pin_meta = plan_engine_c_sfx_kit_cues(
            spec,
            resolved_kit_dir,
            start_input_idx=1 + len(sfx_timeline),
            verify_manifest_sha256=verify_sfx_manifest_sha256,
        )
        kit_cues_bed, _, _ = plan_engine_c_sfx_kit_cues(
            spec,
            resolved_kit_dir,
            start_input_idx=2 + len(sfx_timeline),
            verify_manifest_sha256=verify_sfx_manifest_sha256,
        )
        kit_meta = {
            "enabled": True,
            "kit": pin_meta,
            "cache_dir": str(resolved_kit_dir),
            "cue_count": len(kit_cues_vo),
            "cues_vo_only": [c.to_dict() for c in kit_cues_vo],
            "cues_with_music_bed": [c.to_dict() for c in kit_cues_bed],
            "warnings": kit_warnings,
        }

    filter_vo_only, out_pad_vo = build_autoduck_lufs_filter(
        False,
        vo_only_cues,
        target_lufs=target_lufs,
        sfx_kit_cues=kit_cues_vo or None,
    )
    filter_with_bed, out_pad_bed = build_autoduck_lufs_filter(
        True,
        with_bed_cues,
        target_lufs=target_lufs,
        sfx_kit_cues=kit_cues_bed or None,
    )

    manifest: dict[str, Any] = {
        "schema_version": spec["schema_version"],
        "project_id": summary["project_id"],
        "title": spec["title"],
        "aspect": summary["aspect"],
        "width": width,
        "height": height,
        "fps": fps,
        "total_duration_sec": summary["total_duration_sec"],
        "total_frames": int(round(summary["total_duration_sec"] * fps)),
        "voice_engine": spec["audio"]["voice_engine"].strip().lower(),
        "copyrighted_bgm": False,
        "target_lufs": target_lufs,
        "html_relpath": "index.html",
        "chapters": chapters_timeline,
        "sfx_files": generated_sfx_files,
        "sfx_timeline": sfx_timeline,
        "ffmpeg_audio": {
            "vo_only": {"filter_complex": filter_vo_only, "output_pad": out_pad_vo},
            "with_music_bed": {"filter_complex": filter_with_bed, "output_pad": out_pad_bed},
        },
    }
    if kit_meta is not None:
        manifest["sfx_kit"] = kit_meta

    manifest_path = dest_dir / "render_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return {
        "ok": True,
        "project_id": summary["project_id"],
        "out_dir": str(dest_dir),
        "html_path": str(html_path),
        "manifest_path": str(manifest_path),
        "chapter_count": summary["chapter_count"],
        "total_duration_sec": summary["total_duration_sec"],
        "sfx_generated": generated_sfx_files,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile an Engine C documentary storyboard into offline HTML5 + procedural SFX."
    )
    parser.add_argument("--spec", type=Path, required=True, help="Path to doc_storyboard.json")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output build directory")
    parser.add_argument(
        "--no-sfx",
        action="store_true",
        help="Skip procedural WAV micro-SFX synthesis",
    )
    parser.add_argument(
        "--sfx-kit-dir",
        type=Path,
        default=None,
        help="Path to cached wyzowl/sfx-kit v1.0.0 directory (falls back to WYZOWL_SFX_KIT_DIR)",
    )
    args = parser.parse_args(argv)

    try:
        result = compile_doc_project(
            args.spec,
            args.out_dir,
            generate_sfx=not args.no_sfx,
            sfx_kit_dir=args.sfx_kit_dir,
        )
    except ValueError as exc:
        print(f"Engine C compile FAILED: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
