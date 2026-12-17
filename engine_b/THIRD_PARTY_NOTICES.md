# Third-Party Notices — Engine B (`engine_blueprint/engine_b/`)

This directory extracts and refactors the 4 selected procedural 3D / motion-graphics
short-video styles (`zach-d-films`, `breakdown`, `map-route`, `graph`) and shared
kit helpers (`kit/anim.py`, `kit/words.py`) from:

- **Project:** `claude-animation-skills`
- **Author:** `artemnovitckii` (Artem Novitckii)
- **Repository:** `https://github.com/artemnovitckii/claude-animation-skills`
- **Pinned Commit SHA:** `53f914f7c694b4d4db707e34ebf9af5b3fc18814`
- **License:** MIT License

---

## Stripped & Refactored Components (HaRiSystem Clean Extraction)

The following upstream components were intentionally stripped during extraction to
enforce `0%` symlinks/junctions, `0%` heavy local TTS/ASR models, `0%` binary font
blobs in git, and `0%` VPS rendering:

- **Symlink / Junction Installers & Scripts:** Stripped `install.sh`, `kit/setup.sh`,
  `kit/setup.ps1`, and all `ln -s` / `New-Item -ItemType Junction` commands.
  Module and asset resolution uses real relative paths into
  `engine_blueprint/engine_b/node_modules/` and safe file copies (`shutil.copy2`).
- **Heavy Voice / ASR Models (`~1 GB`):** Stripped `--voice` setup hooks,
  `kokoro-onnx`, `sherpa-onnx` (Parakeet ASR), `tts_elevenlabs.py`, and
  `tts_kokoro.py`. HaRiSystem renders voiceovers exclusively via `OmniVoice`,
  `VieNeu-TTS`, or `edge-tts` and feeds word-boundary timings into `kit/words.py`.
- **7 Non-Selected Upstream Style Folders:** Stripped `dan-koe`, `kurzgesagt`,
  `low-poly`, `minecraft`, `minimalistic-graphics`, `stick-figure`, and
  `zach-3d-films`.
- **Binary Webfont Files (`.woff2`):** Excluded from git to preserve the public-safe
  `0%` binary-media invariant in `engine_blueprint/`. Font dependencies are declared
  in `package.json` (`@fontsource/montserrat: 5.1.0`) and `kit/fonts/font_manifest.json`,
  with OFL license texts preserved under `kit/fonts/`.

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
