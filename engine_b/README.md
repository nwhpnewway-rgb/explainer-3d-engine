# Engine B — Procedural 3D & Motion-Graphics Renderer (`9:16` & `16:9` Native)

Clean, symlink-free procedural video renderer extracted from
[`artemnovitckii/claude-animation-skills`](https://github.com/artemnovitckii/claude-animation-skills)
at commit `e225238a715e5533c0c8f1579eb159a2b849760a` (MIT License — see [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)).

## Supported Styles (7 Selected Styles; Hard IP Exclusion Enforced)

| Style | Directory | Engine | Native Aspect | Route / Guardrails |
|---|---|---|---|---|
| `zach-d-films` | `styles/zach_d_films/` | Three.js + Playwright + FFmpeg | `9:16` / `16:9` | 3D cartoon explainers |
| `breakdown` | `styles/breakdown/` | Three.js + HyperFrames | `9:16` / `16:9` | 6-layer exploded-view breakdowns |
| `map-route` | `styles/map_route/` | Three.js + HyperFrames | `9:16` / `16:9` | White 3D city route animation |
| `graph` | `styles/graph/` | SVG + GSAP + HyperFrames | `9:16` / `16:9` | Minimal animated line graph |
| `vox` (`vox_paper_collage`) | `styles/vox/` | Three.js + Stop-Motion Paper Collage | `9:16` / `16:9` | Folded paper map + halftone mountains + red yarn |
| `stick-figure` (`stick_figure_experimental`) | `styles/stick_figure/` | Canvas 2D + Playwright + FFmpeg | `9:16` / `16:9` | Experimental lane isolated from 4-Mascot Gouache; 0% local 1 GB voice/ASR models |
| `anthropic` (`anthropic_locked_horizon`) | `styles/anthropic/` | WebGL2 Procedural Shader | `16:9` / `9:16` | **MAC_MINI_M4_PRO_GPU ONLY** (refused on GHA CPU runners) |

**Hard IP Exclusion:** `/kurzgesagt`, `/ps2`, `/sims`, `/roblox`, and `/minecraft` are permanently excluded and rejected fail-closed by `spec_validator.py`.

## Execution Policy (`--no-local-vps-render`)

- **`0%` Heavy Runtimes on Control-Plane VPS (`vpsg16gb`):** Never run `npm install`, `npm ci`, Playwright Chromium downloads, or video rendering on the VPS. Only `spec_validator.py`, `node --check`, and `--dry-run` planning run on the VPS.
- **`0%` Symlinks / Junctions:** All JS packages resolve directly from `engine_blueprint/engine_b/node_modules/` on the render host (`hanario` Mac mini M4 Pro or GitHub Actions `ubuntu-latest`).
- **`0%` Local Heavy Voice/ASR Models:** Voiceovers are produced via HaRiSystem's `OmniVoice`, `VieNeu-TTS`, or `edge-tts` pipelines. Pass their word-boundary JSON into `kit/words.py` and `styles/zach_d_films/engine/captions.py`.

## Offline Validation & Dry-Run (Safe Anywhere)

```bash
# Validate a ContentCreator handoff spec (pure Python stdlib)
python3 engine_blueprint/engine_b/spec_validator.py --spec path/to/spec.json --json

# Offline syntax & dry-run checks (zero npm install / zero Chromium)
node --check engine_blueprint/engine_b/styles/zach_d_films/engine/render.mjs
node engine_blueprint/engine_b/styles/zach_d_films/engine/render.mjs --dry-run
python3 engine_blueprint/engine_b/styles/breakdown/build.py path/to/breakdown.json --dry-run
python3 engine_blueprint/engine_b/styles/map_route/build.py path/to/map_route.json --dry-run
python3 engine_blueprint/engine_b/styles/graph/build.py path/to/graph.json --dry-run
```

## Live Render on Mac mini M4 Pro (`hanario`)

```bash
# One-time dependency install on Mac mini M4 Pro (Node >= 20, FFmpeg installed)
cd engine_blueprint/engine_b
npm install --no-audit --no-fund
npx playwright install chromium

# Style 1: zach-d-films (stills first, then silent 30fps MP4)
node styles/zach_d_films/engine/render.mjs stills 1.5,6.8,14.0 /tmp/engine_b_stills
node styles/zach_d_films/engine/render.mjs video /tmp/engine_b_silent.mp4 30

# Style 2-4: breakdown / map-route / graph
python3 styles/breakdown/build.py /tmp/spec_breakdown.json --snap 1.0,3.8
python3 styles/breakdown/build.py /tmp/spec_breakdown.json

# Verified upload to Google Drive 04_RENDERS_CLEAN (env vars only, 0% hardcoded IDs)
python3 ../cloud/drive_sync.py upload-file \
  --folder-role clean \
  --local /tmp/engine_b_silent.mp4
```

## GitHub Actions On-Demand Render (`workflow_dispatch` Only)

Trigger `engine_blueprint/.github/workflows/05_engine_b_procedural_shorts.yml` manually:
- `dry_run=true` (default): validates the spec via `spec_validator.py`, runs `node --check`, and emits dry-run manifests as workflow artifacts.
- `dry_run=false`: installs dependencies in `engine_blueprint/engine_b/`, launches headless Chromium with `GL=swiftshader` on `ubuntu-latest`, renders stills/video, uploads workflow artifacts, and optionally uploads the clean render to `04_RENDERS_CLEAN` (`DRIVE_RENDERS_CLEAN_FOLDER_ID`).
