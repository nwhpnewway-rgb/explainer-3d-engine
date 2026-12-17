# Explainer 3D Engine Blueprint

Public-ready 3D & 2.5D procedural rendering and localized post-production engine for cloud execution (`0% VPS`).

## Architecture Overview

1. **Cloud Drive Sync (`cloud/drive_sync.py`)**:
   - Pure-stdlib + `rclone` module configured strictly via environment variables (`0%` hardcoded Drive folder/file IDs, emails, or secrets).
   - Strict input sanitization: basename-only filenames (`^[A-Za-z0-9._-]+$`), Drive IDs (`^[A-Za-z0-9_-]+$`), and rclone remote names (`^[A-Za-z0-9._-]+$`).
   - Deterministic duplicate-filename resolution: inspects `rclone lsjson --files-only`, filters exact non-directory matches, sorts by `ModTime` descending, and downloads the newest entry by its exact Drive file ID (`rclone backend copyid`), with optional explicit `file_id` override.
   - Ephemeral `0600` `rclone.conf` created inside `RUNNER_TEMP` (or tempdir) and securely scrubbed & deleted inside `try/finally`.
   - Verified uploads: uploads artifacts and confirms remote presence plus exact byte size via `rclone lsjson`.
2. **Procedural 3D Stages & Live Blender 4.2 LTS Renderer (`stages/build_stages.py`, `stages/render_map_light_live.py`)**:
   - `museum_wood_brass`: Walnut museum plinth + brass bevel plaque + three-point studio light rig.
   - `map_to_3d_geo`: Open `$0` geographic loaders (AWS Terrarium DEM, Natural Earth, OpenStreetMap, NASA Blue/Black Marble, GEBCO Bathymetry) plus procedural live `MAP_LIGHT` 3D terrain, glowing meridian curtain, focus distance arc, and animated camera rig.
   - `radar_dark`: Dark telemetry dome with cyan/orange signal rings.
   - `blueprint_grid`: Deep blueprint plane with X-Ray cutaway shell.
   - `outdoor_day`: Physical Nishita daylight rig for real-world scale comparisons.
   - **Ultra-Light `MAP_LIGHT` mode**: Enforces `<= 20,000` triangles (pre-flight & post-mesh build), strictly allows `BLENDER_WORKBENCH` (`xvfb-run -a` + `LIBGL_ALWAYS_SOFTWARE=1`) or `BLENDER_CYCLES_CPU_DENOISE` (`<= 1` bounce + OpenImageDenoise CPU), and rejects heavy PBR, EEVEE Next on CPU, human character rigs, baked 3D text, and watermarks in the Clean Master pass.
   - Dual live execution modes:
     - **Preview mode**: Renders 6–9 keyframes at `360p` and stitches `contact_sheet_360p.png` + `projected_anchors.json`.
     - **Matrix Chunk + Stitch mode**: Renders exact `--start-frame` .. `--end-frame` chunks and stitches via FFmpeg `concat` into `<spec_id>_clean_master_0pct_text.mp4` (`1080x1920`, `30 fps`, H.264 `yuv420p`, `0%` audio/text/watermark).
3. **Bilingual Neural TTS & Tier-5 Post-Production (`post/tts_synth.py`, `post/render_hud_sub_tts.py`)**:
   - **0% gTTS Fail-Closed Guard**: Strictly rejects `gTTS`/`gtts` across CLI flags, module calls, and director specs.
   - Default cloud-free neural synthesis via `edge-tts` (`en-US-AndrewMultilingualNeural` for EN, `vi-VN-NamMinhNeural` for VN) capturing millisecond `WordBoundary` timestamps to emit synchronized Active-Word highlight `.ass` subtitles in `Be Vietnam Pro` (`0% ~` tilde in Vietnamese), plus optional `vieneu_cpu` / pre-rendered external WAV hooks.
   - Enforces `-14.1 LUFS` via FFmpeg 2-pass `loudnorm` (`measured_I`, `measured_LRA`, `measured_TP`, `measured_thresh`, `linear=true`) over voice or voice+BGM mix, overlays fail-closed safe-zone RGBA PNG watermarks, and verifies final stream geometry, codec, duration, and measured loudness via `ffprobe`/`ffmpeg`.
4. **Manual GitHub Actions Workflows (`.github/workflows/`, strictly `workflow_dispatch`-only)**:
   - `01_preview_qa.yml`: `MAP_LIGHT` policy check + live Drive spec fetch + headless Blender 4.2 LTS 6–9 frame `360p` Contact Sheet preview (`dry_run=true` supported).
   - `02_render_3d_matrix.yml`: Parallel chunk matrix rendering -> FFmpeg Clean Master stitch + verified upload to `DRIVE_RENDERS_CLEAN_FOLDER_ID`.
   - `03_post_hud_tts.yml`: Bilingual export (`<spec_id>_FINAL_EN.mp4` + `<spec_id>_FINAL_VN.mp4`) with `Be Vietnam Pro` Active-Word subtitles, localized RGBA PNG brand watermark overlay, 2-pass `-14.1 LUFS` neural TTS, and verified upload to `DRIVE_PRODUCTS_FINAL_FOLDER_ID`.
5. **GPU T4 Fallback (`notebooks/render_gpu_fallback.ipynb`)**:
   - Colab Free / Kaggle Free CUDA Cycles PBR & optional `.glb` asset generation hook.
6. **Pinned CC0-1.0 SFX Kit (`sfx_kit/wyzowl_sfx.py`)**:
   - Integrates `wyzowl/sfx-kit` v1.0.0 (`CC0-1.0`, commit `92780e7ab0cdfb557497a988089c47f46e8c7412`) across Engine A (`post/render_hud_sub_tts.py`), Engine B (`engine_b/kit/anim.py`), and Engine C (`engine_c_doc/audio_sfx.py` & `build_doc_html.py`) with `0%` `.wav` binaries committed to git.
   - Cached ephemerally on GitHub Actions via `actions/cache@v4` keyed on `wyzowl-sfx-kit-${{ runner.os }}-92780e7ab0cdfb557497a988089c47f46e8c7412`, with fail-closed SHA-256 verification of the tarball, `sounds.json`, and resolved `.wav` files, exact `sync.at / rate` placement (`adelay` / `atrim`), `under_voiceover_db` gain ducking, `"On top of speech"` non-fatal warnings, and `aresample=48000` sample-rate normalization preserving `-14.1` / `-16.0 LUFS` loudness graphs.

## Track 1 Geo Facts Branding & Safe-Zone Watermark Defaults

Watermarks are applied **only during bilingual post-production** (`FINAL_EN.mp4` receives the EN watermark; `FINAL_VN.mp4` receives the VN watermark). The Clean Master MP4 stays strictly `0%` text, `0%` audio, and `0%` watermark.

| Channel Track | Channel Name | Handle | Default Transparent RGBA PNG | Nominal PNG Size | Output Video |
|---|---|---|---|---|---|
| **EN (Global)** | `ZeroMeridian` | `@zeromeridian3d` | `watermark_zeromeridian_en_transparent.png` | `377x100` | `<spec_id>_FINAL_EN.mp4` |
| **VN** | `Kinh Tuyến Số 0` | `@kinhtuyenso0` | `watermark_kinhtuyenso0_vn_transparent.png` | `417x100` | `<spec_id>_FINAL_VN.mp4` |

- **Locked Palette & Typography:** `#0A1628` (navy base, gradient `#13294B` -> `#050C18`), `#CBD5E1` (terrain/secondary text), `#06B6D4` / `#38BDF8` (cyan primary accent), `#F97316` (orange warning/arc accent), font `Be Vietnam Pro`.
- **Safe-Zone Placement (`1080x1920` vertical `9:16`):**
  - **Position:** `top-left` (`x=48`, `y=110`), optional `top-right` (`x = W - w - 48`, `y = 110`).
  - **Display Width:** `250..290px` (default `270px`, aspect ratio preserved via `scale=<w>:-1:flags=lanczos`).
  - **Opacity:** `0.78..0.85` (default `0.80`, via `format=rgba,colorchannelmixer=aa=<opacity>`).
  - **Fail-Closed Forbidden Zones (`ValueError`):**
    - Must stay above bottom Active-Word subtitle zone (`y + scaled_h < int(frame_h * 0.65)`, i.e. `< 1248px` on `1080x1920`).
    - Must stay clear of right-hand TikTok/Reels interaction column (`140px` from right edge for `top-left`: `x + display_width <= 940`), with `x >= 24` and `y >= 90`.

## GitHub Actions Secrets & Variables (Public Engine Repository Configuration)

This blueprint contains **`0%` hardcoded cloud folder/file IDs, `0%` personal emails, `0%` tokens/secrets, `0%` symlinks, and `0%` binary media**. Configure the following **6 GitHub Secrets / Variables** on the Public Engine repository before running live workflows (`dry_run=false`):

| # | Name | Kind | Required | Purpose |
|---|---|---|---|---|
| 1 | `RCLONE_CONFIG_B64` | **Secret** | Yes (live runs) | Base64-encoded `rclone.conf` for Google Drive access. Decoded at runtime to an ephemeral `0600` file inside `RUNNER_TEMP` and wiped unconditionally in `try/finally` + `if: always()`. |
| 2 | `RCLONE_REMOTE_NAME` | **Variable** | Optional (default `gdrive`) | Sanitized rclone remote section name configured inside `rclone.conf` (`^[A-Za-z0-9._-]+$`). |
| 3 | `DRIVE_WORK_SPECS_FOLDER_ID` | **Variable or Secret** | Yes (live runs) | Google Drive folder ID storing director JSON specs (e.g., `poc_geo_diomede_21h.json`). |
| 4 | `DRIVE_TEMPLATES_3D_FOLDER_ID` | **Variable or Secret** | Yes (when `enable_watermark=true`) | Google Drive folder ID storing `watermark_zeromeridian_en_transparent.png` and `watermark_kinhtuyenso0_vn_transparent.png`. |
| 5 | `DRIVE_RENDERS_CLEAN_FOLDER_ID` | **Variable or Secret** | Yes (workflows 02 & 03) | Google Drive folder ID for `0%`-text, `0%`-watermark Clean Master MP4s and `projected_anchors.json`. |
| 6 | `DRIVE_PRODUCTS_FINAL_FOLDER_ID` | **Variable or Secret** | Yes (workflow 03 live) | Google Drive folder ID for final bilingual `<spec_id>_FINAL_EN.mp4` and `<spec_id>_FINAL_VN.mp4` exports. |

## Local Dry-Run & Verification

```bash
python3 -m unittest discover -v
python3 stages/build_stages.py --dry-run --stage map_to_3d_geo --engine-mode MAP_LIGHT --engine BLENDER_WORKBENCH --out-manifest /tmp/manifest.json --out-anchors /tmp/anchors.json
```
