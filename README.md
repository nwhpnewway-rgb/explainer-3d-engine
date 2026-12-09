# Explainer 3D Engine Blueprint

Public-ready 3D & 2.5D procedural rendering and localized post-production engine for cloud execution (`0% VPS`).

## Architecture Overview

1. **Procedural 3D Stages (`stages/build_stages.py`)**:
   - `museum_wood_brass`: Walnut museum plinth + brass bevel plaque + three-point studio light rig.
   - `map_to_3d_geo`: Open `$0` geographic loaders (AWS Terrarium DEM, Natural Earth, OpenStreetMap, NASA Blue/Black Marble, GEBCO Bathymetry).
   - `radar_dark`: Dark telemetry dome with cyan/orange signal rings.
   - `blueprint_grid`: Deep blueprint plane with X-Ray cutaway shell.
   - `outdoor_day`: Physical Nishita daylight rig for real-world scale comparisons.
   - **Ultra-Light `MAP_LIGHT` mode**: Enforces `<= 20,000` triangles, strictly allows `BLENDER_WORKBENCH`, `BLENDER_CYCLES_CPU_DENOISE` (`<= 1` bounce), or `THREEJS_HEADLESS`, and rejects heavy PBR, EEVEE Next on CPU, and human character rigs.
   - Emits a `0%`-text, `0%`-watermark Clean Master + `projected_anchors.json` (3D->2D projected anchor coordinates and safe zones) + lightweight 6–9 frame `360p` preview Contact Sheet (`contact_sheet_360p.png`).
   - Strictly forbids EEVEE Next on CPU (`BLENDER_CYCLES_CPU_DENOISE`, `BLENDER_WORKBENCH`, `THREEJS_HEADLESS`, or `MANIM_3D_TO_2D` only).
2. **Manual GitHub Actions Workflows (`.github/workflows/`)**:
   - `01_preview_qa.yml`: `MAP_LIGHT` policy check + lightweight 6–9 frame `360p` Contact Sheet preview (`workflow_dispatch` only).
   - `02_render_3d_matrix.yml`: Parallel chunk matrix rendering -> Clean Master stitch (`workflow_dispatch` only).
   - `03_post_hud_tts.yml`: Bilingual export (`FINAL_EN.mp4` + `FINAL_VN.mp4`) with 2D HUD, Active-Word Highlight subtitles, localized RGBA PNG brand watermark overlay, and `-14.1 LUFS` TTS from a single `0%`-text Clean Master (`workflow_dispatch` only).
3. **Tier-5 Post-Production (`post/render_hud_sub_tts.py`)**:
   - Attaches 2D HUD overlays, `Be Vietnam Pro` Active-Word Highlight ASS subtitles (`0% ~` tilde in Vietnamese), fail-closed safe-zone RGBA PNG brand watermarks, and `-14.1 LUFS` normalized VieNeu-TTS v3 Turbo voiceovers onto the Clean Master without re-rendering 3D.
4. **GPU T4 Fallback (`notebooks/render_gpu_fallback.ipynb`)**:
   - Colab Free / Kaggle Free CUDA Cycles PBR & optional `.glb` asset generation hook.

## Track 1 Geo Facts Branding & Safe-Zone Watermark Defaults

Watermarks are applied **only during bilingual post-production** (`FINAL_EN.mp4` receives the EN watermark; `FINAL_VN.mp4` receives the VN watermark). The Clean Master MP4 stays strictly `0%` text and `0%` watermark.

| Channel Track | Channel Name | Handle | Default Transparent RGBA PNG | Nominal PNG Size | Output Video |
|---|---|---|---|---|---|
| **EN (Global)** | `ZeroMeridian` | `@zeromeridian3d` | `watermark_zeromeridian_en_transparent.png` | `377x100` | `FINAL_EN.mp4` |
| **VN** | `Kinh Tuyến Số 0` | `@kinhtuyenso0` | `watermark_kinhtuyenso0_vn_transparent.png` | `417x100` | `FINAL_VN.mp4` |

- **Locked Palette & Typography:** `#0A1628` (navy base, gradient `#13294B` -> `#050C18`), `#CBD5E1` (terrain/secondary text), `#06B6D4` / `#38BDF8` (cyan primary accent), `#F97316` (orange warning/arc accent), font `Be Vietnam Pro`.
- **Safe-Zone Placement (`1080x1920` vertical `9:16`):**
  - **Position:** `top-left` (`x=48`, `y=110`), optional `top-right` (`x = W - w - 48`, `y = 110`).
  - **Display Width:** `250..290px` (default `270px`, aspect ratio preserved via `scale=<w>:-1:flags=lanczos`).
  - **Opacity:** `0.78..0.85` (default `0.80`, via `format=rgba,colorchannelmixer=aa=<opacity>`).
  - **Fail-Closed Forbidden Zones (`ValueError`):**
    - Must stay above bottom Active-Word subtitle zone (`y + scaled_h < int(frame_h * 0.65)`, i.e. `< 1248px` on `1080x1920`).
    - Must stay clear of right-hand TikTok/Reels interaction column (`140px` from right edge for `top-left`: `x + display_width <= 940`), with `x >= 24` and `y >= 90`.

## GitHub Actions Secrets & Variables (Turnkey Public Engine Export)

This blueprint contains **`0%` hardcoded cloud folder/file IDs, `0%` emails, `0%` secrets, and `0%` binary PNGs**. Configure the following in your dedicated public engine repository settings before running live workflows:

| Name | Kind | Required | Purpose |
|---|---|---|---|
| `RCLONE_CONFIG_B64` | Secret | When `enable_watermark=true` or cloud upload enabled | Base64-encoded `rclone.conf` for downloading watermark PNG templates and direct cloud uploads (decoded to temp file with `0600` and removed immediately after fetch). |
| `DRIVE_TEMPLATES_3D_FOLDER_ID` | Repository Variable or Secret | When `enable_watermark=true` | Cloud folder ID containing `watermark_zeromeridian_en_transparent.png` and `watermark_kinhtuyenso0_vn_transparent.png` (fail-closed error if unset). |
| `RCLONE_REMOTE_NAME` | Repository Variable | Optional (default `gdrive`) | Remote name configured inside `rclone.conf`. |
| `CLOUD_UPLOAD_WEBHOOK_URL` | Secret | Optional (`dry_run=false` live upload) | Direct cloud object storage upload endpoint for Clean Master and bilingual `FINAL_EN.mp4` / `FINAL_VN.mp4` exports. |

## Local Dry-Run & Verification

```bash
python3 -m unittest discover -v
python3 stages/build_stages.py --dry-run --stage map_to_3d_geo --out-manifest /tmp/manifest.json --out-anchors /tmp/anchors.json
```
