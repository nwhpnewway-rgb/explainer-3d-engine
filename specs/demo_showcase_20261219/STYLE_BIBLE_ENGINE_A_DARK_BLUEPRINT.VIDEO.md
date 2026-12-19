---
videomd: "1.0"
style_bible_id: STYLE_BIBLE_ENGINE_A_DARK_BLUEPRINT
upstream_framework: JuneYaooo/rea-video@f3069512874086cb3f98d94c87a9e64300a61396
threejs_reference: CloudAI-X/threejs-skills@0e181866f095b5f06d005133876e926515390d95
license: Apache-2.0
applies_to:
  - demo_03_engine_a_reefer_dark_blueprint_25s
  - xray_04_reefer_container_airflow
aspect_native:
  - "9:16 (1080x1920 @ 30fps)"
  - "16:9 (1920x1080 @ 30fps)"
clean_master_zero_text: true
disable_zeromeridian_watermark: true
footer_source_en: "Source: ISO 668 · ISO 1496-2 · Refrigerated Container Handbook"
footer_source_vi: "Nguồn: ISO 668 · ISO 1496-2 · Sổ tay Container Lạnh"
---

# Style Bible — Engine A Dark Technical Blueprint X-Ray (`VIDEO.md`)

## 1. Dark Technical Blueprint Art Direction
- **Background:** Vertical linear gradient `#0A1628` -> `#0D1F3C`.
- **Grid Overlay:** 1px cyan `#06B6D4` technical blueprint grid at `opacity: 0.15` (plus subtle 3D CAD floor reference grid).
- **Shell Material:** Translucent X-Ray glass shell (`MeshPhysicalMaterial`) with glowing `#06B6D4` CAD edges (`EdgesGeometry`).
- **Semantic Airflow Palette:**
  - Supply cold air underneath 65 mm T-bar floor rails (`2 °C`): `#06B6D4`
  - Red Load Line at 125 mm ceiling clearance: `#EF4444`
  - Return airflow & short-circuit overload simulation (`35%` reach, `12 °C` illustrative note): `#F97316`

## 2. Brand Isolation & OPSEC
- `disable_zeromeridian_watermark: true` — **0% ZeroMeridian watermark** in BOTH Clean Master AND EN Burned-Sub outputs.
- Neutral ISO source footer only (`Source: ISO 668 · ISO 1496-2 · Refrigerated Container Handbook`), **0% real shipping line names**, **0% vessel names**.

## 3. Native Aspect & Audio
- Render natively at `1080x1920` (`9:16`) or `1920x1080` (`16:9`), never cropping `16:9` to produce `9:16`.
- Mix EN voiceover + `wyzowl/sfx-kit` v1.0.0 (`CC0-1.0`) cues at `48 kHz` stereo (`-14.1 LUFS`) with voiceover ducking.
