# Third-Party Notices — Engine B (`engine_blueprint/engine_b/`)

This directory extracts and refactors the 7 selected procedural 3D / motion-graphics
styles (`zach-d-films`, `breakdown`, `map-route`, `graph`, `vox`, `stick-figure`,
`anthropic`) and shared kit helpers (`kit/anim.py`, `kit/words.py`) from:

- **Project:** `claude-animation-skills`
- **Author:** `artemnovitckii` (Artem Novitckii)
- **Repository:** `https://github.com/artemnovitckii/claude-animation-skills`
- **Pinned Commit SHA:** `e225238a715e5533c0c8f1579eb159a2b849760a` (initial 4-style extraction: `53f914f7c694b4d4db707e34ebf9af5b3fc18814`)
- **SPDX License:** `MIT` (MIT License)

---

## Stripped & Refactored Components (Clean Extraction & Hard IP Exclusion)

The following upstream components were intentionally stripped during extraction to
enforce `0%` symlinks/junctions, `0%` heavy local TTS/ASR models, `0%` binary media/font
blobs in git, `0%` VPS rendering, and strict IP exclusion:

- **Symlink / Junction Installers & Scripts:** Stripped `install.sh`, `kit/setup.sh`,
  `kit/setup.ps1`, and all `ln -s` / `New-Item -ItemType Junction` commands.
  Module and asset resolution uses real relative paths into
  `engine_blueprint/engine_b/node_modules/` and safe file copies (`shutil.copy2`).
- **Heavy Local Voice / ASR Models (`~1 GB`):** Stripped `--voice` setup hooks,
  `kokoro-onnx`, `sherpa-onnx` (Parakeet ASR), `tts_elevenlabs.py`, `tts_kokoro.py`,
  `align.py`, and sample `.wav` audio. Voiceovers use free cloud/neural TTS
  (`OmniVoice` / `edge-tts` EN 0.95x fallback, `0%` gTTS, `0%` paid API) +
  `wyzowl/sfx-kit` v1.0.0 (`CC0-1.0`).
- **Hard IP Exclusion (Permanently Excluded):** NEVER ported `/kurzgesagt`, `/ps2`,
  `/sims`, `/roblox`, or `/minecraft`.
- **GPU Route Isolation (`/anthropic`):** Enforced `engine_route: "MAC_MINI_M4_PRO_GPU"`
  ONLY with fail-closed refusal on GHA CPU-only runners.
- **Binary Webfont Files (`.woff2`, `.ttf`):** Excluded from git to preserve the public-safe
  `0%` binary-media invariant in `engine_blueprint/`. OFL license texts are preserved under
  `kit/fonts/` and `styles/stick_figure/engine/web/fonts/`.
- **Public-Domain Map Data (`styles/vox/world.json`):** Natural Earth coastlines/lakes and
  NOAA ETOPO1 relief data (Public Domain).

---

## MIT License (Upstream `artemnovitckii/claude-animation-skills`)

```text
MIT License

Copyright (c) 2026 Artem Novitckii

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
