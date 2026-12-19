"""Standalone public-safety and functional test suite for engine_blueprint."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

import yaml

BLUEPRINT_ROOT = Path(__file__).resolve().parent.parent


def _load_render_module():
    mod_path = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
    spec = importlib.util.spec_from_file_location("render_hud_sub_tts", mod_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

ALLOWED_WORKFLOWS = (
    "01_preview_qa.yml",
    "02_render_3d_matrix.yml",
    "03_post_hud_tts.yml",
    "04_engine_a_reefer_poc.yml",
    "05_engine_b_procedural_shorts.yml",
    "06_engine_c_netflix_doc.yml",
    "07_demo_showcase_matrix.yml",
)

BINARY_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".mkv",
    ".wav",
    ".ogg",
    ".mp3",
    ".aac",
    ".png",
    ".jpg",
    ".jpeg",
    ".blend",
    ".glb",
    ".gltf",
    ".exr",
    ".ttf",
    ".otf",
    ".pyc",
}

SECRET_PATTERNS = [
    re.compile(r"\b" + p + r"[A-Za-z0-9_-]{8,}\b")
    for p in ("ghp_", "github_pat_", "ibk_", "ibsec_", "xoxb-", "xapp-", "AIza", "AKIA")
]
PERSONAL_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook)\.com\b", re.IGNORECASE)
DRIVE_URL_RE = re.compile(r"(?:drive|docs)\.google\.com/(?:drive/folders|spreadsheets/d|file/d)/[A-Za-z0-9_-]{20,}")
# Catch standalone Google Drive folder/file IDs (33-44 chars starting with '1' + mixed case/digits)
DRIVE_ID_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_-])1(?=[A-Za-z0-9_-]{31,43}(?![A-Za-z0-9_-]))(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*[a-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{32,43}")


def _write_synthetic_rgba_png(path: Path, width: int, height: int) -> Path:
    """Create a valid RGBA PNG using pure Python stdlib (zlib + struct)."""
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    # RGBA row: cyan badge (#06B6D4) at alpha 220 with filter byte 0 per scanline
    pixel = bytes((0x06, 0xB6, 0xD4, 220))
    row = b"\x00" + pixel * width
    raw = row * height
    idat = zlib.compress(raw, level=6)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png_bytes)
    return path


def _make_sample_director_spec(vi_approx: str = "gần 4 km") -> dict:
    return {
        "schema_version": "1.0.0",
        "spec_id": "unit_test_geo_demo",
        "pipeline_id": "pipe_explainer_3d_01",
        "template_id": "GEO_DEMO",
        "title": {"vi": "Minh họa địa lý", "en": "Geographic demo"},
        "style": "MAP_TO_3D",
        "aspect_ratio": "9:16",
        "duration_mode": "short_reel",
        "target_duration_sec": 70.0,
        "languages": ["vi", "en"],
        "storage_policy": "0pct_vps_cloud_only",
        "audio_target_lufs": -14.1,
        "render_config": {
            "stage": "map_to_3d_geo",
            "engine": "BLENDER_CYCLES_CPU_DENOISE",
            "fps": 30,
            "font_family": "Be Vietnam Pro",
        },
        "acts": [
            {
                "name": "Hook",
                "start_sec": 0.0,
                "end_sec": 10.0,
                "narration": {
                    "vi": f"Khoảng cách là {vi_approx}.",
                    "en": "The distance is about 4 km.",
                },
                "hud_callouts": [
                    {
                        "id": "hud_1",
                        "anchor_id": "primary_anchor",
                        "label": {"vi": f"Cự ly {vi_approx}", "en": "Gap 4 km"},
                        "color": "#F97316",
                    }
                ],
                "subtitles": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 10.0,
                        "text": {"vi": f"Cách {vi_approx}", "en": "About 4 km"},
                        "highlight_words": {"vi": ["4"], "en": ["4"]},
                    }
                ],
            }
        ],
    }


class TestEngineBlueprint(unittest.TestCase):
    def test_workflows_are_workflow_dispatch_only_and_no_eevee(self) -> None:
        wf_dir = BLUEPRINT_ROOT / ".github" / "workflows"
        files = sorted(p.name for p in wf_dir.iterdir() if p.is_file())
        self.assertEqual(files, sorted(ALLOWED_WORKFLOWS))

        for name in ALLOWED_WORKFLOWS:
            raw = (wf_dir / name).read_text(encoding="utf-8")
            parsed = yaml.safe_load(raw)
            triggers = parsed.get("on", parsed.get(True))
            self.assertIsInstance(triggers, dict, f"{name} 'on' must be mapping")
            self.assertEqual(
                list(triggers.keys()),
                ["workflow_dispatch"],
                f"{name} must ONLY allow workflow_dispatch",
            )
            self.assertNotIn("schedule", triggers)
            self.assertNotIn("cron:", raw.lower())
            self.assertNotIn("BLENDER_EEVEE_NEXT", raw)
            self.assertNotIn("BLENDER_EEVEE", raw)

    def _assert_directory_public_safe(self, scan_root: Path) -> None:
        for root, dirs, files in os.walk(scan_root):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", ".pytest_cache")]
            root_path = Path(root)
            for name in files + dirs:
                p = root_path / name
                self.assertFalse(p.is_symlink(), f"Symlink forbidden: {p}")

            for name in files:
                p = root_path / name
                self.assertNotIn(
                    p.suffix.lower(),
                    BINARY_EXTENSIONS,
                    f"Binary media file forbidden in engine_blueprint: {p}",
                )
                text = p.read_text(encoding="utf-8")
                for pat in SECRET_PATTERNS:
                    self.assertIsNone(pat.search(text), f"Secret match in {p}")
                self.assertIsNone(
                    PERSONAL_EMAIL_RE.search(text),
                    f"Personal email forbidden in engine_blueprint: {p}",
                )
                self.assertIsNone(
                    DRIVE_URL_RE.search(text),
                    f"Hardcoded Drive/Sheet URL forbidden in engine_blueprint: {p}",
                )
                self.assertIsNone(
                    DRIVE_ID_TOKEN_RE.search(text),
                    f"Hardcoded Google Drive ID token forbidden in engine_blueprint: {p}",
                )

    def test_public_safety_no_secrets_emails_drive_urls_symlinks_or_binaries(self) -> None:
        self._assert_directory_public_safe(BLUEPRINT_ROOT)

    def test_public_safety_scan_skips_dotgit_and_rejects_root_binaries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "README.md").write_text("# Clean standalone repo\n", encoding="utf-8")
            git_dir = tmp_root / ".git"
            git_dir.mkdir()
            (git_dir / "index").write_bytes(b"\x96\xff\x00gitbinary")
            pytest_cache = tmp_root / ".pytest_cache"
            pytest_cache.mkdir()
            (pytest_cache / "cache.bin").write_bytes(b"\x96\xfe\x00cache")

            # Must skip .git and .pytest_cache without UnicodeDecodeError
            self._assert_directory_public_safe(tmp_root)

            # A real binary extension outside .git must still fail
            (tmp_root / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            with self.assertRaises(AssertionError):
                self._assert_directory_public_safe(tmp_root)

    def test_notebook_valid_json_and_cycles_cuda(self) -> None:
        nb_path = BLUEPRINT_ROOT / "notebooks" / "render_gpu_fallback.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb["nbformat"], 4)
        self.assertGreaterEqual(len(nb["cells"]), 4)
        joined = "\n".join("".join(c.get("source", [])) for c in nb["cells"])
        self.assertIn("T4", joined)
        self.assertIn("CYCLES", joined.upper())
        self.assertNotIn("BLENDER_EEVEE_NEXT", joined)

    def test_build_stages_dry_run_all_5_stages_and_forbids_eevee(self) -> None:
        script = BLUEPRINT_ROOT / "stages" / "build_stages.py"
        stages = [
            "museum_wood_brass",
            "map_to_3d_geo",
            "radar_dark",
            "blueprint_grid",
            "outdoor_day",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for stage in stages:
                manifest_out = tmp_path / f"{stage}_manifest.json"
                anchors_out = tmp_path / f"{stage}_anchors.json"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--dry-run",
                        "--stage",
                        stage,
                        "--out-manifest",
                        str(manifest_out),
                        "--out-anchors",
                        str(anchors_out),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                manifest = json.loads(manifest_out.read_text(encoding="utf-8"))
                self.assertEqual(manifest["stage"], stage)
                self.assertFalse(manifest["eevee_next_enabled"])
                self.assertTrue(manifest["clean_master_zero_text"])
                if stage == "map_to_3d_geo":
                    self.assertIn("sample_tile_urls", manifest)
                    self.assertTrue(
                        all(
                            src["cost_usd"] == 0
                            for src in manifest["preset"]["open_geo_sources"]
                        )
                    )
                anchors = json.loads(anchors_out.read_text(encoding="utf-8"))
                self.assertTrue(anchors["clean_master_zero_text"])
                self.assertGreaterEqual(len(anchors["anchors"]), 2)

            bad_proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--dry-run",
                    "--stage",
                    "museum_wood_brass",
                    "--engine",
                    "BLENDER_EEVEE_NEXT",
                    "--out-manifest",
                    str(tmp_path / "bad.json"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)

    def test_render_hud_sub_tts_dry_run_and_tilde_guard(self) -> None:
        script = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
        stages_script = BLUEPRINT_ROOT / "stages" / "build_stages.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            spec_path = tmp_path / "spec.json"
            spec_path.write_text(
                json.dumps(_make_sample_director_spec("gần 4 km"), ensure_ascii=False),
                encoding="utf-8",
            )
            anchors_path = tmp_path / "anchors.json"
            subprocess.run(
                [
                    sys.executable,
                    str(stages_script),
                    "--dry-run",
                    "--stage",
                    "map_to_3d_geo",
                    "--spec-id",
                    "unit_test_geo_demo",
                    "--out-manifest",
                    str(tmp_path / "manifest.json"),
                    "--out-anchors",
                    str(anchors_path),
                ],
                check=True,
                capture_output=True,
            )

            for lang in ("vi", "en"):
                out_dir = tmp_path / f"out_{lang}"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--spec",
                        str(spec_path),
                        "--anchors",
                        str(anchors_path),
                        "--lang",
                        lang,
                        "--out-dir",
                        str(out_dir),
                        "--dry-run",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                plan = json.loads(
                    (out_dir / f"post_plan_{lang}.json").read_text(encoding="utf-8")
                )
                self.assertEqual(plan["audio_target_lufs"], -14.1)
                self.assertIn("loudnorm=I=-14.1", plan["loudnorm_filter"])
                self.assertTrue(plan["hud_overlays"][0]["anchor_resolved"])
                ass_text = (out_dir / f"subtitles_{lang}.ass").read_text(
                    encoding="utf-8"
                )
                self.assertIn("Be Vietnam Pro", ass_text)
                self.assertIn("\\k", ass_text)

            bad_spec_path = tmp_path / "bad_tilde_spec.json"
            bad_spec_path.write_text(
                json.dumps(_make_sample_director_spec("~4 km"), ensure_ascii=False),
                encoding="utf-8",
            )
            bad_proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--spec",
                    str(bad_spec_path),
                    "--anchors",
                    str(anchors_path),
                    "--lang",
                    "vi",
                    "--out-dir",
                    str(tmp_path / "out_bad"),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)

    def test_display_to_spoken_mapping_and_strict_vn_tts_guard(self) -> None:
        render_mod = _load_render_module()
        spec = {
            "schema_version": "1.0.0",
            "spec_id": "unit_test_spoken_map",
            "pipeline_id": "pipe_explainer_3d_01",
            "template_id": "GEO_DEMO",
            "title": {"vi": "Kiểm thử ánh xạ TTS", "en": "TTS mapping test"},
            "style": "MAP_TO_3D",
            "aspect_ratio": "9:16",
            "duration_mode": "short_reel",
            "target_duration_sec": 70.0,
            "languages": ["vi", "en"],
            "storage_policy": "0pct_vps_cloud_only",
            "audio_target_lufs": -14.1,
            "render_config": {
                "stage": "map_to_3d_geo",
                "engine": "BLENDER_CYCLES_CPU_DENOISE",
                "fps": 30,
                "font_family": "Be Vietnam Pro",
            },
            "metrics_ssot": {
                "island_count": {
                    "value": 2,
                    "unit": "islands",
                    "display": {"vi": "2 đảo", "en": "2 islands"},
                    "spoken": {"vi": "hai đảo", "en": "two islands"},
                },
                "distance_approx_km": {
                    "value": 4,
                    "unit": "km",
                    "display": {"vi": "gần 4 km", "en": "about 4 km"},
                    "spoken": {"vi": "gần bốn ki-lô-mét", "en": "about four kilometers"},
                },
                "distance_exact_km": {
                    "value": 3.8,
                    "unit": "km",
                    "display": {"vi": "3,8 km", "en": "3.8 km"},
                    "spoken": {"vi": "ba phảy tám ki-lô-mét", "en": "three point eight kilometers"},
                },
                "time_diff_hours": {
                    "value": 21,
                    "unit": "hours",
                    "display": {"vi": "21 giờ", "en": "21 hours"},
                    "spoken": {"vi": "hai mươi mốt giờ", "en": "twenty-one hours"},
                },
                "date_line_longitude_deg": {
                    "value": 169,
                    "unit": "degrees_west",
                    "display": {"vi": "169° Tây", "en": "169° West"},
                    "spoken": {"vi": "một trăm sáu mươi chín độ Tây", "en": "one hundred sixty-nine degrees West"},
                },
            },
            "acts": [
                {
                    "name": "Hook",
                    "start_sec": 0.0,
                    "end_sec": 8.0,
                    "metric_refs": ["island_count", "distance_approx_km", "time_diff_hours"],
                    "narration": {
                        "vi": "Trên bản đồ 3D, 2 đảo chỉ cách gần 4 km nhưng lệch 21 giờ.",
                        "en": "On this 3D map, 2 islands sit about 4 km apart yet 21 hours apart.",
                    },
                    "hud_callouts": [],
                    "subtitles": [],
                },
                {
                    "name": "PivotQuestion",
                    "start_sec": 8.0,
                    "end_sec": 20.0,
                    "metric_refs": ["distance_exact_km", "date_line_longitude_deg"],
                    "narration": {
                        "vi": "Kinh tuyến 169 độ Tây chia đôi 3,8 km mặt nước theo chuẩn B2B.",
                        "en": "At 169° West across 3.8 km, why do clocks split?",
                    },
                    "hud_callouts": [],
                    "subtitles": [],
                },
                {
                    "name": "Echo",
                    "start_sec": 20.0,
                    "end_sec": 30.0,
                    "metric_refs": ["date_line_longitude_deg"],
                    "narration": {
                        "vi": "Ranh giới tại 169° Tây giữ nguyên mốc chuẩn.",
                        "en": "The boundary at 169 degrees West holds steady.",
                    },
                    "hud_callouts": [],
                    "subtitles": [],
                },
            ],
        }

        forbidden_re = re.compile(r"[0-9°~%$€£¥±×÷/\\#@&^*+=<>|]")
        vi_plan = render_mod.build_post_plan(spec, None, "vi")
        vi_texts = [seg["text"] for seg in vi_plan["narration_segments"]]
        for text in vi_texts:
            self.assertIsNone(forbidden_re.search(text), f"Forbidden token in VI TTS: {text}")

        self.assertEqual(
            vi_texts[0],
            "Trên bản đồ ba đê, hai đảo chỉ cách gần bốn ki-lô-mét nhưng lệch hai mươi mốt giờ.",
        )
        self.assertEqual(
            vi_texts[1],
            "Kinh tuyến một trăm sáu mươi chín độ Tây chia đôi ba phảy tám ki-lô-mét mặt nước theo chuẩn bê hai bê.",
        )
        self.assertEqual(
            vi_texts[2],
            "Ranh giới tại một trăm sáu mươi chín độ Tây giữ nguyên mốc chuẩn.",
        )
        self.assertIn("169 độ Tây", vi_plan["narration_segments"][1]["display_text"])

        en_plan = render_mod.build_post_plan(spec, None, "en")
        en_texts = [seg["text"] for seg in en_plan["narration_segments"]]
        self.assertIn("two islands", en_texts[0])
        self.assertIn("about four kilometers", en_texts[0])
        self.assertIn("twenty-one hours", en_texts[0])
        self.assertIn("3D", en_texts[0])
        self.assertIn("one hundred sixty-nine degrees West", en_texts[1])
        self.assertIn("three point eight kilometers", en_texts[1])
        self.assertIn("one hundred sixty-nine degrees West", en_texts[2])

    def test_fallback_vn_normalization_and_number_to_words(self) -> None:
        render_mod = _load_render_module()

        self.assertEqual(render_mod.vi_number_to_words("0"), "không")
        self.assertEqual(render_mod.vi_number_to_words("11"), "mười một")
        self.assertEqual(render_mod.vi_number_to_words("15"), "mười lăm")
        self.assertEqual(render_mod.vi_number_to_words("21"), "hai mươi mốt")
        self.assertEqual(render_mod.vi_number_to_words("30"), "ba mươi")
        self.assertEqual(render_mod.vi_number_to_words("105"), "một trăm linh năm")
        self.assertEqual(render_mod.vi_number_to_words("169"), "một trăm sáu mươi chín")
        self.assertEqual(render_mod.vi_number_to_words("200"), "hai trăm")
        self.assertEqual(render_mod.vi_number_to_words("2020"), "hai nghìn không trăm hai mươi")
        self.assertEqual(render_mod.vi_number_to_words("3,8"), "ba phảy tám")
        self.assertEqual(render_mod.vi_number_to_words("0.5"), "không phảy năm")
        self.assertEqual(render_mod.vi_number_to_words("3,05"), "ba phảy không năm")

        fallback_spec = {
            "schema_version": "1.0.0",
            "spec_id": "unit_test_fallback_vn",
            "storage_policy": "0pct_vps_cloud_only",
            "acts": [
                {
                    "name": "Hook",
                    "start_sec": 0.0,
                    "end_sec": 10.0,
                    "narration": {
                        "vi": "Góc 30°, tốc độ 0,5 m/s, rộng 3,8 km, ngắt 200 ms, tăng 15%, giá $100, mức -5.",
                        "en": "Fallback check.",
                    },
                    "hud_callouts": [],
                    "subtitles": [],
                }
            ],
        }
        plan = render_mod.build_post_plan(fallback_spec, None, "vi")
        out_vi = plan["narration_segments"][0]["text"]
        forbidden_re = re.compile(r"[0-9°~%$€£¥±×÷/\\#@&^*+=<>|]")
        self.assertIsNone(forbidden_re.search(out_vi), f"Unexpected digit/symbol in {out_vi}")
        for expected in (
            "ba mươi độ",
            "không phảy năm mét trên giây",
            "ba phảy tám ki-lô-mét",
            "hai trăm mi-li-giây",
            "mười lăm phần trăm",
            "một trăm đô la",
            "âm năm",
        ):
            self.assertIn(expected, out_vi)

        for bad_text in ("21 giờ", "169° Tây", "~4 km", "50%", "$10", "ba phảy tám km"):
            with self.assertRaises(ValueError):
                render_mod.validate_vn_tts_spoken(bad_text, "unit_test")

    def test_map_light_mode_and_360p_contact_sheet_generation(self) -> None:
        script = BLUEPRINT_ROOT / "stages" / "build_stages.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for frame_count, expected_h in ((6, 1280), (9, 1920)):
                manifest_out = tmp_path / f"ml_{frame_count}_manifest.json"
                anchors_out = tmp_path / f"ml_{frame_count}_anchors.json"
                sheet_png = tmp_path / f"contact_sheet_{frame_count}.png"
                sheet_meta = tmp_path / f"contact_sheet_{frame_count}.json"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--dry-run",
                        "--stage",
                        "map_to_3d_geo",
                        "--engine-mode",
                        "MAP_LIGHT",
                        "--engine",
                        "BLENDER_CYCLES_CPU_DENOISE",
                        "--max-triangles",
                        "20000",
                        "--max-bounces",
                        "1",
                        "--contact-sheet-frames",
                        str(frame_count),
                        "--out-manifest",
                        str(manifest_out),
                        "--out-anchors",
                        str(anchors_out),
                        "--out-contact-sheet",
                        str(sheet_png),
                        "--out-contact-sheet-manifest",
                        str(sheet_meta),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                manifest = json.loads(manifest_out.read_text(encoding="utf-8"))
                self.assertEqual(manifest["engine_mode"], "MAP_LIGHT")
                self.assertLessEqual(manifest["triangle_budget"]["estimated_triangles"], 20000)
                self.assertEqual(manifest["cycles_max_bounces"], 1)
                self.assertFalse(manifest["heavy_pbr_enabled"])
                self.assertFalse(manifest["human_character_rigs_enabled"])

                png_bytes = sheet_png.read_bytes()
                self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
                meta = json.loads(sheet_meta.read_text(encoding="utf-8"))
                self.assertEqual(meta["resolution"], "360p")
                self.assertEqual(meta["frame_count"], frame_count)
                self.assertEqual(meta["sheet_dimensions"], {"width": 1080, "height": expected_h})

            # Rejections in MAP_LIGHT mode: >20k tris, >1 bounce, MANIM, heavy PBR, human rigs, bad frame count
            bad_cases = [
                ["--engine-mode", "MAP_LIGHT", "--max-triangles", "25000"],
                ["--engine-mode", "MAP_LIGHT", "--engine", "BLENDER_CYCLES_CPU_DENOISE", "--max-bounces", "2"],
                ["--engine-mode", "MAP_LIGHT", "--engine", "MANIM_3D_TO_2D"],
                ["--engine-mode", "MAP_LIGHT", "--heavy-pbr"],
                ["--engine-mode", "MAP_LIGHT", "--human-rigs"],
                [
                    "--engine-mode",
                    "MAP_LIGHT",
                    "--contact-sheet-frames",
                    "4",
                    "--out-contact-sheet",
                    str(tmp_path / "bad_sheet.png"),
                ],
            ]
            for extra in bad_cases:
                bad_proc = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--dry-run",
                        "--stage",
                        "map_to_3d_geo",
                        "--out-manifest",
                        str(tmp_path / "bad_ml.json"),
                        *extra,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(bad_proc.returncode, 0, f"Expected failure for args {extra}")

    def test_bilingual_final_en_vn_outputs_and_thousands_tts_normalization(self) -> None:
        render_mod = _load_render_module()
        self.assertEqual(render_mod.vi_number_to_words("4.500"), "bốn nghìn năm trăm")
        self.assertEqual(render_mod.vi_number_to_words("10.000"), "mười nghìn")
        self.assertEqual(render_mod.vi_number_to_words("3.048"), "ba nghìn không trăm bốn mươi tám")
        self.assertEqual(render_mod.en_number_to_words("4,500"), "four thousand five hundred")
        self.assertEqual(render_mod.en_number_to_words("10,000"), "ten thousand")

        spec = {
            "schema_version": "1.0.0",
            "spec_id": "unit_test_bilingual_post",
            "storage_policy": "0pct_vps_cloud_only",
            "aspect_ratio": "9:16",
            "acts": [
                {
                    "name": "Hook",
                    "start_sec": 0.0,
                    "end_sec": 8.0,
                    "narration": {
                        "vi": "Cao nguyên 4.500 m buộc máy bay hạ dưới 10.000 ft.",
                        "en": "A 4,500 m plateau blocks a 10,000 ft descent with a 21-hour gap.",
                    },
                    "hud_callouts": [],
                    "subtitles": [],
                }
            ],
        }
        en_plan = render_mod.build_post_plan(spec, None, "en", clean_master_path="clean_master_0pct_text.mp4")
        vi_plan = render_mod.build_post_plan(spec, None, "vi", clean_master_path="clean_master_0pct_text.mp4")
        self.assertEqual(en_plan["output_video"], "FINAL_EN.mp4")
        self.assertEqual(vi_plan["output_video"], "FINAL_VN.mp4")
        self.assertEqual(en_plan["audio_target_lufs"], -14.1)
        self.assertEqual(vi_plan["audio_target_lufs"], -14.1)
        self.assertEqual(en_plan["clean_master_source"], vi_plan["clean_master_source"])
        self.assertIn("bốn nghìn năm trăm mét", vi_plan["narration_segments"][0]["text"])
        self.assertIn("mười nghìn phít", vi_plan["narration_segments"][0]["text"])
        self.assertIn("four thousand five hundred meters", en_plan["narration_segments"][0]["text"])
        self.assertIn("ten thousand feet", en_plan["narration_segments"][0]["text"])
        self.assertIn("twenty-one-hour gap", en_plan["narration_segments"][0]["text"])

    def test_brand_profiles_png_validation_and_safe_zone_rules(self) -> None:
        render_mod = _load_render_module()

        # Brand profiles match locked Track 1 Geo Facts SSOT
        self.assertEqual(render_mod.BRAND_PROFILES["EN"]["channel"], "ZeroMeridian")
        self.assertEqual(render_mod.BRAND_PROFILES["EN"]["handle"], "@zeromeridian3d")
        self.assertEqual(
            render_mod.BRAND_PROFILES["EN"]["watermark_filename"],
            "watermark_zeromeridian_en_transparent.png",
        )
        self.assertEqual(render_mod.BRAND_PROFILES["VN"]["channel"], "Kinh Tuyến Số 0")
        self.assertEqual(render_mod.BRAND_PROFILES["VN"]["handle"], "@kinhtuyenso0")
        self.assertEqual(
            render_mod.BRAND_PROFILES["VN"]["watermark_filename"],
            "watermark_kinhtuyenso0_vn_transparent.png",
        )
        self.assertEqual(render_mod.get_brand_profile("en")["handle"], "@zeromeridian3d")
        self.assertEqual(render_mod.get_brand_profile("vi")["handle"], "@kinhtuyenso0")
        with self.assertRaises(ValueError):
            render_mod.get_brand_profile("fr")

        # PNG validation (valid EN 377x100, VN 417x100 & fail-closed rejections)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            en_png = _write_synthetic_rgba_png(tmp_path / "en.png", 377, 100)
            vn_png = _write_synthetic_rgba_png(tmp_path / "vn.png", 417, 100)
            self.assertEqual(render_mod.validate_png_file(en_png), (377, 100))
            self.assertEqual(render_mod.validate_png_file(vn_png), (417, 100))

            with self.assertRaises(ValueError):
                render_mod.validate_png_file(tmp_path / "missing.png")

            empty_file = tmp_path / "empty.png"
            empty_file.write_bytes(b"")
            with self.assertRaises(ValueError):
                render_mod.validate_png_file(empty_file)

            bad_magic = tmp_path / "not_a_png.png"
            bad_magic.write_text("not a png", encoding="utf-8")
            with self.assertRaises(ValueError):
                render_mod.validate_png_file(bad_magic)

            bad_ihdr = tmp_path / "bad_ihdr.png"
            bad_ihdr.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"XXXX" + struct.pack(">II", 10, 10))
            with self.assertRaises(ValueError):
                render_mod.validate_png_file(bad_ihdr)

            zero_dim = tmp_path / "zero_dim.png"
            zero_dim.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 0, 100))
            with self.assertRaises(ValueError):
                render_mod.validate_png_file(zero_dim)

        # Safe-zone placement: valid defaults, boundary values, and top-right
        p_en = render_mod.validate_watermark_placement(48, 110, 270, 0.80, 377, 100)
        self.assertEqual(p_en["x"], 48)
        self.assertEqual(p_en["y"], 110)
        self.assertEqual(p_en["scaled_height"], 72)

        p_vn = render_mod.validate_watermark_placement(48, 110, 270, 0.80, 417, 100)
        self.assertEqual(p_vn["scaled_height"], 65)

        self.assertEqual(
            render_mod.validate_watermark_placement(24, 90, 250, 0.78, 377, 100)["display_width"],
            250,
        )
        self.assertEqual(
            render_mod.validate_watermark_placement(650, 110, 290, 0.85, 377, 100)["x"],
            650,
        )
        p_tr = render_mod.validate_watermark_placement(
            48, 110, 270, 0.80, 377, 100, position="top-right"
        )
        self.assertEqual(p_tr["x"], 1080 - 270 - 48)

        # Safe-zone rejections (width, opacity, top/left margin, subtitle overlap, right-column overlap)
        bad_placements = [
            (48, 110, 249, 0.80, "top-left"),   # width < 250
            (48, 110, 291, 0.80, "top-left"),   # width > 290
            (48, 110, 270, 0.77, "top-left"),   # opacity < 0.78
            (48, 110, 270, 0.86, "top-left"),   # opacity > 0.85
            (23, 110, 270, 0.80, "top-left"),   # x < 24
            (48, 89, 270, 0.80, "top-left"),    # y < 90
            (48, 1248, 270, 0.80, "top-left"),  # y >= 65%H subtitle zone
            (48, 1200, 270, 0.80, "top-left"),  # y + scaled_h (1272) >= 1248
            (671, 110, 270, 0.80, "top-left"),  # x + w = 941 > 940 (right UI column)
            (48, 110, 270, 0.80, "bottom-left"),  # invalid position
        ]
        for x, y, w, op, pos in bad_placements:
            with self.assertRaises(ValueError, msg=f"Expected rejection for {(x, y, w, op, pos)}"):
                render_mod.validate_watermark_placement(x, y, w, op, 377, 100, position=pos)

        # Filtergraph construction for EN & VN
        en_chain = render_mod.build_watermark_filter_chain(
            x=48, y=110, display_width=270, opacity=0.80, src_w=377, src_h=100
        )
        self.assertIn("format=rgba,scale=270:-1:flags=lanczos,colorchannelmixer=aa=0.80[wm]", en_chain)
        self.assertIn("[0:v][wm]overlay=48:110:format=auto[vout]", en_chain)

        vn_chain = render_mod.build_watermark_filter_chain(
            x=48,
            y=110,
            display_width=270,
            opacity=0.80,
            src_w=417,
            src_h=100,
            position="top-right",
            base_stream="[vsub]",
            watermark_stream="[2:v]",
            output_stream="[vout]",
        )
        self.assertIn("[2:v]format=rgba,scale=270:-1:flags=lanczos,colorchannelmixer=aa=0.80[wm]", vn_chain)
        self.assertIn("[vsub][wm]overlay=762:110:format=auto[vout]", vn_chain)

    def test_post_cli_watermark_wiring_and_workflow_03_contract(self) -> None:
        script = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            spec_path = tmp_path / "spec.json"
            spec_path.write_text(
                json.dumps(_make_sample_director_spec("gần 4 km"), ensure_ascii=False),
                encoding="utf-8",
            )
            en_png = _write_synthetic_rgba_png(
                tmp_path / "watermark_zeromeridian_en_transparent.png", 377, 100
            )
            vn_png = _write_synthetic_rgba_png(
                tmp_path / "watermark_kinhtuyenso0_vn_transparent.png", 417, 100
            )

            for lang, flag, png_path, expected_channel in (
                ("en", "--watermark-en", en_png, "ZeroMeridian"),
                ("vi", "--watermark-vn", vn_png, "Kinh Tuyến Số 0"),
            ):
                out_dir = tmp_path / f"wm_{lang}"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--spec",
                        str(spec_path),
                        "--lang",
                        lang,
                        "--out-dir",
                        str(out_dir),
                        flag,
                        str(png_path),
                        "--watermark-x",
                        "48",
                        "--watermark-y",
                        "110",
                        "--watermark-width",
                        "270",
                        "--watermark-opacity",
                        "0.80",
                        "--require-watermark",
                        "--dry-run",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                report = json.loads(proc.stdout)
                self.assertTrue(report["ok"])
                self.assertEqual(report["branding"]["channel"], expected_channel)
                self.assertTrue(report["watermark"]["enabled"])
                self.assertEqual(report["watermark"]["placement"]["x"], 48)
                self.assertEqual(report["watermark"]["placement"]["y"], 110)

                plan = json.loads((out_dir / f"post_plan_{lang}.json").read_text(encoding="utf-8"))
                self.assertTrue(plan["clean_master_zero_watermark"])
                self.assertIn(str(png_path), plan["ffmpeg_command"])
                self.assertIn("colorchannelmixer=aa=0.80", " ".join(plan["ffmpeg_command"]))

            # Fail closed when --require-watermark set without watermark path
            missing_req = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--spec",
                    str(spec_path),
                    "--lang",
                    "en",
                    "--out-dir",
                    str(tmp_path / "wm_missing_req"),
                    "--require-watermark",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing_req.returncode, 0)

        # Verify 03_post_hud_tts.yml parses cleanly, stays workflow_dispatch-only, and wires watermark
        wf_path = BLUEPRINT_ROOT / ".github" / "workflows" / "03_post_hud_tts.yml"
        wf_raw = wf_path.read_text(encoding="utf-8")
        wf = yaml.safe_load(wf_raw)
        triggers = wf.get("on", wf.get(True))
        self.assertEqual(list(triggers.keys()), ["workflow_dispatch"])
        inputs = triggers["workflow_dispatch"]["inputs"]
        for key in (
            "enable_watermark",
            "watermark_en_filename",
            "watermark_vn_filename",
            "watermark_x",
            "watermark_y",
            "watermark_width",
            "watermark_opacity",
        ):
            self.assertIn(key, inputs, f"Missing input '{key}' in 03_post_hud_tts.yml")
        self.assertEqual(inputs["enable_watermark"]["type"], "boolean")
        self.assertIs(inputs["enable_watermark"]["default"], True)
        self.assertEqual(
            inputs["watermark_en_filename"]["default"],
            "watermark_zeromeridian_en_transparent.png",
        )
        self.assertEqual(
            inputs["watermark_vn_filename"]["default"],
            "watermark_kinhtuyenso0_vn_transparent.png",
        )
        self.assertIn("DRIVE_TEMPLATES_3D_FOLDER_ID", wf_raw)
        self.assertIn("rclone", wf_raw)
        self.assertIn("--require-watermark", wf_raw)
        self.assertIn("Cleanup temporary watermark PNGs", wf_raw)

        # Regression guards for live GHA WM_TMP_DIR export, RCLONE_CONF EXIT trap, and PNG basename validation
        steps = wf["jobs"]["post-hud-tts"]["steps"]
        validate_step = next(
            s for s in steps if s.get("name", "").startswith("Validate cloud-only policy")
        )
        download_step = next(
            s for s in steps if s.get("name", "").startswith("Download and verify EN/VN RGBA PNG")
        )
        self.assertIn("WATERMARK_EN_FILENAME", validate_step["env"])
        self.assertIn("WATERMARK_VN_FILENAME", validate_step["env"])
        self.assertIn(r"^[A-Za-z0-9._-]+\.png$", validate_step["run"])
        self.assertIn("export WM_TMP_DIR=", download_step["run"])
        self.assertIn('trap \'rm -f "${RCLONE_CONF:-}"\' EXIT', download_step["run"])
        self.assertIn(r"^[A-Za-z0-9._-]+\.png$", download_step["run"])

    def test_live_ffmpeg_watermark_smoke_overlay(self) -> None:
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg binary not installed in test environment")

        render_mod = _load_render_module()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            base_mp4 = tmp_path / "clean_master_1080x1920.mp4"
            gen = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=0x0A1628:s=1080x1920:d=1:r=30",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(base_mp4),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(gen.returncode, 0, gen.stderr)
            self.assertTrue(base_mp4.is_file() and base_mp4.stat().st_size > 0)

            for name, dims in (
                ("watermark_zeromeridian_en_transparent.png", (377, 100)),
                ("watermark_kinhtuyenso0_vn_transparent.png", (417, 100)),
            ):
                wm_png = _write_synthetic_rgba_png(tmp_path / name, dims[0], dims[1])
                out_mp4 = tmp_path / f"out_{dims[0]}.mp4"
                res = render_mod.apply_watermark_overlay(
                    input_video=base_mp4,
                    watermark_png=wm_png,
                    output_video=out_mp4,
                    x=48,
                    y=110,
                    display_width=270,
                    opacity=0.80,
                )
                self.assertTrue(res["ok"])
                self.assertTrue(out_mp4.is_file() and out_mp4.stat().st_size > 0)

    def test_xray_and_nwl_brand_profiles_and_geo_watermark_isolation(self) -> None:
        render_mod = _load_render_module()
        script = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"

        # Non-Geo profiles exist with 0% Geo Facts watermark defaults
        for prof in ("xray_civilian", "nwl_tpl04", "clean"):
            en_prof = render_mod.get_brand_profile("en", profile=prof)
            vi_prof = render_mod.get_brand_profile("vi", profile=prof)
            self.assertEqual(en_prof["profile"], prof)
            self.assertEqual(vi_prof["profile"], prof)
            self.assertIsNone(en_prof["watermark_filename"])
            self.assertIsNone(vi_prof["watermark_filename"])
            self.assertFalse(en_prof["watermark_default_enabled"])
            self.assertNotIn("ZeroMeridian", en_prof["channel"])
            self.assertNotIn("Kinh Tuyến Số 0", vi_prof["channel"])

        with self.assertRaises(ValueError):
            render_mod.get_brand_profile("en", profile="unknown_profile")

        nwl_spec = _make_sample_director_spec("gần 4 km")
        nwl_spec["spec_id"] = "xray_04_reefer_container_airflow"
        nwl_spec["template_id"] = "NWL_TPL_04_XRAY_04"
        nwl_spec["style"] = "CUTAWAY_XRAY"
        nwl_spec["render_config"]["stage"] = "xray_cutaway_studio"

        # Auto profile detects nwl_tpl04 with watermark off
        plan_auto_en = render_mod.build_post_plan(nwl_spec, None, "en")
        self.assertEqual(plan_auto_en["branding"]["profile"], "nwl_tpl04")
        self.assertFalse(plan_auto_en["watermark"]["enabled"])
        self.assertIsNone(plan_auto_en["branding"]["expected_watermark_filename"])

        # Explicit xray_civilian override works for Track 2 dual-use
        plan_xray_vi = render_mod.build_post_plan(
            nwl_spec, None, "vi", brand_profile="xray_civilian", disable_watermark=True
        )
        self.assertEqual(plan_xray_vi["branding"]["profile"], "xray_civilian")
        self.assertEqual(plan_xray_vi["branding"]["channel"], "Giải Mã Kỹ Thuật 3D")
        self.assertFalse(plan_xray_vi["watermark"]["enabled"])
        self.assertTrue(plan_xray_vi["watermark"]["disabled_explicitly"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            geo_en_png = _write_synthetic_rgba_png(
                tmp_path / "watermark_zeromeridian_en_transparent.png", 377, 100
            )
            custom_nwl_png = _write_synthetic_rgba_png(
                tmp_path / "watermark_nwl_tpl04_en_transparent.png", 360, 100
            )

            # Fail closed: Geo Facts watermark PNG cannot leak onto NWL / X-Ray profile
            with self.assertRaises(ValueError):
                render_mod.build_post_plan(
                    nwl_spec, None, "en", watermark_path=geo_en_png
                )

            # Explicit --disable-watermark overrides watermark_path cleanly without error
            plan_disabled = render_mod.build_post_plan(
                nwl_spec, None, "en", watermark_path=geo_en_png, disable_watermark=True
            )
            self.assertFalse(plan_disabled["watermark"]["enabled"])

            # Contradictory disable_watermark + require_watermark fails closed
            with self.assertRaises(ValueError):
                render_mod.build_post_plan(
                    nwl_spec, None, "en", disable_watermark=True, require_watermark=True
                )

            # Non-Geo custom watermark PNG is allowed on NWL profile
            plan_custom = render_mod.build_post_plan(
                nwl_spec, None, "en", watermark_path=custom_nwl_png
            )
            self.assertTrue(plan_custom["watermark"]["enabled"])
            self.assertEqual(plan_custom["watermark"]["filename"], custom_nwl_png.name)

            # CLI flags --brand-profile and --disable-watermark work end-to-end
            spec_path = tmp_path / "nwl_spec.json"
            spec_path.write_text(json.dumps(nwl_spec, ensure_ascii=False), encoding="utf-8")
            out_dir = tmp_path / "cli_nwl"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--spec",
                    str(spec_path),
                    "--lang",
                    "en",
                    "--brand-profile",
                    "xray_civilian",
                    "--disable-watermark",
                    "--out-dir",
                    str(out_dir),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["branding"]["profile"], "xray_civilian")
            self.assertFalse(report["watermark"]["enabled"])

        # 03_post_hud_tts.yml exposes brand_profile input and cross-brand guard
        wf_raw = (BLUEPRINT_ROOT / ".github" / "workflows" / "03_post_hud_tts.yml").read_text(
            encoding="utf-8"
        )
        wf = yaml.safe_load(wf_raw)
        inputs = wf.get("on", wf.get(True))["workflow_dispatch"]["inputs"]
        self.assertIn("brand_profile", inputs)
        self.assertEqual(inputs["brand_profile"]["default"], "auto")
        for opt in ("auto", "geo_facts", "xray_civilian", "nwl_tpl04", "clean"):
            self.assertIn(opt, inputs["brand_profile"]["options"])
        self.assertIn("--brand-profile", wf_raw)
        self.assertIn("--disable-watermark", wf_raw)


if __name__ == "__main__":
    unittest.main()
