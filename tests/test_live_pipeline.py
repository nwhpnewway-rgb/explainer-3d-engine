"""Comprehensive offline unit & local FFmpeg live smoke tests for PR #8 live engine modules.

Covers:
  - cloud/drive_sync.py (sanitizers, duplicate newest-ModTime dedup, explicit file_id,
    0600 ephemeral rclone.conf cleanup on error, verified upload byte check)
  - post/tts_synth.py (0% gTTS fail-closed guard, WordBoundary ms -> Active-Word ASS,
    pre-rendered WAV fallback)
  - stages/render_map_light_live.py & stages/build_stages.py (MAP_LIGHT <=20k tris,
    0% EEVEE CPU, 0% text/watermark in Clean Master, palette parsing, headless Blender
    command builder, live FFmpeg chunk & contact-sheet stitching)
  - Real local FFmpeg EN+VN live post-production smoke test (Active-Word ASS + RGBA PNG
    safe-zone watermark + 2-pass -14.1 LUFS loudnorm + ffprobe/LUFS verification)
  - Workflow YAML validity, workflow_dispatch-only, and 6-env-var README contract
"""

from __future__ import annotations

import base64
import importlib.util
import json
import math
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zlib
from pathlib import Path
from typing import Any

import yaml

BLUEPRINT_ROOT = Path(__file__).resolve().parent.parent


def _load_module(rel_path: str, name: str):
    mod_path = BLUEPRINT_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, mod_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_rgba_png(path: Path, width: int, height: int) -> Path:
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    row = b"\x00" + bytes((0x06, 0xB6, 0xD4, 215)) * width
    idat = zlib.compress(row * height, level=6)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )
    return path


def _write_sine_wav(path: Path, duration_sec: float = 2.0, freq_hz: float = 440.0, rate: int = 48000) -> Path:
    """Synthesize a clean 16-bit stereo PCM sine-wave WAV for offline loudness/FFmpeg smoke testing."""
    total_samples = int(duration_sec * rate)
    frames = bytearray()
    amp = int(32767 * 0.25)
    for i in range(total_samples):
        val = int(amp * math.sin(2.0 * math.pi * freq_hz * (i / float(rate))))
        frames.extend(struct.pack("<hh", val, val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(frames))
    return path


def _sample_map_light_spec() -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "spec_id": "smoke_diomede_21h",
        "pipeline_id": "pipe_explainer_3d_01",
        "template_id": "GEO_MAP_TO_3D_01",
        "title": {"vi": "Hai đảo Diomede", "en": "Two Diomede Islands"},
        "style": "MAP_LIGHT",
        "aspect_ratio": "9:16",
        "duration_mode": "short_reel",
        "target_duration_sec": 2.0,
        "languages": ["vi", "en"],
        "storage_policy": "0pct_vps_cloud_only",
        "audio_target_lufs": -14.1,
        "render_config": {
            "stage": "map_to_3d_geo",
            "engine_mode": "MAP_LIGHT",
            "engine": "BLENDER_WORKBENCH",
            "max_triangles": 16000,
            "max_bounces": 1,
            "heavy_pbr_enabled": False,
            "human_character_rigs_enabled": False,
            "eevee_next_enabled": False,
            "clean_master_zero_text": True,
            "zero_human_characters": True,
            "fps": 30,
            "font_family": "Be Vietnam Pro",
            "tts_engine": "edge-tts",
            "visual_palette": {
                "ocean_deep": "#0A1628",
                "terrain_ridge": "#CBD5E1",
                "primary_flow": "#06B6D4",
                "secondary_emphasis": "#F97316",
            },
        },
        "acts": [
            {
                "name": "Hook",
                "start_sec": 0.0,
                "end_sec": 2.0,
                "camera_cue": "Globe dive into strait",
                "visual_action": "DEM terrain extrudes with glowing cyan meridian",
                "narration": {
                    "vi": "Hai đảo chỉ cách nhau gần 4 km nhưng lệch 21 giờ.",
                    "en": "Two islands sit about 4 km apart yet 21 hours apart.",
                },
                "hud_callouts": [
                    {
                        "id": "hud_gap",
                        "anchor_id": "bering_gap_arc",
                        "label": {"vi": "Gần 4 km", "en": "About 4 km"},
                        "color": "#F97316",
                    }
                ],
                "subtitles": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 1.0,
                        "text": {"vi": "Cách gần 4 km", "en": "About 4 km apart"},
                        "highlight_words": {"vi": ["4"], "en": ["4"]},
                    },
                    {
                        "start_sec": 1.0,
                        "end_sec": 2.0,
                        "text": {"vi": "Nhưng lệch 21 giờ", "en": "Yet 21 hours apart"},
                        "highlight_words": {"vi": ["21"], "en": ["21"]},
                    },
                ],
            }
        ],
    }


class TestDriveSync(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_module("cloud/drive_sync.py", "drive_sync_mod")

    def test_strict_input_sanitization(self) -> None:
        self.assertEqual(self.mod.sanitize_filename("poc_geo_diomede_21h.json"), "poc_geo_diomede_21h.json")
        for bad_name in (
            "",
            "../secret.json",
            "dir/file.json",
            "dir\\file.json",
            "file with spaces.json",
            "file;rm -rf /.json",
            "file$(id).json",
            "..",
            ".",
        ):
            with self.assertRaises(ValueError, msg=f"Expected rejection for filename={bad_name!r}"):
                self.mod.sanitize_filename(bad_name)

        self.assertEqual(self.mod.sanitize_drive_id("folder_work_specs_demo-01"), "folder_work_specs_demo-01")
        for bad_id in ("", "id/with/slash", "id with space", "id;cmd", "id.dot"):
            with self.assertRaises(ValueError, msg=f"Expected rejection for drive_id={bad_id!r}"):
                self.mod.sanitize_drive_id(bad_id)

        self.assertEqual(self.mod.sanitize_remote_name("gdrive_prod.1"), "gdrive_prod.1")
        for bad_remote in ("bad/remote", "bad..remote", "bad remote", "bad;remote"):
            with self.assertRaises(ValueError, msg=f"Expected rejection for remote={bad_remote!r}"):
                self.mod.sanitize_remote_name(bad_remote)

    def test_duplicate_filename_picks_newest_modtime_and_explicit_file_id_override(self) -> None:
        cfg_b64 = base64.b64encode(b"[gdrive]\ntype = drive\n").decode("ascii")
        lsjson_entries = [
            {"ID": "dir_ignore_001", "Name": "poc_geo_diomede_21h.json", "IsDir": True, "Size": -1, "ModTime": "2026-12-09T12:00:00Z"},
            {"ID": "file_older_001", "Name": "poc_geo_diomede_21h.json", "IsDir": False, "Size": 18, "ModTime": "2026-12-08T08:00:00Z"},
            {"ID": "file_newest_002", "Name": "poc_geo_diomede_21h.json", "IsDir": False, "Size": 22, "ModTime": "2026-12-09T10:15:30.123456789Z"},
            {"ID": "file_other_003", "Name": "other.json", "IsDir": False, "Size": 10, "ModTime": "2026-12-09T11:00:00Z"},
        ]

        recorded_cmds: list[list[str]] = []

        def fake_runner(cmd, **kwargs):
            recorded_cmds.append(list(cmd))
            if cmd[1] == "lsjson":
                return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(lsjson_entries), stderr="")
            if cmd[1] == "backend" and cmd[2] == "copyid":
                file_id = cmd[6]
                dest = Path(cmd[7])
                payload = b'{"spec_id":"newest22"}' if file_id == "file_newest_002" else b'{"spec_id":"explicit"}'
                dest.write_bytes(payload)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            raise AssertionError(f"Unexpected rclone command: {cmd}")

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "spec.json"
            res = self.mod.fetch_drive_file(
                dest_path=dest,
                folder_id="folder_specs_demo",
                filename="poc_geo_diomede_21h.json",
                config_b64=cfg_b64,
                remote_name="gdrive",
                runner=fake_runner,
                temp_root=tmp,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["file_id"], "file_newest_002")
            self.assertEqual(res["duplicate_count"], 2)
            self.assertEqual(res["resolution_mode"], "newest_modtime_dedup")
            self.assertEqual(dest.read_bytes(), b'{"spec_id":"newest22"}')

            # Explicit file_id override skips lsjson and calls backend copyid directly
            recorded_cmds.clear()
            dest2 = Path(tmp) / "spec_explicit.json"
            res2 = self.mod.fetch_drive_file(
                dest_path=dest2,
                file_id="file_explicit_999",
                config_b64=cfg_b64,
                remote_name="gdrive",
                runner=fake_runner,
                temp_root=tmp,
            )
            self.assertEqual(res2["file_id"], "file_explicit_999")
            self.assertEqual(res2["resolution_mode"], "explicit_file_id")
            self.assertEqual(len(recorded_cmds), 1)
            self.assertEqual(recorded_cmds[0][1:3], ["backend", "copyid"])

    def test_ephemeral_rclone_config_0600_and_cleanup_on_error(self) -> None:
        cfg_b64 = base64.b64encode(b"[gdrive]\ntype = drive\ntoken = demo\n").decode("ascii")
        observed_conf: Path | None = None
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                with self.mod.ephemeral_rclone_config(config_b64=cfg_b64, temp_root=tmp) as conf:
                    observed_conf = conf
                    self.assertTrue(conf.is_file())
                    mode = stat.S_IMODE(conf.stat().st_mode)
                    self.assertEqual(mode, 0o600)
                    raise RuntimeError("simulated failure")
            assert observed_conf is not None
            self.assertFalse(observed_conf.exists())
            self.assertFalse(observed_conf.parent.exists())

    def test_multiline_wrapped_base64_decodes_and_invalid_chars_fail_closed(self) -> None:
        raw_cfg = (
            b"[gdrive]\ntype = drive\nscope = drive\n"
            b"token = {\"access_token\":\"demo_wrapped_token_payload_1234567890\"}\n"
        )
        encoded = base64.b64encode(raw_cfg).decode("ascii")
        # Wrap at 76 chars like standard GNU `base64 ~/.config/rclone/rclone.conf` + CRLF whitespace
        wrapped_b64 = "\n".join(encoded[i : i + 76] for i in range(0, len(encoded), 76)) + "\r\n"
        self.assertIn("\n", wrapped_b64.strip())

        with tempfile.TemporaryDirectory() as tmp:
            with self.mod.ephemeral_rclone_config(config_b64=wrapped_b64, temp_root=tmp) as conf:
                self.assertEqual(conf.read_bytes(), raw_cfg)

            # Also verify fetch_drive_file succeeds with wrapped base64
            def fake_runner(cmd, **kwargs):
                if cmd[1] == "backend" and cmd[2] == "copyid":
                    Path(cmd[7]).write_bytes(b'{"spec_id":"wrapped_ok"}')
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                raise AssertionError(f"Unexpected cmd: {cmd}")

            dest = Path(tmp) / "wrapped_spec.json"
            res = self.mod.fetch_drive_file(
                dest_path=dest,
                file_id="file_wrapped_001",
                config_b64=wrapped_b64,
                runner=fake_runner,
                temp_root=tmp,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(dest.read_bytes(), b'{"spec_id":"wrapped_ok"}')

            # Invalid non-base64 characters or whitespace-only payload must still fail closed
            for bad_b64 in ("   \n\t  ", "!!!not_valid_base64!!!", encoded[:10] + "@@@" + encoded[10:]):
                with self.assertRaises(ValueError, msg=f"Expected rejection for bad_b64={bad_b64!r}"):
                    with self.mod.ephemeral_rclone_config(config_b64=bad_b64, temp_root=tmp):
                        pass

    def test_verified_upload_succeeds_and_rejects_size_mismatch(self) -> None:
        cfg_b64 = base64.b64encode(b"[gdrive]\ntype = drive\n").decode("ascii")
        with tempfile.TemporaryDirectory() as tmp:
            local_file = Path(tmp) / "demo_FINAL_EN.mp4"
            local_file.write_bytes(b"0123456789ABCDEF")  # 16 bytes

            def ok_runner(cmd, **kwargs):
                if cmd[1] == "copyto":
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                if cmd[1] == "lsjson":
                    return subprocess.CompletedProcess(
                        cmd,
                        0,
                        stdout=json.dumps([
                            {"ID": "up_file_001", "Name": "demo_FINAL_EN.mp4", "IsDir": False, "Size": 16, "ModTime": "2026-12-09T10:00:00Z"}
                        ]),
                        stderr="",
                    )
                raise AssertionError(f"Unexpected cmd: {cmd}")

            res = self.mod.upload_drive_file(
                local_path=local_file,
                folder_id="folder_final_demo",
                config_b64=cfg_b64,
                runner=ok_runner,
                temp_root=tmp,
            )
            self.assertTrue(res["verified"])
            self.assertEqual(res["bytes"], 16)
            self.assertEqual(res["file_id"], "up_file_001")

            def bad_size_runner(cmd, **kwargs):
                if cmd[1] == "copyto":
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                if cmd[1] == "lsjson":
                    return subprocess.CompletedProcess(
                        cmd,
                        0,
                        stdout=json.dumps([
                            {"ID": "up_file_002", "Name": "demo_FINAL_EN.mp4", "IsDir": False, "Size": 12, "ModTime": "2026-12-09T10:00:00Z"}
                        ]),
                        stderr="",
                    )
                raise AssertionError(f"Unexpected cmd: {cmd}")

            with self.assertRaises(RuntimeError):
                self.mod.upload_drive_file(
                    local_path=local_file,
                    folder_id="folder_final_demo",
                    config_b64=cfg_b64,
                    runner=bad_size_runner,
                    temp_root=tmp,
                )


class TestTTSSynthAndLivePost(unittest.TestCase):
    def setUp(self) -> None:
        self.tts_mod = _load_module("post/tts_synth.py", "tts_synth_mod")
        self.post_mod = _load_module("post/render_hud_sub_tts.py", "render_hud_sub_tts_live_mod")

    def test_zero_gtts_fail_closed_guard(self) -> None:
        for bad in ("gtts", "gTTS", "GTTS", "google-tts", "google_tts", "g-tts"):
            with self.assertRaises(ValueError, msg=f"Expected 0% gTTS rejection for {bad!r}"):
                self.tts_mod.assert_not_gtts(bad)

        spec = _sample_map_light_spec()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                self.tts_mod.synthesize_bilingual_track(
                    spec, lang="en", out_dir=Path(tmp), engine="gTTS"
                )
            bad_spec = json.loads(json.dumps(spec))
            bad_spec["render_config"]["tts_engine"] = "gtts"
            with self.assertRaises(ValueError):
                self.tts_mod.synthesize_bilingual_track(
                    bad_spec, lang="vi", out_dir=Path(tmp), engine="edge-tts"
                )
            with self.assertRaises(ValueError):
                self.post_mod.build_post_plan(spec, None, "en", tts_engine="gTTS")

    def test_word_boundary_ms_to_active_word_ass_formatting(self) -> None:
        spec = _sample_map_light_spec()
        boundaries = [
            {"word": "Cách", "start_ms": 0.0, "duration_ms": 220.0, "end_ms": 220.0},
            # 120ms inter-word pause (>=20ms) tests lead_gap karaoke timing without double spaces
            {"word": "gần", "start_ms": 340.0, "duration_ms": 210.0, "end_ms": 550.0},
            {"word": "4", "start_ms": 600.0, "duration_ms": 250.0, "end_ms": 850.0, "highlight": True},
            {"word": "km", "start_ms": 850.0, "duration_ms": 300.0, "end_ms": 1150.0},
        ]
        ass_text = self.tts_mod.build_active_word_ass_from_boundaries(
            boundaries, spec=spec, lang="vi", canvas_width=1080, canvas_height=1920
        )
        self.assertIn("Style: ActiveWord,Be Vietnam Pro,62", ass_text)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:01.15,ActiveWord", ass_text)
        self.assertIn("{\\kf22}Cách {\\k12}{\\kf21}gần", ass_text)
        self.assertIn("{\\k5}{\\kf25\\c&H001673F9&}4{\\c&H0000D4FF&}", ass_text)
        dialogue_lines = [ln for ln in ass_text.splitlines() if ln.startswith("Dialogue:")]
        self.assertTrue(dialogue_lines)
        for line in dialogue_lines:
            self.assertNotIn("  ", line, f"Double-space artifact detected in ASS line: {line!r}")

        # Reject '~' tilde in Vietnamese word boundary
        with self.assertRaises(ValueError):
            self.tts_mod.build_active_word_ass_from_boundaries(
                [{"word": "~4", "start_ms": 0.0, "duration_ms": 200.0, "end_ms": 200.0}],
                spec=spec,
                lang="vi",
            )

    def test_prerecorded_wav_hook_generates_boundaries_and_ass(self) -> None:
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg binary required")
        spec = _sample_map_light_spec()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ext_wav = _write_sine_wav(tmp_dir / "external.wav", duration_sec=2.0)
            res = self.tts_mod.synthesize_bilingual_track(
                spec,
                lang="en",
                out_dir=tmp_dir / "out_en",
                engine="prerecorded_wav",
                external_wav=ext_wav,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["gtts_blocked"])
            self.assertGreater(res["word_count"], 0)
            self.assertTrue(Path(res["wav_path"]).is_file())
            self.assertIn("Be Vietnam Pro", Path(res["ass_path"]).read_text(encoding="utf-8"))

    def test_live_ffmpeg_en_vn_post_smoke_two_pass_loudnorm_ass_watermark(self) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg and ffprobe required for live smoke test")

        spec = _sample_map_light_spec()
        script = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            spec_path = tmp_dir / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            clean_mp4 = tmp_dir / "smoke_diomede_21h_clean_master_0pct_text.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=0x0A1628:s=1080x1920:d=2:r=30",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(clean_mp4),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            en_wm = _write_rgba_png(tmp_dir / "watermark_zeromeridian_en_transparent.png", 377, 100)
            vn_wm = _write_rgba_png(tmp_dir / "watermark_kinhtuyenso0_vn_transparent.png", 417, 100)
            en_wav = _write_sine_wav(tmp_dir / "voice_en.wav", duration_sec=2.0, freq_hz=440.0)
            vn_wav = _write_sine_wav(tmp_dir / "voice_vi.wav", duration_sec=2.0, freq_hz=520.0)

            for lang, wm_flag, wm_path, wav_path, out_name in (
                ("en", "--watermark-en", en_wm, en_wav, "smoke_diomede_21h_FINAL_EN.mp4"),
                ("vi", "--watermark-vn", vn_wm, vn_wav, "smoke_diomede_21h_FINAL_VN.mp4"),
            ):
                out_dir = tmp_dir / f"live_{lang}"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(script),
                        "--spec",
                        str(spec_path),
                        "--lang",
                        lang,
                        "--tts-engine",
                        "prerecorded_wav",
                        "--external-wav",
                        str(wav_path),
                        "--clean-master",
                        str(clean_mp4),
                        "--output-name",
                        out_name,
                        "--out-dir",
                        str(out_dir),
                        wm_flag,
                        str(wm_path),
                        "--watermark-x",
                        "48",
                        "--watermark-y",
                        "110",
                        "--watermark-width",
                        "270",
                        "--watermark-opacity",
                        "0.80",
                        "--require-watermark",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"{lang} live smoke failed: {proc.stderr}\n{proc.stdout}")
                report = json.loads(proc.stdout)
                self.assertTrue(report["ok"])
                self.assertFalse(report["dry_run"])

                final_mp4 = out_dir / out_name
                self.assertTrue(final_mp4.is_file() and final_mp4.stat().st_size > 0)

                ver = report["live_post"]["verification"]
                self.assertEqual(ver["video"]["codec_name"], "h264")
                self.assertEqual(ver["video"]["pix_fmt"], "yuv420p")
                self.assertEqual(ver["video"]["width"], 1080)
                self.assertEqual(ver["video"]["height"], 1920)
                self.assertEqual(ver["audio"]["codec_name"], "aac")
                self.assertGreater(ver["duration_sec"], 1.5)
                self.assertIn("measured_I=", report["live_post"]["loudnorm_pass2_filter"])
                self.assertIn("measured_LRA=", report["live_post"]["loudnorm_pass2_filter"])
                self.assertIn("measured_TP=", report["live_post"]["loudnorm_pass2_filter"])
                self.assertIn("measured_thresh=", report["live_post"]["loudnorm_pass2_filter"])
                self.assertIsNotNone(ver["measured_lufs"])
                # Short 2s test tone with loudnorm linear=true lands tightly around -14.1 LUFS
                self.assertAlmostEqual(float(ver["measured_lufs"]), -14.1, delta=2.0)

    def test_live_ffmpeg_post_pads_short_video_when_tts_audio_is_longer(self) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg and ffprobe required for live tpad smoke test")

        spec = _sample_map_light_spec()
        script = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            spec_path = tmp_dir / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            # Clean Master is shorter (1.2s) than external TTS WAV (2.4s)
            short_clean_mp4 = tmp_dir / "short_clean_1_2s.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=0x0A1628:s=1080x1920:d=1.2:r=30",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(short_clean_mp4),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            long_wav = _write_sine_wav(tmp_dir / "long_voice_2_4s.wav", duration_sec=2.4, freq_hz=480.0)
            out_dir = tmp_dir / "padded_en"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--spec",
                    str(spec_path),
                    "--lang",
                    "en",
                    "--tts-engine",
                    "prerecorded_wav",
                    "--external-wav",
                    str(long_wav),
                    "--clean-master",
                    str(short_clean_mp4),
                    "--output-name",
                    "padded_FINAL_EN.mp4",
                    "--out-dir",
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"tpad smoke failed: {proc.stderr}\n{proc.stdout}")
            report = json.loads(proc.stdout)
            live_post = report["live_post"]
            self.assertGreater(float(live_post["video_padded_sec"]), 1.0)
            self.assertGreaterEqual(float(live_post["verification"]["duration_sec"]), 2.3)


class TestMapLightLiveRenderer(unittest.TestCase):
    def setUp(self) -> None:
        self.live_mod = _load_module("stages/render_map_light_live.py", "render_map_light_live_mod")
        self.stages_mod = _load_module("stages/build_stages.py", "build_stages_live_mod")

    def test_guardrails_palette_and_blender_command_builder(self) -> None:
        spec = _sample_map_light_spec()
        plan = self.live_mod.parse_director_scene_plan(spec)
        self.assertEqual(plan["engine_mode"], "MAP_LIGHT")
        self.assertEqual(plan["engine"], "BLENDER_WORKBENCH")
        self.assertLessEqual(plan["mesh_budget"]["estimated_triangles"], 20_000)
        self.assertEqual(plan["palette"]["ocean_deep"], "#0A1628")
        self.assertEqual(plan["palette"]["terrain_ridge"], "#CBD5E1")
        self.assertEqual(plan["palette"]["primary_flow"], "#06B6D4")
        self.assertEqual(plan["palette"]["secondary_emphasis"], "#F97316")
        self.assertTrue(plan["clean_master_zero_text"])
        self.assertTrue(plan["clean_master_zero_watermark"])
        self.assertGreaterEqual(len(plan["camera_keyframes"]), 2)

        # Reject EEVEE CPU, >20k tris, human rigs, baked 3D text, watermarks in Clean Master
        for bad_eng in ("EEVEE", "BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            with self.assertRaises(ValueError):
                self.live_mod.validate_live_render_guardrails(spec, engine_override=bad_eng)

        with self.assertRaises(ValueError):
            self.live_mod.validate_live_render_guardrails(spec, max_triangles_override=20001)

        with self.assertRaises(ValueError):
            self.live_mod.validate_live_render_guardrails(spec, allow_baked_3d_text=True)

        with self.assertRaises(ValueError):
            self.live_mod.validate_live_render_guardrails(spec, allow_watermark_in_clean=True)

        rig_spec = json.loads(json.dumps(spec))
        rig_spec["render_config"]["human_character_rigs_enabled"] = True
        with self.assertRaises(ValueError):
            self.live_mod.validate_live_render_guardrails(rig_spec)

        # Workbench command uses xvfb-run -a and LIBGL_ALWAYS_SOFTWARE=1
        wb_cmd, wb_env = self.live_mod.build_blender_command(
            blender_bin="/opt/blender",
            script_path=Path("stages/render_map_light_live.py"),
            engine="BLENDER_WORKBENCH",
            script_args=["--mode", "preview"],
            use_xvfb=True,
        )
        self.assertEqual(wb_cmd[:2], ["xvfb-run", "-a"])
        self.assertEqual(wb_env.get("LIBGL_ALWAYS_SOFTWARE"), "1")

        # Cycles CPU command runs directly without xvfb
        cy_cmd, _cy_env = self.live_mod.build_blender_command(
            blender_bin="/opt/blender",
            script_path=Path("stages/render_map_light_live.py"),
            engine="BLENDER_CYCLES_CPU_DENOISE",
            script_args=["--mode", "chunk"],
            use_xvfb=False,
        )
        self.assertEqual(cy_cmd[:3], ["/opt/blender", "-b", "--factory-startup"])

        # Mock build_stages.launch_live_map_light_render hook
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            spec_file = tmp_dir / "spec.json"
            spec_file.write_text(json.dumps(spec), encoding="utf-8")
            manifest = self.stages_mod.build_stage_manifest(
                stage="map_to_3d_geo",
                engine="BLENDER_WORKBENCH",
                engine_mode="MAP_LIGHT",
                max_triangles=16000,
                spec_id=spec["spec_id"],
            )
            called: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                called.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0, stdout='{"ok":true}', stderr="")

            res = self.stages_mod.launch_live_map_light_render(
                spec_path=spec_file,
                manifest=manifest,
                mode="preview",
                out_dir=tmp_dir,
                blender_bin="/opt/blender",
                runner=fake_run,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(len(called), 1)
            self.assertIn("--mode", called[0])
            self.assertIn("preview", called[0])

    def test_live_ffmpeg_chunk_stitch_and_contact_sheet_stitch(self) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg and ffprobe required")
        spec = _sample_map_light_spec()
        plan = self.live_mod.parse_director_scene_plan(spec)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            chunks = []
            anchor_files = []
            for idx, col in enumerate(("0x0A1628", "0x13294B")):
                c_path = tmp_dir / f"chunk_{idx:02d}.mp4"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={col}:s=1080x1920:d=0.5:r=30",
                        "-an",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        str(c_path),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                chunks.append(c_path)
                a_path = tmp_dir / f"anchors_{idx:02d}.json"
                anchors_doc = self.stages_mod.build_sample_projected_anchors(
                    stage="map_to_3d_geo", spec_id=spec["spec_id"]
                )
                anchors_doc["anchors"][0]["keyframes"][0]["frame"] = idx * 15
                a_path.write_text(json.dumps(anchors_doc), encoding="utf-8")
                anchor_files.append(a_path)

            out_clean = tmp_dir / "smoke_diomede_21h_clean_master_0pct_text.mp4"
            out_anchors = tmp_dir / "smoke_diomede_21h_projected_anchors.json"
            stitch_res = self.live_mod.stitch_clean_master_chunks(
                chunk_videos=chunks,
                out_mp4=out_clean,
                expected_width=1080,
                expected_height=1920,
                fps=30,
                chunk_anchor_files=anchor_files,
                out_anchors=out_anchors,
            )
            self.assertTrue(stitch_res["ok"])
            self.assertTrue(stitch_res["clean_master_zero_audio"])
            self.assertEqual(stitch_res["probe"]["audio_stream_count"], 0)
            self.assertEqual(stitch_res["probe"]["pix_fmt"], "yuv420p")
            merged_anchors = json.loads(out_anchors.read_text(encoding="utf-8"))
            self.assertEqual(len(merged_anchors["anchors"][0]["keyframes"]), 2)

            # Contact sheet stitch from 6 360p PNG tiles
            tile_paths = [
                _write_rgba_png(tmp_dir / f"tile_{i:02d}.png", 360, 640) for i in range(6)
            ]
            sheet_png = tmp_dir / "contact_sheet_360p.png"
            sheet_json = tmp_dir / "contact_sheet_manifest.json"
            meta = self.live_mod.stitch_contact_sheet_from_frames(
                frame_paths=tile_paths,
                frame_indices=[0, 12, 24, 36, 48, 59],
                scene_plan=plan,
                out_png=sheet_png,
                out_manifest=sheet_json,
            )
            self.assertTrue(sheet_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(meta["frame_count"], 6)
            self.assertEqual(meta["resolution"], "360p")


class TestWorkflowsAndReadmeLiveContract(unittest.TestCase):
    def test_all_three_workflows_live_drive_inputs_and_cleanup(self) -> None:
        wf_dir = BLUEPRINT_ROOT / ".github" / "workflows"
        forbidden_run_exprs = ("${{ inputs.", "${{ needs.", "${{ matrix.")

        for wf_name in ("01_preview_qa.yml", "02_render_3d_matrix.yml", "03_post_hud_tts.yml"):
            raw = (wf_dir / wf_name).read_text(encoding="utf-8")
            parsed = yaml.safe_load(raw)
            triggers = parsed.get("on", parsed.get(True))
            self.assertEqual(list(triggers.keys()), ["workflow_dispatch"])
            inputs = triggers["workflow_dispatch"]["inputs"]
            self.assertIn("spec_filename", inputs, f"{wf_name} missing spec_filename")
            self.assertEqual(inputs["spec_filename"]["default"], "poc_geo_diomede_21h.json")
            self.assertIn("spec_file_id", inputs, f"{wf_name} missing spec_file_id")
            self.assertIn("dry_run", inputs, f"{wf_name} missing dry_run")
            self.assertIn("cloud/drive_sync.py", raw)
            self.assertIn("if: always()", raw)

            # Fix 3: ZERO ${{ inputs.*, ${{ needs.*, ${{ matrix.* inside ANY step run: block
            for job_name, job_cfg in (parsed.get("jobs") or {}).items():
                for step in job_cfg.get("steps") or []:
                    run_script = step.get("run")
                    if not isinstance(run_script, str):
                        continue
                    for expr in forbidden_run_exprs:
                        self.assertNotIn(
                            expr,
                            run_script,
                            f"Untrusted interpolation '{expr}' in {wf_name} job={job_name} step={step.get('name')!r}",
                        )
                    # Verify every shell script parses cleanly with bash -n
                    chk = subprocess.run(
                        ["bash", "-n"],
                        input=run_script,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(
                        chk.returncode,
                        0,
                        f"bash -n syntax error in {wf_name} step={step.get('name')!r}: {chk.stderr}",
                    )

            # Fix 3: RESOLVED_SPEC_ID validation precedes GITHUB_ENV / GITHUB_OUTPUT writes
            self.assertIn("Unsafe RESOLVED_SPEC_ID", raw, f"{wf_name} missing RESOLVED_SPEC_ID validation")
            self.assertIn("^[A-Za-z0-9._-]+$", raw)
            self.assertIn("^[A-Za-z0-9._/-]+$", raw)

        readme = (BLUEPRINT_ROOT / "README.md").read_text(encoding="utf-8")
        for env_name in (
            "RCLONE_CONFIG_B64",
            "RCLONE_REMOTE_NAME",
            "DRIVE_WORK_SPECS_FOLDER_ID",
            "DRIVE_TEMPLATES_3D_FOLDER_ID",
            "DRIVE_RENDERS_CLEAN_FOLDER_ID",
            "DRIVE_PRODUCTS_FINAL_FOLDER_ID",
        ):
            self.assertIn(env_name, readme, f"README missing secret/var documentation: {env_name}")

    def test_workflows_01_and_02_fail_fast_on_threejs_headless_live_mode(self) -> None:
        wf_dir = BLUEPRINT_ROOT / ".github" / "workflows"
        for wf_name, job_key, step_prefix in (
            ("01_preview_qa.yml", "preview-qa", "Enforce MAP_LIGHT engine"),
            ("02_render_3d_matrix.yml", "plan-chunks", "Validate engine invariants"),
        ):
            parsed = yaml.safe_load((wf_dir / wf_name).read_text(encoding="utf-8"))
            steps = parsed["jobs"][job_key]["steps"]
            step = next(s for s in steps if s.get("name", "").startswith(step_prefix))
            self.assertIn("DRY_RUN", step.get("env") or {}, f"{wf_name} policy step missing DRY_RUN env")
            self.assertIn("THREEJS_HEADLESS", step["run"])

            # Execute actual policy step with DRY_RUN=false & THREEJS_HEADLESS -> must fail fast
            env = {
                **os.environ,
                "INPUT_SPEC_ID": "poc_geo_diomede_21h",
                "INPUT_ENGINE_MODE": "MAP_LIGHT",
                "INPUT_ENGINE": "THREEJS_HEADLESS",
                "INPUT_STAGE": "map_to_3d_geo",
                "INPUT_MAX_TRIS": "20000",
                "INPUT_FRAMES": "9",
                "INPUT_RES": "360p",
                "INPUT_STORAGE": "0pct_vps_cloud_only",
                "INPUT_CHUNKS": "4",
                "SPEC_FILENAME": "poc_geo_diomede_21h.json",
                "SPEC_FILE_ID": "",
                "SPEC_PATH": "",
                "DRY_RUN": "false",
            }
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", step["run"]],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0, f"{wf_name} must reject THREEJS_HEADLESS in live mode")
            self.assertIn("BLENDER_WORKBENCH", proc.stderr + proc.stdout)

            # Confirm dry_run=true with THREEJS_HEADLESS still succeeds
            env["DRY_RUN"] = "true"
            ok_proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", step["run"]],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr + ok_proc.stdout)

    def test_workflow_03_dry_run_with_empty_spec_path_synthesizes_spec_cleanly(self) -> None:
        wf_path = BLUEPRINT_ROOT / ".github" / "workflows" / "03_post_hud_tts.yml"
        parsed = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
        steps = parsed["jobs"]["post-hud-tts"]["steps"]
        build_step = next(
            s for s in steps if s.get("name", "").startswith("Build bilingual FINAL_EN.mp4")
        )

        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "bp"
            shutil.copytree(BLUEPRINT_ROOT / "post", work_dir / "post")
            shutil.copytree(BLUEPRINT_ROOT / "stages", work_dir / "stages")
            gh_env = Path(tmp) / "github_env.txt"
            gh_env.write_text("", encoding="utf-8")

            env = {
                **os.environ,
                "GITHUB_ENV": str(gh_env),
                "SPEC_ID": "poc_geo_diomede_21h",
                "SPEC_PATH": "",
                "CLEAN_MASTER_PATH": "out/clean_master_0pct_text.mp4",
                "ANCHORS_PATH": "out/projected_anchors.json",
                "STAGE_NAME": "map_to_3d_geo",
                "DRY_RUN": "true",
                "TTS_ENGINE": "edge-tts",
                "TARGET_LUFS": "-14.1",
                "ENABLE_WATERMARK": "false",
                "WATERMARK_EN_FILENAME": "watermark_zeromeridian_en_transparent.png",
                "WATERMARK_VN_FILENAME": "watermark_kinhtuyenso0_vn_transparent.png",
                "WATERMARK_X": "48",
                "WATERMARK_Y": "110",
                "WATERMARK_WIDTH": "270",
                "WATERMARK_OPACITY": "0.80",
            }
            proc = subprocess.run(
                ["bash", "-c", build_step["run"]],
                cwd=work_dir,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"03 dry-run failed:\n{proc.stderr}\n{proc.stdout}")
            self.assertTrue((work_dir / "out" / "post" / "dry_run_spec.json").is_file())
            self.assertTrue((work_dir / "out" / "post" / "en" / "post_plan_en.json").is_file())
            self.assertTrue((work_dir / "out" / "post" / "vi" / "post_plan_vi.json").is_file())
            self.assertIn("EFFECTIVE_SPEC_PATH=out/post/dry_run_spec.json", gh_env.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
