# Engine C — Clean-Room `$0` Netflix-Style Investigative Documentary Engine

> **Zero Paid APIs (`$0` Free Forever)** · **Pure Python 3.12 Stdlib** · **100% Offline HTML5/SVG/CSS/JS** · **Hyperframes & Playwright Ready**

Engine C compiles declarative documentary storyboards (`engine_c_netflix_doc_v1`) into self-contained, deterministic HTML5 investigative sequences, procedural 16-bit PCM micro-SFX WAV cues, and broadcast-grade FFmpeg `-16 LUFS` sidechain Auto-Ducking filter graphs.

---

## Architecture Overview

```text
doc_storyboard.json
   │
   ├── spec_validator.py  ──► Fail-closed schema, $0 audio policy, & OPSEC checks
   │
   ├── build_doc_html.py  ──► Self-contained offline index.html + render_manifest.json
   │                           • 1920x1080 (16:9) or 1080x1920 (9:16), 30 fps
   │                           • Deterministic window.__DOC_SEEK__(timeSec)
   │                           • Hyperframes <meta name="hyperframes-*"> tags
   │                           • Strict HTML escaping & safe JSON script embedding
   │
   └── audio_sfx.py       ──► Procedural WAV synthesizer (6 micro-SFX, 24 kHz PCM16)
                               + FFmpeg sidechaincompress auto-ducking & -16 LUFS loudnorm
```

---

## 5 Investigative Visual Modules (`100%` Code-Driven)

| Module | Visual Behavior |
|---|---|
| `red_string_map` | Tactical dark coordinate grid, animated crimson SVG vector route (`stroke-dashoffset`), radar pins & timestamps |
| `dossier_stamp` | Aged archival parchment card, animated amber marker highlight sweep, and crimson rubber-stamp slam (`CONFIDENTIAL`, `VERIFIED`, `SEALED`, custom) |
| `cctv_35mm` | Surveillance / 35mm grain frame with scanlines, corner L-brackets, lens vignette, live timecode HUD, and blinking `REC` dot |
| `polaroid_board` | Dark cork/slate evidence board holding up to 4 captioned Polaroid cards linked by animated SVG red string threads |
| `verdict_seal` | Closing documentary determination card with animated verdict seal emblem (`CASE CLOSED`, `PENDING REVIEW`, custom) & staggered takeaways |

---

## `$0` Audio Policy & 6 Procedural Micro-SFX

- **Allowed voice/audio engines:** `vieneu_tts`, `omnivoice`, `original`, `royalty_free`.
- **Forbidden paid engines (rejected fail-closed):** `gemini_tts`, `lyria`, `google_lyria`, `elevenlabs`, `openai_tts`.
- **BGM copyright guard:** `audio.copyrighted_bgm` MUST be `false`.
- **Broadcast mastering:** FFmpeg sidechain Auto-Ducking (`sidechaincompress=threshold=0.02:ratio=6:attack=25:release=320`) + `loudnorm=I=-16.0:TP=-1.5:LRA=11`.
- **Procedural micro-SFX (`audio_sfx.py`):** `paper_flip`, `stamp_thud`, `cctv_click`, `typewriter_tick`, `map_pin_ping`, `sub_boom`.

---

## CLI Usage

### 1. Validate a Storyboard (Fail-Closed)

```bash
python3 engine_blueprint/engine_c_doc/spec_validator.py \
  --spec engine_blueprint/engine_c_doc/examples/sample_doc_storyboard.json \
  --json
```

### 2. Compile Offline HTML5 Player + Procedural Micro-SFX

```bash
python3 engine_blueprint/engine_c_doc/build_doc_html.py \
  --spec engine_blueprint/engine_c_doc/examples/sample_doc_storyboard.json \
  --out-dir out/engine_c_doc
```

Pass `--no-sfx` to skip WAV generation when validating HTML output only.

---

## Hyperframes & Playwright Frame Seeking

The compiled `index.html` runs 100% offline with zero CDN requests. Any Playwright or Hyperframes frame-capture runner can advance deterministically frame-by-frame:

```js
const state = await page.evaluate((t) => window.__DOC_SEEK__(t), frameIndex / 30);
```

Each call returns `{ timeSec, frame, chapterIndex, chapterId, module, chapterProgress, gsapAvailable }` and snaps every SVG stroke, marker highlight, rubber stamp, CCTV timecode, and verdict reveal deterministically to `timeSec`.
