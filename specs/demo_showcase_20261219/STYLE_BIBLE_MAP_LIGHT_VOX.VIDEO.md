---
videomd: "1.0"
style_bible_id: STYLE_BIBLE_MAP_LIGHT_VOX
upstream_framework: JuneYaooo/rea-video@f3069512874086cb3f98d94c87a9e64300a61396
license: Apache-2.0
applies_to:
  - demo_01_map_light_diomede_30s
  - demo_02_vox_planes_avoid_tibet_20s
aspect_native:
  - "9:16 (1080x1920 @ 30fps)"
  - "16:9 (1920x1080 @ 30fps)"
clean_master_zero_text: true
audio_policy:
  lufs_target: -14.1
  sample_rate_hz: 48000
  sfx_kit: wyzowl/sfx-kit@92780e7ab0cdfb557497a988089c47f46e8c7412
  tts_policy: free_neural_only_zero_gtts_zero_local_1gb
---

# Style Bible — MAP_LIGHT & Vox Paper Collage (`VIDEO.md`)

## 1. Visual Identity & Palette
- **MAP_LIGHT (`demo_01`)**: Deep navy `#0A1628` globe/ocean basin, `#CBD5E1` extruded low-poly terrain landmasses, `#06B6D4` dashed International Date Line meridian, `#F97316` distance arc & focus markers.
- **Vox Paper Collage (`demo_02`)**: Warm desk `#B9AD98`, matte paper stock `#F6F0E3`, halftone monochrome cutouts, highlighter yellow `#FFD800` accent, red `#E0261C` yarn flight route, stop-motion 12fps paper animation on smooth 30fps camera.

## 2. Native Aspect & Safe-Frame Rules
- Render natively at `1080x1920` (`9:16`) or `1920x1080` (`16:9`). Never crop `16:9` to produce `9:16`.
- Reserve clean center-bottom caption safe band (`y: 65%-82%`) in both Clean Master (`0%` burned text) and EN Burned-Sub variants.

## 3. Sound & Pacing
- Free cloud/neural EN voiceover (`edge-tts` / `OmniVoice`, `0%` gTTS, `0%` paid API, `0%` local 1 GB models).
- `wyzowl/sfx-kit` v1.0.0 (`CC0-1.0`) one-shot cues placed on exact beat transitions with voiceover ducking at `48 kHz` stereo (`-14.1 LUFS`).
