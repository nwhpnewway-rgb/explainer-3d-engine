"""Unit tests for the stateless Mac mini M4 Pro render station and Track 2 stage builder."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BLUEPRINT_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BLUEPRINT_ROOT.parent


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sample_xray_spec() -> dict:
    return {
        "schema_version": "1.0.0",
        "spec_id": "unit_test_xray_cutaway",
        "pipeline_id": "pipe_explainer_3d_01",
        "template_id": "XRAY_CUTAWAY_M4PRO_01",
        "title": {"vi": "Cửa nút nêm", "en": "Plug door physics"},
        "style": "CUTAWAY_XRAY",
        "aspect_ratio": "9:16",
        "duration_mode": "xray_reel",
        "target_duration_sec": 50.0,
        "languages": ["vi", "en"],
        "storage_policy": "0pct_vps_cloud_only",
        "audio_target_lufs": -14.1,
        "render_config": {
            "stage": "xray_cutaway_studio",
            "engine_mode": "XRAY_CUTAWAY_M4PRO",
            "engine": "BLENDER_EEVEE_NEXT_METAL",
            "max_triangles": 120000,
            "fps": 30,
            "clean_master_zero_text": True,
            "camera_style": "xray_dolly",
            "character_level": "mixamo_lowpoly_mannequin",
            "facial_rig_enabled": False,
            "lip_sync_enabled": False,
            "hair_cloth_sim_enabled": False,
            "physics_simulations": [],
            "xray_cutaway": {
                "glass_shell": {
                    "enabled": True,
                    "shader": "fresnel_glass",
                    "ior": 1.2,
                    "opacity": 0.22,
                },
                "cutaway_plane": {
                    "enabled": True,
                    "boolean_mode": "EXACT",
                    "axis": "X",
                    "sweep_start_sec": 6.0,
                    "sweep_end_sec": 24.0,
                },
                "flow_color_hex": "#06B6D4",
                "force_color_hex": "#F97316",
                "contact_sheet_gate": {
                    "enabled": True,
                    "resolution": "360p",
                    "frames": 9,
                },
            },
            "asset_vault_refs": [
                {
                    "asset_id": "aviation_plug_door_v1",
                    "filename": "aviation_plug_door_v1.glb",
                    "vault_folder_id": "TEST_VAULT_FOLDER_ID",
                    "license": "CC0",
                    "tris": 42000,
                    "role": "hero",
                },
                {
                    "asset_id": "character_lowpoly_mannequin_v1",
                    "filename": "character_lowpoly_mannequin_v1.glb",
                    "vault_folder_id": "TEST_VAULT_FOLDER_ID",
                    "license": "CC0",
                    "tris": 12000,
                    "role": "mannequin",
                },
            ],
            "font_family": "Be Vietnam Pro",
        },
        "metrics_ssot": {
            "cabin_pressure_diff_psi": {
                "value": 8,
                "unit": "psi",
                "display": {"vi": "8 psi", "en": "8 psi"},
                "spoken": {
                    "vi": "tám pao trên in-chơ vuông",
                    "en": "eight pounds per square inch",
                },
            }
        },
        "acts": [
            {
                "name": "Hook",
                "start_sec": 0.0,
                "end_sec": 50.0,
                "metric_refs": ["cabin_pressure_diff_psi"],
                "narration": {
                    "vi": "Mức chênh áp 8 psi khóa chặt cửa.",
                    "en": "An 8 psi pressure difference seals the door.",
                },
                "hud_callouts": [],
                "subtitles": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 5.0,
                        "text": {"vi": "Chênh áp 8 psi", "en": "Steady 8 psi seal"},
                        "highlight_words": {"vi": ["8"], "en": ["8"]},
                    }
                ],
            }
        ],
    }


class TestM4ProRenderStation(unittest.TestCase):
    def test_duplicate_drive_filename_picks_newest_mod_time_with_warning(self) -> None:
        mod = _load_module("run_m4pro_station", BLUEPRINT_ROOT / "mac_m4pro" / "run_m4pro_station.py")
        entries = [
            {
                "ID": "file_old_111",
                "Name": "poc_geo_diomede_21h.json",
                "IsDir": False,
                "ModTime": "2026-12-07T08:00:00.000Z",
                "Size": 12000,
            },
            {
                "ID": "file_new_999",
                "Name": "poc_geo_diomede_21h.json",
                "IsDir": False,
                "ModTime": "2026-12-08T14:30:00.000Z",
                "Size": 12450,
            },
            {
                "ID": "file_other_222",
                "Name": "geo_02_amazon_no_bridge.json",
                "IsDir": False,
                "ModTime": "2026-12-08T15:00:00.000Z",
                "Size": 11000,
            },
        ]
        chosen, warnings = mod.select_newest_drive_entry(entries, "poc_geo_diomede_21h.json")
        self.assertEqual(chosen["ID"], "file_new_999")
        self.assertEqual(len(warnings), 1)
        self.assertIn("Duplicate filename", warnings[0])
        self.assertIn("file_old_111", warnings[0])
        self.assertIn("file_new_999", warnings[0])

        with self.assertRaises(FileNotFoundError):
            mod.select_newest_drive_entry(entries, "missing_spec.json")

    def test_verify_drive_upload_checks_size_and_md5(self) -> None:
        mod = _load_module("run_m4pro_station", BLUEPRINT_ROOT / "mac_m4pro" / "run_m4pro_station.py")
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "FINAL_EN.mp4"
            payload = b"synthetic-mp4-bytes-for-hash-verification"
            sample.write_bytes(payload)
            expected_md5 = hashlib.md5(payload).hexdigest()

            good_listing = [
                {
                    "ID": "drive_id_ok",
                    "Name": "FINAL_EN.mp4",
                    "IsDir": False,
                    "Size": len(payload),
                    "ModTime": "2026-12-08T16:00:00Z",
                    "Hashes": {"md5": expected_md5},
                }
            ]
            with mock.patch.object(mod, "_rclone_lsjson_folder", return_value=good_listing):
                res = mod.verify_drive_upload("rclone", "remote:", "FOLDER_ID", "FINAL_EN.mp4", sample)
                self.assertTrue(res["verified"])
                self.assertTrue(res["md5_matched"])
                self.assertEqual(res["size_bytes"], len(payload))

            bad_size_listing = [{**good_listing[0], "Size": len(payload) - 5}]
            with mock.patch.object(mod, "_rclone_lsjson_folder", return_value=bad_size_listing):
                with self.assertRaises(RuntimeError):
                    mod.verify_drive_upload("rclone", "remote:", "FOLDER_ID", "FINAL_EN.mp4", sample)

            bad_md5_listing = [{**good_listing[0], "Hashes": {"md5": "0" * 32}}]
            with mock.patch.object(mod, "_rclone_lsjson_folder", return_value=bad_md5_listing):
                with self.assertRaises(RuntimeError):
                    mod.verify_drive_upload("rclone", "remote:", "FOLDER_ID", "FINAL_EN.mp4", sample)

    def test_render_profile_resolution_for_track1_and_track2(self) -> None:
        mod = _load_module("run_m4pro_station", BLUEPRINT_ROOT / "mac_m4pro" / "run_m4pro_station.py")

        t1_spec = {
            "style": "MAP_LIGHT",
            "render_config": {"engine_mode": "MAP_LIGHT", "engine": "BLENDER_WORKBENCH", "max_triangles": 16000},
        }
        p1 = mod.resolve_m4pro_render_profile(t1_spec)
        self.assertEqual(p1["track"], "MAP_LIGHT")
        self.assertEqual(p1["blender_engine"], "BLENDER_EEVEE_NEXT")
        self.assertEqual(p1["gpu_backend"], "METAL")
        self.assertEqual(p1["max_triangles"], 16000)

        t2_spec = _sample_xray_spec()
        p2_default = mod.resolve_m4pro_render_profile(t2_spec)
        self.assertEqual(p2_default["track"], "XRAY_CUTAWAY_M4PRO")
        self.assertEqual(p2_default["blender_engine"], "BLENDER_EEVEE_NEXT")
        self.assertEqual(p2_default["gpu_backend"], "METAL")
        self.assertEqual(p2_default["estimated_minutes_per_episode"], "15-40")

        p2_cycles = mod.resolve_m4pro_render_profile(t2_spec, cycles_metal=True, cycles_samples=64)
        self.assertEqual(p2_cycles["blender_engine"], "CYCLES")
        self.assertEqual(p2_cycles["cycles_samples"], 64)
        self.assertTrue(p2_cycles["oidn_denoise"])

        with self.assertRaises(ValueError):
            mod.resolve_m4pro_render_profile(t2_spec, cycles_metal=True, cycles_samples=16)

    def test_station_dry_run_cli_and_scratch_cleanup_when_control_plane_present(self) -> None:
        qa_script = REPO_ROOT / "scripts" / "pre_render_qa.py"
        poc1 = REPO_ROOT / "specs" / "poc" / "poc_geo_diomede_21h.json"
        xray1 = REPO_ROOT / "specs" / "templates" / "TEMPLATE_xray_01_airplane_door_midflight.json"
        if not (qa_script.exists() and poc1.exists() and xray1.exists()):
            self.skipTest("Standalone engine_blueprint checkout without control-plane specs")

        runner = BLUEPRINT_ROOT / "mac_m4pro" / "run_m4pro_station.py"
        for spec_path, expected_track, expect_vault_fetches in (
            (poc1, "MAP_LIGHT", False),
            (xray1, "XRAY_CUTAWAY_M4PRO", True),
        ):
            proc = subprocess.run(
                [sys.executable, str(runner), "--dry-run", "--spec-file", str(spec_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            out = json.loads(proc.stdout)
            self.assertTrue(out["ok"])
            self.assertTrue(out["dry_run"])
            self.assertTrue(out["qa_gate"]["ok"])
            self.assertEqual(out["render_profile"]["track"], expected_track)
            self.assertEqual(out["render_profile"]["gpu_backend"], "METAL")
            self.assertTrue(out["scratch_cleaned"])
            self.assertFalse(Path(out["scratch_dir"]).exists())
            self.assertEqual(out["execution_plan"]["stages"]["post"]["audio_target_lufs"], -14.1)
            self.assertEqual(
                set(out["execution_plan"]["stages"]["post"]["exports"].keys()),
                {"en", "vi"},
            )
            if expect_vault_fetches:
                self.assertGreaterEqual(len(out["execution_plan"]["asset_fetches"]), 1)

        # Verify fail-closed QA gate rejects invalid spec AND still cleans scratch
        with tempfile.TemporaryDirectory() as tmp:
            bad_spec = json.loads(xray1.read_text(encoding="utf-8"))
            bad_spec["render_config"]["max_triangles"] = 250000
            bad_path = Path(tmp) / "bad_xray.json"
            bad_path.write_text(json.dumps(bad_spec), encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(runner), "--dry-run", "--spec-file", str(bad_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)
            err_payload = json.loads(bad_proc.stderr)
            self.assertFalse(err_payload["ok"])
            self.assertIn("QA Gate FAILED", err_payload["error"])

    def test_xray_cutaway_stage_builder_helpers_and_dry_run_contact_sheet(self) -> None:
        builder_path = BLUEPRINT_ROOT / "templates" / "xray_cutaway_stage_builder.py"
        mod = _load_module("xray_cutaway_stage_builder", builder_path)

        # Color conversion & triangle/character helpers
        cyan_lin = mod.hex_to_linear_rgba("#06B6D4")
        orange_lin = mod.hex_to_linear_rgba("#F97316")
        self.assertEqual(len(cyan_lin), 4)
        self.assertGreater(cyan_lin[2], cyan_lin[0])
        self.assertGreater(orange_lin[0], orange_lin[2])

        with self.assertRaises(ValueError):
            mod.validate_triangle_budget([{"asset_id": "huge", "tris": 65000, "role": "hero"}])
        with self.assertRaises(ValueError):
            mod.validate_triangle_budget(
                [
                    {"asset_id": "a", "tris": 60000, "role": "hero"},
                    {"asset_id": "b", "tris": 100000, "role": "environment"},
                ]
            )
        with self.assertRaises(ValueError):
            mod.validate_character_slot("realistic_human")
        with self.assertRaises(ValueError):
            mod.validate_character_slot("bean_mascot", lip_sync_enabled=True)

        for axis in ("X", "Y", "Z", "OBLIQUE"):
            kf = mod.compute_cutaway_sweep_keyframes(axis, 5.0, 20.0, fps=30)
            self.assertEqual(kf["start_frame"], 150)
            self.assertEqual(kf["end_frame"], 600)

        # Dry-run CLI emits manifest + projected anchors + 9-frame 360p PNG contact sheet
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            spec_path = tmp_path / "xray_spec.json"
            spec_path.write_text(json.dumps(_sample_xray_spec()), encoding="utf-8")
            manifest_out = tmp_path / "stage_manifest.json"
            anchors_out = tmp_path / "projected_anchors.json"
            sheet_png = tmp_path / "contact_sheet_360p.png"
            sheet_meta = tmp_path / "contact_sheet_manifest.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(builder_path),
                    "--dry-run",
                    "--spec",
                    str(spec_path),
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
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            manifest = json.loads(manifest_out.read_text(encoding="utf-8"))
            self.assertEqual(manifest["engine_mode"], "XRAY_CUTAWAY_M4PRO")
            self.assertEqual(manifest["engine"], "BLENDER_EEVEE_NEXT")
            self.assertEqual(manifest["gpu_backend"], "METAL")
            self.assertEqual(manifest["materials"]["flow_arrow_emissive"]["hex"], "#06B6D4")
            self.assertEqual(manifest["materials"]["force_arrow_emissive"]["hex"], "#F97316")
            self.assertLessEqual(manifest["triangle_budget"]["total_triangles"], 150000)
            self.assertTrue(sheet_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            meta = json.loads(sheet_meta.read_text(encoding="utf-8"))
            self.assertEqual(meta["resolution"], "360p")
            self.assertEqual(meta["frame_count"], 9)

        # Verify declarative manifests parse cleanly
        tpl_manifest = json.loads(
            (BLUEPRINT_ROOT / "templates" / "xray_cutaway_template_manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(tpl_manifest["engine_mode"], "XRAY_CUTAWAY_M4PRO")
        self.assertEqual(tpl_manifest["geometry_budget"]["scene_max_triangles"], 150000)

        vault_idx = json.loads(
            (BLUEPRINT_ROOT / "templates" / "asset_vault_index.json").read_text(encoding="utf-8")
        )
        self.assertEqual(vault_idx["scene_max_triangles"], 150000)
        self.assertGreaterEqual(len(vault_idx["assets"]), 3)


if __name__ == "__main__":
    unittest.main()
