"""Standalone public-safety and unit tests for Demo Showcase 2026-12-19, Engine B extensions,
Engine A Dark Technical Blueprint, and Workflow 07 (`07_demo_showcase_matrix.yml`).

Runs both from repository root (`python3 -m unittest discover -v`) and standalone inside
`engine_blueprint/` (`cd engine_blueprint && python3 -m unittest discover -v`).
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import yaml

BLUEPRINT_ROOT = Path(__file__).resolve().parent.parent
if __package__ and __package__.startswith("engine_blueprint."):
    from engine_blueprint.engine_b.kit.anim import (
        MAC_GPU_ROUTE,
        assert_gpu_route_allowed,
        resolve_aspect_canvas,
    )
    from engine_blueprint.engine_b.spec_validator import (
        FORBIDDEN_IP_STYLES,
        validate_engine_b_spec,
    )
    from engine_blueprint.post.render_hud_sub_tts import resolve_brand_profile_name
    from engine_blueprint.stages.render_demo_showcase import (
        ffprobe_verify_mp4,
        is_watermark_disabled_for_spec,
        render_qa_contact_sheet_6frame,
        run_demo_showcase,
        validate_showcase_spec_for_gha_matrix,
    )
else:
    if str(BLUEPRINT_ROOT) not in sys.path:
        sys.path.append(str(BLUEPRINT_ROOT))
    from engine_b.kit.anim import (  # noqa: E402
        MAC_GPU_ROUTE,
        assert_gpu_route_allowed,
        resolve_aspect_canvas,
    )
    from engine_b.spec_validator import (  # noqa: E402
        FORBIDDEN_IP_STYLES,
        validate_engine_b_spec,
    )
    from post.render_hud_sub_tts import resolve_brand_profile_name  # noqa: E402
    from stages.render_demo_showcase import (  # noqa: E402
        ffprobe_verify_mp4,
        is_watermark_disabled_for_spec,
        render_qa_contact_sheet_6frame,
        run_demo_showcase,
        validate_showcase_spec_for_gha_matrix,
    )

SHOWCASE_DIR = BLUEPRINT_ROOT / "specs" / "demo_showcase_20261219"
ENGINE_B_STYLES_DIR = BLUEPRINT_ROOT / "engine_b" / "styles"
WORKFLOW_07_PATH = BLUEPRINT_ROOT / ".github" / "workflows" / "07_demo_showcase_matrix.yml"

PUBLIC_CLIPS_1_TO_4 = (
    "demo_01_map_light_diomede_30s.json",
    "demo_02_vox_planes_avoid_tibet_20s.json",
    "demo_03_engine_a_reefer_dark_blueprint_25s.json",
    "demo_04_stick_figure_harien_idiom_15s.json",
)


def _write_test_wav(path: Path, duration_sec: float = 2.0, sr: int = 48000) -> Path:
    nframes = int(round(duration_sec * sr))
    frames = struct.pack("<hh", 1200, 1200) * nframes
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(frames)
    return path


class TestDemoShowcase20261219(unittest.TestCase):
    def test_hard_ip_exclusion_no_forbidden_styles_ported_and_validator_rejects(self) -> None:
        style_dirs = {p.name.lower() for p in ENGINE_B_STYLES_DIR.iterdir() if p.is_dir()}
        for forbidden in ("kurzgesagt", "ps2", "sims", "roblox", "minecraft"):
            self.assertIn(forbidden, FORBIDDEN_IP_STYLES)
            for d in style_dirs:
                self.assertNotIn(forbidden, d, f"Forbidden IP style directory found: {d}")

            rep = validate_engine_b_spec({"style": forbidden, "duration_sec": 15.0})
            self.assertFalse(rep["ok"])
            self.assertTrue(any("Forbidden IP style" in e for e in rep["errors"]))

            with self.assertRaises(ValueError):
                validate_showcase_spec_for_gha_matrix(
                    {
                        "spec_id": f"bad_{forbidden}",
                        "style": forbidden,
                        "aspect": "9:16",
                        "resolution": "1080x1920",
                        "fps": 30,
                        "duration_sec": 15.0,
                        "narration_en": "Forbidden test.",
                    }
                )

    def test_stick_figure_zero_kokoro_parakeet_and_brand_isolation(self) -> None:
        sf_dir = ENGINE_B_STYLES_DIR / "stick_figure"
        self.assertTrue(sf_dir.is_dir())
        for p in sf_dir.rglob("*"):
            if not p.is_file():
                continue
            lname = p.name.lower()
            for bad_file in ("kokoro", "parakeet", "elevenlabs", "align.py", "make.sh"):
                self.assertNotIn(bad_file, lname, f"Forbidden TTS/ASR file in stick_figure: {p}")
            self.assertNotIn(p.suffix.lower(), {".wav", ".ttf", ".mp4", ".ogg", ".png"})

        demo04 = json.loads((SHOWCASE_DIR / "demo_04_stick_figure_harien_idiom_15s.json").read_text(encoding="utf-8"))
        rep_ok = validate_engine_b_spec(demo04)
        self.assertTrue(rep_ok["ok"], f"demo_04 failed validation: {rep_ok['errors']}")

        # Reject active kokoro/parakeet/gtts/elevenlabs TTS engine
        for bad_tts in ("kokoro", "parakeet", "gtts", "elevenlabs"):
            bad = dict(demo04, tts_engine=bad_tts)
            rep_bad = validate_engine_b_spec(bad)
            self.assertFalse(rep_bad["ok"], f"Expected rejection for tts_engine={bad_tts}")

        # Reject mixing into locked 4-Mascot Gouache series
        bad_brand = dict(demo04, brand_profile="harien_4_mascot_gouache")
        rep_brand = validate_engine_b_spec(bad_brand)
        self.assertFalse(rep_brand["ok"])
        self.assertTrue(any("isolated" in e.lower() for e in rep_brand["errors"]))

        # Dry-run build.py works cleanly for both native 9:16 and 16:9
        for aspect, exp_w, exp_h in (("9:16", 1080, 1920), ("16:9", 1920, 1080)):
            proc = subprocess.run(
                [
                    sys.executable,
                    str(sf_dir / "build.py"),
                    str(SHOWCASE_DIR / "demo_04_stick_figure_harien_idiom_15s.json"),
                    "--dry-run",
                    "--aspect",
                    aspect,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            # Note: demo_04 declares resolution=1080x1920 so overriding to 16:9 with conflicting resolution fails closed!
            if aspect == "9:16":
                self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                plan = json.loads(proc.stdout)
                self.assertEqual((plan["width"], plan["height"]), (exp_w, exp_h))
            else:
                self.assertNotEqual(proc.returncode, 0)

    def test_anthropic_refused_on_gha_cpu_runner_and_requires_mac_m4_pro_gpu(self) -> None:
        anthropic_spec = {
            "spec_id": "demo_05_history_snooze_anthropic_teaser_30s",
            "demo_order": 5,
            "engine_route": MAC_GPU_ROUTE,
            "style": "anthropic_locked_horizon",
            "aspect": "16:9",
            "resolution": "1920x1080",
            "fps": 30,
            "duration_sec": 30.0,
            "narration_en": "Rest your eyes.",
            "beats": [
                {"id": "b1", "start": 0.0, "end": 10.0, "visual": "Quiet dusk sea horizon."},
                {"id": "b2", "start": 10.0, "end": 20.0, "visual": "Moonlit desert dunes."},
                {"id": "b3", "start": 20.0, "end": 30.0, "visual": "Deep night polar ice."},
            ],
        }
        self.assertTrue(validate_engine_b_spec(anthropic_spec)["ok"])

        # 1. Must refuse GHA CPU-only route in spec_validator
        bad_route = dict(anthropic_spec, engine_route="GHA_PUBLIC_MATRIX")
        rep_bad = validate_engine_b_spec(bad_route)
        self.assertFalse(rep_bad["ok"])
        self.assertTrue(any(MAC_GPU_ROUTE in e for e in rep_bad["errors"]))

        # 2. Must refuse when GITHUB_ACTIONS=true even in dry_run
        with self.assertRaises(RuntimeError):
            assert_gpu_route_allowed(
                "anthropic_locked_horizon",
                anthropic_spec,
                dry_run=True,
                env={"GITHUB_ACTIONS": "true"},
            )

        # 3. Must refuse live render on non-Apple-Silicon Linux CPU host
        with self.assertRaises(RuntimeError):
            assert_gpu_route_allowed(
                "anthropic_locked_horizon",
                anthropic_spec,
                dry_run=False,
                env={},
                system_name="Linux",
                machine_name="x86_64",
            )

        # 4. Must pass live render guard on Darwin arm64 (Mac mini M4 Pro GPU)
        assert_gpu_route_allowed(
            "anthropic_locked_horizon",
            anthropic_spec,
            dry_run=False,
            env={},
            system_name="Darwin",
            machine_name="arm64",
        )

        # 5. GHA showcase runner must strictly refuse Clip #5 / anthropic
        with self.assertRaises(RuntimeError):
            validate_showcase_spec_for_gha_matrix(anthropic_spec)

    def test_demo_03_dark_blueprint_disables_zeromeridian_watermark_and_has_neutral_iso_footer(self) -> None:
        spec_path = SHOWCASE_DIR / "demo_03_engine_a_reefer_dark_blueprint_25s.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        art = spec["art_direction_override"]
        self.assertEqual(art["background"], "gradient(#0A1628, #0D1F3C)")
        self.assertEqual(art["grid_overlay"], "technical_blueprint_1px_cyan_opacity_0.15")
        self.assertEqual(art["shell_material"], "translucent_xray_glass_with_edges_glow")
        self.assertEqual(art["supply_air_color"], "#06B6D4")
        self.assertEqual(art["return_and_overload_color"], "#F97316")
        self.assertEqual(art["red_load_line_color"], "#EF4444")
        self.assertTrue(art["disable_zeromeridian_watermark"])
        self.assertEqual(
            spec["footer_source_text"]["en"],
            "Source: ISO 668 · ISO 1496-2 · Refrigerated Container Handbook",
        )

        # Watermark must be disabled in BOTH render_demo_showcase and render_hud_sub_tts
        self.assertTrue(is_watermark_disabled_for_spec(spec))
        self.assertEqual(resolve_brand_profile_name(spec), "nwl_tpl04")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            dummy_wm = tmp_dir / "wm.png"
            dummy_wm.write_bytes(b"\x89PNG\r\n\x1a\n")
            plan = run_demo_showcase(
                spec_path,
                out_dir=tmp_dir / "out",
                watermark_png=dummy_wm,
                dry_run=True,
            )
            self.assertTrue(plan["watermark_disabled"])
            self.assertFalse(plan["watermark_applied_clean_master"])
            self.assertFalse(plan["watermark_applied_en_burned_sub"])
            self.assertEqual(
                plan["footer_source_en"],
                "Source: ISO 668 · ISO 1496-2 · Refrigerated Container Handbook",
            )

    def test_native_aspect_no_crop_and_all_four_public_specs_dry_run_cleanly(self) -> None:
        self.assertEqual(resolve_aspect_canvas("9:16"), ("9:16", 1080, 1920))
        self.assertEqual(resolve_aspect_canvas("16:9"), ("16:9", 1920, 1080))
        with self.assertRaises(ValueError):
            resolve_aspect_canvas({"aspect": "9:16", "resolution": "1920x1080"})
        with self.assertRaises(ValueError):
            resolve_aspect_canvas("4:3")

        # Clip #5 must NEVER exist inside public engine_blueprint/specs/demo_showcase_20261219/
        bundled_jsons = sorted(p.name for p in SHOWCASE_DIR.glob("*.json"))
        self.assertEqual(bundled_jsons, sorted(PUBLIC_CLIPS_1_TO_4))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for fname in PUBLIC_CLIPS_1_TO_4:
                sp = SHOWCASE_DIR / fname
                for aspect, exp_w, exp_h in (("9:16", 1080, 1920), ("16:9", 1920, 1080)):
                    plan = run_demo_showcase(
                        sp,
                        out_dir=tmp_dir / f"{sp.stem}_{aspect.replace(':', 'x')}",
                        aspect_override=aspect,
                        dry_run=True,
                    )
                    self.assertEqual(plan["mode"], "dry_run")
                    self.assertEqual((plan["width"], plan["height"]), (exp_w, exp_h))
                    self.assertFalse(plan["watermark_applied_clean_master"])

            # Verify /vox build.py supports both native 9:16 and 16:9 in dry-run
            vox_spec = tmp_dir / "vox_16x9.json"
            vox_spec.write_text(
                json.dumps(
                    {
                        "style": "vox_paper_collage",
                        "aspect": "16:9",
                        "resolution": "1920x1080",
                        "duration_sec": 20.0,
                        "title": ["Why planes", "avoid Tibet"],
                        "highlight": "Tibet",
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ENGINE_B_STYLES_DIR / "vox" / "build.py"),
                    str(vox_spec),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            vox_plan = json.loads(proc.stdout)
            self.assertEqual((vox_plan["aspect"], vox_plan["width"], vox_plan["height"]), ("16:9", 1920, 1080))

    def test_workflow_07_public_matrix_excludes_clip5_and_uses_zero_secrets(self) -> None:
        self.assertTrue(WORKFLOW_07_PATH.is_file())
        raw = WORKFLOW_07_PATH.read_text(encoding="utf-8")
        wf = yaml.safe_load(raw)
        triggers = wf.get("on", wf.get(True))
        self.assertEqual(list(triggers.keys()), ["workflow_dispatch"])
        self.assertNotIn("secrets.", raw, "07_demo_showcase_matrix.yml must require ZERO secrets")
        self.assertIn("MAC_MINI_M4_PRO_GPU" if "MAC_MINI_M4_PRO_GPU" in raw else "Clip #5", raw)

        matrix_clips = wf["jobs"]["demo-showcase-matrix"]["strategy"]["matrix"]["clip"]
        spec_ids = [c["spec_id"] for c in matrix_clips]
        self.assertEqual(
            spec_ids,
            [
                "demo_01_map_light_diomede_30s",
                "demo_02_vox_planes_avoid_tibet_20s",
                "demo_03_engine_a_reefer_dark_blueprint_25s",
                "demo_04_stick_figure_harien_idiom_15s",
            ],
        )
        for sid in spec_ids:
            self.assertNotIn("anthropic", sid)
            self.assertNotIn("demo_05", sid)

        self.assertIn("92780e7ab0cdfb557497a988089c47f46e8c7412", raw)
        self.assertIn("ffprobe_verify_mp4", raw)
        self.assertIn("demo-showcase-${{ matrix.clip.spec_id }}", raw)

    def test_blueprint_third_party_notices_cover_all_five_pinned_upstreams(self) -> None:
        notice = (BLUEPRINT_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        for expected in (
            "artemnovitckii/claude-animation-skills",
            "e225238a715e5533c0c8f1579eb159a2b849760a",
            "CloudAI-X/threejs-skills",
            "0e181866f095b5f06d005133876e926515390d95",
            "AustinZ21/cinematic-skills",
            "0e5b3fe575740cd022d9ffdec7b7568684c885a5",
            "JuneYaooo/rea-video",
            "f3069512874086cb3f98d94c87a9e64300a61396",
            "wyzowl/sfx-kit",
            "92780e7ab0cdfb557497a988089c47f46e8c7412",
            "MIT",
            "Apache-2.0",
            "CC0-1.0",
        ):
            self.assertIn(expected, notice)

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"),
        "ffmpeg/ffprobe binary not installed in test environment",
    )
    def test_live_ffmpeg_ffprobe_and_qa_sheet_verification_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav = _write_test_wav(tmp_dir / "vo.wav", duration_sec=2.0, sr=48000)
            mp4 = tmp_dir / "sample_9x16.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=#0A1628:s=1080x1920:r=30:d=2.0",
                    "-i",
                    str(wav),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-shortest",
                    str(mp4),
                ],
                check=True,
            )
            rep = ffprobe_verify_mp4(
                mp4,
                expected_width=1080,
                expected_height=1920,
                expected_fps=30,
                expected_duration_sec=2.0,
                expected_sample_rate=48000,
            )
            self.assertTrue(rep["ok"])
            self.assertEqual((rep["width"], rep["height"], rep["audio_sample_rate"]), (1080, 1920, 48000))

            sheet = render_qa_contact_sheet_6frame(mp4, tmp_dir / "qa_sheet.png", width=1080, height=1920)
            self.assertTrue(sheet.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
