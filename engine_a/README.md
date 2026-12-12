# Engine A — Three.js Architectural CAD Cutaway (`xray_04_reefer_container_airflow`)

Public-safe Engine A implementation (`Three.js` + `esbuild` + `puppeteer-core` + `FFmpeg`) adapted from
[`Aaryan1524/Visualize` v3.2.0](https://github.com/Aaryan1524/Visualize) (MIT License — see [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)).

## Architecture & Invariants

1. **Strict Monochrome `Color Lock` (`src/engine_a_core.mjs`):**
   - `clayLight` (`#F1F0EA`): polyurethane insulated outer shell & cargo cartons
   - `clayMid` (`#D6D4CC`): extruded aluminum T-bar floor rails & lower cargo tiers
   - `clayDark` (`#9B9991`): subfloor, rear door frame, evaporator baffle & pallet bases
   - `graphite` (`#4B4E54`): front refrigeration/evaporator machinery housing & supply blower shrouds
   - Semantic thermal accents only: Cold supply air `Cyan #06B6D4`, warm return / rear hotspot `Orange #F97316`, interior `Red Load Line #DC2626`.
2. **Volumetric GLSL `airVolume()` Shader (`src/engine_a_core.mjs` & `src/reefer_scene.mjs`):**
   - Nested multi-layer fBM volumetric flow curtains + Gaussian vapor puffs showing cold supply air (`#06B6D4`) traveling under the `65 mm` T-bar floor channels and rising through pallet slots, returning warm (`#F97316`) along the `125 mm` open ceiling headspace.
   - Smoothly transitions to front-bulkhead short-circuiting (`coldReachPct` collapsing to `35%`) and rear cargo thermal hotspot (`12 °C`) when cargo breaches the `Red Load Line`.
3. **Single Source of Truth (`src/sim_model.mjs`):**
   - One `simModel()` function drives cutaway progress, camera presets, volumetric shader uniforms, thermal readouts, and `exportMetricsSsot()` for zero-drift numeric parity.
4. **Scope Lock (`scope_policy.json`):**
   - **Forbidden for the 11-episode Incoterms 2020 series** (Incoterms requires linear tabletop diorama / 2D cost-and-risk handover, never 3D cross-section slicing). Enforced fail-closed in `assertScopeAllowed()`.
5. **Clean Master `1080x1920 @ 30fps` Mode (`0%` Text / UI / Audio):**
   - `src/director_shell.mjs` strips 100% of control bars, dock buttons, web subtitles, telemetry, and callouts when built with `--clean-master` or opened with `?clean=1&ui=0&audio=0`.
   - Built-in `kokoro-js` audio is strictly disabled so the Clean Master connects directly to `engine_blueprint/post/render_hud_sub_tts.py` (`FINAL_EN.mp4` + `FINAL_VN.mp4`, `-14.1 LUFS`, `Be Vietnam Pro`).
6. **Zero Heavy Runtime on Control-Plane VPS:**
   - Never install `puppeteer-core`, Chromium, or render video on the control-plane VPS. Execute on **Apple Silicon Mac mini M4 Pro** or via GitHub Actions `workflow_dispatch` (`.github/workflows/04_engine_a_reefer_poc.yml`).

## Execution Commands (Mac mini M4 Pro or GitHub Actions)

```bash
# Offline unit tests & dry-run (no npm install / no Chrome required)
node --test engine_blueprint/engine_a/test/sim_model.test.mjs
node engine_blueprint/engine_a/scripts/build.mjs --clean-master --dry-run
node engine_blueprint/engine_a/scripts/shoot.mjs --dry-run --manifest /tmp/contact_sheet_manifest.json
node engine_blueprint/engine_a/scripts/render_clean_master.mjs --dry-run \
  --out-anchors /tmp/projected_anchors.json \
  --out-manifest /tmp/clean_render_manifest.json

# Live render on Mac mini M4 Pro (Node >=22/24 + Chrome + FFmpeg)
cd engine_blueprint/engine_a
npm ci
node scripts/build.mjs --clean-master --out dist/reefer_40hc_clean.html

# Step 1: 6-frame Contact Sheet QA gate
node scripts/shoot.mjs \
  --html dist/reefer_40hc_clean.html \
  --out out/xray_04_reefer_container_airflow_contact_sheet_360p.png \
  --manifest out/contact_sheet_manifest.json

# Step 2: Full 1080x1920 @ 30fps 0%-text Clean Master + projected_anchors.json
node scripts/render_clean_master.mjs \
  --html dist/reefer_40hc_clean.html \
  --out-video out/xray_04_reefer_container_airflow_clean_master_0pct_text.mp4 \
  --out-anchors out/xray_04_reefer_container_airflow_projected_anchors.json \
  --out-manifest out/clean_render_manifest.json
```
