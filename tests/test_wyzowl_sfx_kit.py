"""Comprehensive offline unit tests for pinned CC0-1.0 `wyzowl/sfx-kit` v1.0.0 integration.

Runs 100% offline using synthetic `sounds.json` and dummy PCM `.wav` files created inside
temporary directories (`0` real `.wav` committed to git, `0` network calls).
Works both from repository root (`python3 -m unittest discover -v`) and standalone inside
`engine_blueprint/` (`cd engine_blueprint && python3 -m unittest discover -v`).
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import math
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.error
import wave
from pathlib import Path
from unittest import mock

import yaml

BLUEPRINT_ROOT = Path(__file__).resolve().parent.parent
if __package__ and __package__.startswith("engine_blueprint."):
    from engine_blueprint.engine_b.kit.anim import plan_engine_b_sfx_audio
    from engine_blueprint.engine_b.spec_validator import validate_engine_b_spec
    from engine_blueprint.engine_c_doc.audio_sfx import (
        build_autoduck_lufs_filter,
        plan_engine_c_sfx_kit_cues,
    )
    from engine_blueprint.engine_c_doc.build_doc_html import compile_doc_project
    from engine_blueprint.engine_c_doc.spec_validator import validate_doc_storyboard
    from engine_blueprint.sfx_kit import (
        SFX_KIT_COMMIT,
        SFX_KIT_HF_MIRROR,
        SFX_KIT_LICENSE,
        SFX_KIT_REPO,
        SFX_KIT_SOUNDS_JSON_SHA256,
        SFX_KIT_TARBALL_SHA256,
        SFX_KIT_TARBALL_URL,
        SFX_KIT_VERSION,
        SfxKitCatalog,
        SfxKitError,
        SfxKitIntegrityError,
        SfxKitSecurityError,
        build_sfx_kit_mix_graph,
        ensure_sfx_kit,
        extract_verified_tarball,
        plan_sfx_cue,
        resolve_safe_kit_path,
        sha256_file,
    )
else:
    if str(BLUEPRINT_ROOT) not in sys.path:
        sys.path.append(str(BLUEPRINT_ROOT))
    from engine_b.kit.anim import plan_engine_b_sfx_audio  # noqa: E402
    from engine_b.spec_validator import validate_engine_b_spec  # noqa: E402
    from engine_c_doc.audio_sfx import (  # noqa: E402
        build_autoduck_lufs_filter,
        plan_engine_c_sfx_kit_cues,
    )
    from engine_c_doc.build_doc_html import compile_doc_project  # noqa: E402
    from engine_c_doc.spec_validator import validate_doc_storyboard  # noqa: E402
    from sfx_kit import (  # noqa: E402
        SFX_KIT_COMMIT,
        SFX_KIT_HF_MIRROR,
        SFX_KIT_LICENSE,
        SFX_KIT_REPO,
        SFX_KIT_SOUNDS_JSON_SHA256,
        SFX_KIT_TARBALL_SHA256,
        SFX_KIT_TARBALL_URL,
        SFX_KIT_VERSION,
        SfxKitCatalog,
        SfxKitError,
        SfxKitIntegrityError,
        SfxKitSecurityError,
        build_sfx_kit_mix_graph,
        ensure_sfx_kit,
        extract_verified_tarball,
        plan_sfx_cue,
        resolve_safe_kit_path,
        sha256_file,
    )


def _load_post_module():
    mod_path = BLUEPRINT_ROOT / "post" / "render_hud_sub_tts.py"
    spec = importlib.util.spec_from_file_location("render_hud_sub_tts_sfx_test", mod_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_dummy_wav(
    path: Path,
    *,
    duration_sec: float = 0.4,
    sample_rate: int = 48000,
    freq_hz: float = 440.0,
    channels: int = 2,
) -> str:
    """Write a small synthetic 16-bit PCM WAV file and return its SHA-256 digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    nframes = int(round(duration_sec * sample_rate))
    samples: list[int] = []
    for i in range(nframes):
        val = int(round(12000 * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate))))
        for _ in range(channels):
            samples.append(val)
    raw_frames = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(raw_frames)
    return sha256_file(path)


def _build_synthetic_kit(root: Path) -> tuple[Path, str, dict[str, str]]:
    """Create a synthetic wyzowl/sfx-kit directory tree inside `root` with verified SHA-256s."""
    root.mkdir(parents=True, exist_ok=True)
    wav1 = root / "sounds" / "whooshes" / "whoosh-fast-hard.wav"
    wav2 = root / "sounds" / "pops" / "pop-soft.wav"
    wav3 = root / "sounds" / "chimes" / "chime-c-major.wav"

    sha1 = _write_dummy_wav(wav1, duration_sec=0.35, freq_hz=320.0)
    sha2 = _write_dummy_wav(wav2, duration_sec=0.25, freq_hz=660.0)
    sha3 = _write_dummy_wav(wav3, duration_sec=0.50, freq_hz=523.25)

    manifest = {
        "name": "SFX Kit",
        "version": SFX_KIT_VERSION,
        "license": SFX_KIT_LICENSE,
        "format": {"container": "wav", "encoding": "pcm_s24le", "sample_rate": 48000, "bit_depth": 24},
        "sounds": [
            {
                "id": "whoosh-fast-hard",
                "name": "Whoosh, fast and hard",
                "category": "whooshes",
                "file": "sounds/whooshes/whoosh-fast-hard.wav",
                "tags": ["whoosh", "transition", "quick"],
                "avoid_for": [
                    "Calm or corporate pieces",
                    "On top of speech: use a softer one",
                ],
                "duration": 0.35,
                "channels": 2,
                "sync": {"at": 0.092, "meets": "move-peak"},
                "under_voiceover_db": -6,
                "adapt": {"rate": [0.85, 1.2]},
                "sha256": sha1,
            },
            {
                "id": "pop-soft",
                "name": "Pop, soft",
                "category": "pops",
                "file": "sounds/pops/pop-soft.wav",
                "tags": ["pop", "ui", "callout"],
                "avoid_for": ["Heavy impacts"],
                "duration": 0.25,
                "channels": 2,
                "sync": {"at": 0.200, "meets": "instant"},
                "under_voiceover_db": -3,
                "adapt": {"rate": [0.9, 1.15]},
                "sha256": sha2,
            },
            {
                "id": "chime-c-major",
                "name": "Chime, C major",
                "category": "chimes",
                "file": "sounds/chimes/chime-c-major.wav",
                "tags": ["chime", "reveal", "tuned"],
                "avoid_for": ["Dissonant dark beds"],
                "duration": 0.50,
                "channels": 2,
                "sync": {"at": 0.050, "meets": "instant"},
                "under_voiceover_db": -4,
                "adapt": {"rate": [1, 1]},
                "sha256": sha3,
            },
        ],
    }
    manifest_path = root / "sounds.json"
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    return root, manifest_sha, {
        "whoosh-fast-hard": sha1,
        "pop-soft": sha2,
        "chime-c-major": sha3,
    }


def _pack_tarball(src_dir: Path, tarball_path: Path, prefix: str = "sfx-kit-test") -> str:
    """Create a .tar.gz archive with a single top-level prefix and return its SHA-256."""
    with tarfile.open(tarball_path, "w:gz") as tf:
        for p in sorted(src_dir.rglob("*")):
            rel = p.relative_to(src_dir).as_posix()
            tf.add(p, arcname=f"{prefix}/{rel}")
    return sha256_file(tarball_path)


class TestWyzowlSfxKit(unittest.TestCase):
    def test_pinned_constants_exact_match(self) -> None:
        self.assertEqual(SFX_KIT_REPO, "wyzowl/sfx-kit")
        self.assertEqual(SFX_KIT_VERSION, "1.0.0")
        self.assertEqual(SFX_KIT_COMMIT, "92780e7ab0cdfb557497a988089c47f46e8c7412")
        self.assertEqual(SFX_KIT_LICENSE, "CC0-1.0")
        self.assertEqual(
            SFX_KIT_TARBALL_URL,
            "https://github.com/wyzowl/sfx-kit/archive/92780e7ab0cdfb557497a988089c47f46e8c7412.tar.gz",
        )
        self.assertEqual(
            SFX_KIT_TARBALL_SHA256,
            "b8e5d7c65b72fc25d84b38a1f9df53f87eb59fb66f2583fbd4af6fa200776054",
        )
        self.assertEqual(
            SFX_KIT_SOUNDS_JSON_SHA256,
            "67f4debfc7077d15391a896bac71a5d12c5c596dc194564e6054a844a98c9726",
        )
        self.assertEqual(SFX_KIT_HF_MIRROR, "https://huggingface.co/datasets/wyzowl/sfx-kit")

    def test_catalog_lookup_filter_and_sha256_pass_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kit_root, manifest_sha, _ = _build_synthetic_kit(Path(tmp) / "kit")
            catalog = SfxKitCatalog.from_dir(
                kit_root,
                verify_manifest_sha256=True,
                expected_manifest_sha256=manifest_sha,
            )
            self.assertEqual(catalog.sound_count, 3)
            self.assertEqual(catalog.list_categories(), ["chimes", "pops", "whooshes"])

            # Lookup & category/tag filtering
            s_whoosh = catalog.get("whoosh-fast-hard")
            self.assertEqual(s_whoosh["category"], "whooshes")
            self.assertEqual([s["id"] for s in catalog.find(category="pops")], ["pop-soft"])
            self.assertEqual(
                [s["id"] for s in catalog.find(tags=["transition", "quick"], match_all_tags=True)],
                ["whoosh-fast-hard"],
            )
            self.assertEqual(
                [s["id"] for s in catalog.find(tags=["ui", "tuned"], match_all_tags=False)],
                ["chime-c-major", "pop-soft"],
            )
            with self.assertRaises(SfxKitError):
                catalog.get("nonexistent-sound")

            # SHA-256 verification passes on intact WAV
            wav_path = catalog.resolve_wav_path("pop-soft", verify_sha256=True)
            self.assertTrue(wav_path.is_file())
            self.assertEqual(catalog.verify_wavs()["verified_count"], 3)

            # Fail closed on tampered WAV bytes
            wav_path.write_bytes(wav_path.read_bytes() + b"\x00")
            with self.assertRaises(SfxKitIntegrityError):
                catalog.resolve_wav_path("pop-soft", verify_sha256=True)

            # Fail closed on wrong sounds.json SHA-256
            with self.assertRaises(SfxKitIntegrityError):
                SfxKitCatalog.from_dir(
                    kit_root,
                    verify_manifest_sha256=True,
                    expected_manifest_sha256="0" * 64,
                )

    def test_path_traversal_and_symlink_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            kit_root, _, _ = _build_synthetic_kit(tmp_dir / "kit")
            outside_wav = tmp_dir / "outside.wav"
            outside_sha = _write_dummy_wav(outside_wav, duration_sec=0.1)

            # Path traversal rejections
            for bad_rel in (
                "../outside.wav",
                "sounds/../../outside.wav",
                "/etc/passwd",
                "sounds\\whooshes\\whoosh-fast-hard.wav",
                "sounds/whooshes/\x00evil.wav",
                "C:/outside.wav",
                "",
            ):
                with self.assertRaises(SfxKitSecurityError, msg=f"Expected rejection for {bad_rel!r}"):
                    resolve_safe_kit_path(kit_root, bad_rel)

            # Symlinked .wav inside kit rejected
            sym_wav = kit_root / "sounds" / "pops" / "symlinked.wav"
            sym_wav.symlink_to(outside_wav)
            with self.assertRaises(SfxKitSecurityError):
                resolve_safe_kit_path(kit_root, "sounds/pops/symlinked.wav")

            # Symlinked parent directory inside kit rejected
            sym_dir = kit_root / "sounds" / "escape_dir"
            sym_dir.symlink_to(tmp_dir)
            with self.assertRaises(SfxKitSecurityError):
                resolve_safe_kit_path(kit_root, "sounds/escape_dir/outside.wav")

            # Manifest referencing traversal path rejected during resolve_wav_path
            sym_wav.unlink()
            sym_dir.unlink()
            manifest = json.loads((kit_root / "sounds.json").read_text(encoding="utf-8"))
            manifest["sounds"].append(
                {
                    "id": "evil-escape",
                    "category": "pops",
                    "file": "../outside.wav",
                    "sync": {"at": 0.0},
                    "under_voiceover_db": -3,
                    "adapt": {"rate": [1, 1]},
                    "sha256": outside_sha,
                }
            )
            (kit_root / "sounds.json").write_text(json.dumps(manifest), encoding="utf-8")
            cat = SfxKitCatalog.from_dir(kit_root, verify_manifest_sha256=False)
            with self.assertRaises(SfxKitSecurityError):
                cat.resolve_wav_path("evil-escape", verify_sha256=True)

            # Symlinked kit_root itself rejected
            link_root = tmp_dir / "kit_symlink"
            link_root.symlink_to(kit_root)
            with self.assertRaises(SfxKitSecurityError):
                SfxKitCatalog.from_dir(link_root, verify_manifest_sha256=False)

    def test_placement_adelay_atrim_rate_scaling_ducking_and_speech_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kit_root, manifest_sha, _ = _build_synthetic_kit(Path(tmp) / "kit")
            catalog = SfxKitCatalog.from_dir(
                kit_root,
                verify_manifest_sha256=True,
                expected_manifest_sha256=manifest_sha,
            )

            # 1. t_start >= 0 -> adelay={ms}:all=1, no atrim, no voiceover ducking
            cue_pos = catalog.plan_cue(
                "whoosh-fast-hard",
                t_event=2.0,
                input_index=2,
                output_pad="[sfx_pos]",
                overlaps_voiceover=False,
            )
            self.assertAlmostEqual(cue_pos.t_start, 1.908, places=6)
            self.assertEqual(cue_pos.adelay_ms, 1908)
            self.assertEqual(cue_pos.trim_start_sec, 0.0)
            self.assertEqual(cue_pos.gain_db, 0.0)
            self.assertFalse(cue_pos.speech_overlap_warning)
            self.assertEqual(cue_pos.warnings, ())
            self.assertEqual(
                cue_pos.filter_chain,
                "[2:a]aresample=48000,adelay=1908:all=1[sfx_pos]",
            )

            # 2. t_start < 0 -> start at t=0, trim -t_start seconds via atrim=start=...,asetpts=PTS-STARTPTS
            cue_neg = catalog.plan_cue(
                "pop-soft",
                t_event=0.05,
                input_index=3,
                output_pad="[sfx_neg]",
                overlaps_voiceover=True,
            )
            self.assertAlmostEqual(cue_neg.t_start, -0.15, places=6)
            self.assertEqual(cue_neg.adelay_ms, 0)
            self.assertAlmostEqual(cue_neg.trim_start_sec, 0.15, places=6)
            self.assertEqual(cue_neg.gain_db, -3.0)
            self.assertFalse(cue_neg.speech_overlap_warning)
            self.assertIn("aresample=48000", cue_neg.filter_chain)
            self.assertIn("atrim=start=0.150000,asetpts=PTS-STARTPTS", cue_neg.filter_chain)
            self.assertIn("volume=-3dB", cue_neg.filter_chain)
            self.assertNotIn("adelay=", cue_neg.filter_chain)

            # 3. Rate scaling within adapt.rate divides sync.at and trim offsets by rate
            cue_scaled = catalog.plan_cue(
                "pop-soft",
                t_event=0.10,
                input_index=4,
                output_pad="[sfx_scaled]",
                rate=1.1,
                trim_end_sec=0.22,
                overlaps_voiceover=False,
            )
            # sync.at / rate = 0.200 / 1.1 = 0.181818... -> t_start = -0.081818... -> trim_start = 0.081818
            # trim_end / rate = 0.22 / 1.1 = 0.200000
            self.assertAlmostEqual(cue_scaled.effective_sync_at, 0.200 / 1.1, places=6)
            self.assertAlmostEqual(cue_scaled.trim_start_sec, 0.081818, places=6)
            self.assertAlmostEqual(cue_scaled.trim_end_sec or 0.0, 0.200000, places=6)
            self.assertIn("asetrate=52800,aresample=48000", cue_scaled.filter_chain)
            self.assertIn("atrim=start=0.081818:end=0.200000,asetpts=PTS-STARTPTS", cue_scaled.filter_chain)

            # 4. Rate outside adapt.rate fails closed (including locked [1, 1] tuned chime)
            with self.assertRaises(SfxKitError):
                catalog.plan_cue("whoosh-fast-hard", t_event=1.0, rate=1.5)
            with self.assertRaises(SfxKitError):
                catalog.plan_cue("whoosh-fast-hard", t_event=1.0, rate=0.5)
            with self.assertRaises(SfxKitError):
                catalog.plan_cue("chime-c-major", t_event=1.0, rate=1.05)

            # 5. overlaps_voiceover=True + avoid_for starting with "On top of speech" emits non-fatal warning
            cue_warn = catalog.plan_cue(
                "whoosh-fast-hard",
                t_event=1.0,
                input_index=5,
                output_pad="[sfx_warn]",
                overlaps_voiceover=True,
            )
            self.assertEqual(cue_warn.gain_db, -6.0)
            self.assertIn("volume=-6dB", cue_warn.filter_chain)
            self.assertTrue(cue_warn.speech_overlap_warning)
            self.assertEqual(len(cue_warn.warnings), 1)
            self.assertIn("On top of speech", cue_warn.warnings[0])

    def test_tarball_extract_verify_cache_hit_and_security_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src_kit, manifest_sha, _ = _build_synthetic_kit(tmp_dir / "src_kit")
            tarball_path = tmp_dir / "wyzowl_kit.tar.gz"
            tarball_sha = _pack_tarball(src_kit, tarball_path, prefix="sfx-kit-test")

            dest_dir = tmp_dir / "cache_kit"
            res = extract_verified_tarball(
                tarball_path,
                dest_dir,
                expected_tarball_sha256=tarball_sha,
                expected_sounds_json_sha256=manifest_sha,
                verify_all_wavs=True,
            )
            self.assertTrue(res["ok"])
            self.assertFalse(res["cache_hit"])
            self.assertEqual(res["sound_count"], 3)
            self.assertEqual(res["verified_wav_count"], 3)
            self.assertTrue((dest_dir / "sounds.json").is_file())

            # Cache hit skips network completely
            hit = ensure_sfx_kit(
                dest_dir,
                expected_tarball_sha256=tarball_sha,
                expected_sounds_json_sha256=manifest_sha,
                verify_all_wavs=True,
            )
            self.assertTrue(hit["ok"])
            self.assertTrue(hit["cache_hit"])
            self.assertEqual(hit["verified_wav_count"], 3)

            # Wrong tarball SHA-256 fails closed
            with self.assertRaises(SfxKitIntegrityError):
                extract_verified_tarball(
                    tarball_path,
                    tmp_dir / "bad_sha_dest",
                    expected_tarball_sha256="f" * 64,
                    expected_sounds_json_sha256=manifest_sha,
                )

            # Malicious tarball containing symlink member fails closed
            evil_tar = tmp_dir / "evil_symlink.tar.gz"
            with tarfile.open(evil_tar, "w:gz") as tf:
                sym_info = tarfile.TarInfo("sfx-kit-test/sounds/evil.wav")
                sym_info.type = tarfile.SYMTYPE
                sym_info.linkname = "/etc/passwd"
                tf.addfile(sym_info)
            evil_sha = sha256_file(evil_tar)
            with self.assertRaises(SfxKitSecurityError):
                extract_verified_tarball(
                    evil_tar,
                    tmp_dir / "evil_dest",
                    expected_tarball_sha256=evil_sha,
                    expected_sounds_json_sha256=None,
                )

            # Malicious tarball containing traversal member fails closed
            trav_tar = tmp_dir / "evil_trav.tar.gz"
            with tarfile.open(trav_tar, "w:gz") as tf:
                data = b"evil"
                info = tarfile.TarInfo("sfx-kit-test/../../escape.txt")
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
            trav_sha = sha256_file(trav_tar)
            with self.assertRaises(SfxKitSecurityError):
                extract_verified_tarball(
                    trav_tar,
                    tmp_dir / "trav_dest",
                    expected_tarball_sha256=trav_sha,
                    expected_sounds_json_sha256=None,
                )

            # Non-HTTPS URL rejected
            with self.assertRaises(SfxKitSecurityError):
                ensure_sfx_kit(
                    tmp_dir / "http_miss",
                    tarball_url="http://example.com/kit.tar.gz",
                )

            # Network failure surfaces HF mirror fallback notice (no live network call)
            with mock.patch(
                "urllib.request.urlopen",
                side_effect=urllib.error.URLError("offline test"),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    ensure_sfx_kit(tmp_dir / "offline_miss")
                self.assertIn(SFX_KIT_HF_MIRROR, str(ctx.exception))
                self.assertIn(SFX_KIT_COMMIT, str(ctx.exception))

    def test_cli_verify_list_and_plan_offline(self) -> None:
        cli = BLUEPRINT_ROOT / "sfx_kit" / "wyzowl_sfx.py"
        with tempfile.TemporaryDirectory() as tmp:
            kit_root, _, _ = _build_synthetic_kit(Path(tmp) / "kit")

            p_verify = subprocess.run(
                [sys.executable, str(cli), "verify", "--cache-dir", str(kit_root), "--verify-all", "--no-manifest-pin", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_verify.returncode, 0, p_verify.stderr or p_verify.stdout)
            v_json = json.loads(p_verify.stdout)
            self.assertTrue(v_json["ok"])
            self.assertEqual(v_json["verified_count"], 3)

            p_list = subprocess.run(
                [sys.executable, str(cli), "list", "--cache-dir", str(kit_root), "--category", "whooshes", "--no-manifest-pin", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_list.returncode, 0, p_list.stderr or p_list.stdout)
            l_json = json.loads(p_list.stdout)
            self.assertEqual(l_json["count"], 1)
            self.assertEqual(l_json["sounds"][0]["id"], "whoosh-fast-hard")

            p_plan = subprocess.run(
                [
                    sys.executable,
                    str(cli),
                    "plan",
                    "--cache-dir",
                    str(kit_root),
                    "--sound-id",
                    "whoosh-fast-hard",
                    "--t-event",
                    "1.5",
                    "--overlaps-voiceover",
                    "--no-manifest-pin",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_plan.returncode, 0, p_plan.stderr or p_plan.stdout)
            pl_json = json.loads(p_plan.stdout)
            self.assertTrue(pl_json["ok"])
            self.assertTrue(pl_json["cue"]["speech_overlap_warning"])
            self.assertEqual(pl_json["cue"]["gain_db"], -6.0)
            self.assertIn("adelay=1408:all=1", pl_json["cue"]["filter_chain"])

    def test_engine_a_post_integration_backward_compat_and_ffmpeg_mix_smoke(self) -> None:
        post_mod = _load_post_module()
        base_spec = {
            "schema_version": "1.0.0",
            "spec_id": "unit_test_sfx_post",
            "storage_policy": "0pct_vps_cloud_only",
            "aspect_ratio": "9:16",
            "acts": [
                {
                    "name": "Hook",
                    "start_sec": 0.0,
                    "end_sec": 8.0,
                    "narration": {
                        "vi": "Đây là bài kiểm thử âm thanh.",
                        "en": "This is an audio test.",
                    },
                    "hud_callouts": [],
                    "subtitles": [],
                }
            ],
        }

        # 1. Backward compatibility when sfx_kit_cues omitted
        plain_plan = post_mod.build_post_plan(base_spec, None, "en")
        self.assertNotIn("sfx_kit", plain_plan)
        self.assertEqual(plain_plan["audio_target_lufs"], -14.1)
        self.assertIn("loudnorm=I=-14.1:TP=-1.5:LRA=7", " ".join(plain_plan["ffmpeg_command"]))

        # 2. With sfx_kit_cues wired (preserving -14.1 LUFS & speech-overlap warning)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            kit_root, _, _ = _build_synthetic_kit(tmp_dir / "kit")
            sfx_spec = json.loads(json.dumps(base_spec))
            sfx_spec["acts"][0]["sfx_kit_cues"] = [
                {
                    "sound_id": "whoosh-fast-hard",
                    "offset_sec": 1.0,
                    "rate": 1.1,
                    "overlaps_voiceover": True,
                },
                {
                    "sound_id": "pop-soft",
                    "offset_sec": 0.05,
                    "overlaps_voiceover": False,
                },
            ]

            plan = post_mod.build_post_plan(
                sfx_spec,
                None,
                "en",
                sfx_kit_dir=kit_root,
                verify_sfx_manifest_sha256=False,
            )
            self.assertTrue(plan["sfx_kit"]["enabled"])
            self.assertEqual(plan["sfx_kit"]["cue_count"], 2)
            self.assertEqual(len(plan["sfx_kit"]["warnings"]), 1)
            cmd_str = " ".join(plan["ffmpeg_command"])
            self.assertIn("loudnorm=I=-14.1:TP=-1.5:LRA=7[aout]", cmd_str)
            self.assertIn("aresample=48000", cmd_str)
            self.assertIn("volume=-6dB", cmd_str)
            self.assertIn("atrim=start=0.150000,asetpts=PTS-STARTPTS", cmd_str)

            # Missing sfx_kit_dir fails closed when cues are present
            with self.assertRaises(ValueError):
                post_mod.build_post_plan(sfx_spec, None, "en")

            # Live FFmpeg mix smoke test (voice + synthetic SFX WAVs -> mix.wav)
            if shutil.which("ffmpeg"):
                voice_wav = tmp_dir / "voice.wav"
                _write_dummy_wav(voice_wav, duration_sec=2.0, sample_rate=24000, channels=1)
                planned, _ = post_mod.plan_post_sfx_kit_cues(
                    post_mod.extract_spec_sfx_kit_cues(sfx_spec),
                    kit_root,
                    start_input_index=1,
                    verify_manifest_sha256=False,
                )
                out_mix = post_mod._mix_voice_bgm_and_sfx_kit(
                    voice_wav,
                    tmp_dir / "mix.wav",
                    planned_sfx_cues=planned,
                )
                self.assertTrue(out_mix.is_file() and out_mix.stat().st_size > 1000)

    def test_engine_b_and_engine_c_integration_and_backward_compat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            kit_root, _, _ = _build_synthetic_kit(tmp_dir / "kit")

            # Engine B: optional sfx_kit validated & planned with -16 LUFS sidechain auto-ducking
            eb_spec = {
                "style": "graph",
                "label": "Throughput",
                "values": [10, 25, 60],
                "labels": ["Q1", "Q2", "Q3"],
                "accent": "#2563EB",
                "sfx_kit": [
                    {"sound_id": "pop-soft", "t_event": 0.05, "overlaps_voiceover": True},
                    {"sound_id": "chime-c-major", "t_event": 2.5, "overlaps_voiceover": False},
                ],
            }
            rep_ok = validate_engine_b_spec(eb_spec)
            self.assertTrue(rep_ok["ok"], rep_ok["errors"])

            eb_bad = dict(eb_spec, sfx_kit=[{"sound_id": "", "t_event": -1}])
            rep_bad = validate_engine_b_spec(eb_bad)
            self.assertFalse(rep_bad["ok"])

            eb_audio = plan_engine_b_sfx_audio(
                eb_spec,
                kit_root,
                has_music_bed=True,
                target_lufs=-16.0,
                verify_manifest_sha256=False,
            )
            self.assertTrue(eb_audio["enabled"])
            self.assertEqual(eb_audio["cue_count"], 2)
            self.assertIn("sidechaincompress=threshold=0.02:ratio=6:attack=25:release=320", eb_audio["filter_complex"])
            self.assertIn("loudnorm=I=-16.0:TP=-1.5:LRA=11[aout]", eb_audio["filter_complex"])
            self.assertIn("atrim=start=0.150000,asetpts=PTS-STARTPTS", eb_audio["filter_complex"])
            self.assertIn("adelay=2450:all=1", eb_audio["filter_complex"])

            # Engine C: backward compatibility without sfx_kit + combined micro-SFX & wyzowl/sfx-kit
            sample_path = BLUEPRINT_ROOT / "engine_c_doc" / "examples" / "sample_doc_storyboard.json"
            doc_spec = json.loads(sample_path.read_text(encoding="utf-8"))
            self.assertNotIn("sfx_kit_count", validate_doc_storyboard(doc_spec))

            doc_spec["chapters"][0]["sfx_kit"] = [
                {
                    "sound_id": "whoosh-fast-hard",
                    "offset_sec": 1.2,
                    "rate": 1.0,
                    "overlaps_voiceover": True,
                }
            ]
            summary = validate_doc_storyboard(doc_spec)
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["sfx_kit_count"], 1)

            c_spec_file = tmp_dir / "doc_with_kit.json"
            c_spec_file.write_text(json.dumps(doc_spec), encoding="utf-8")
            c_out = tmp_dir / "doc_out"
            compile_res = compile_doc_project(
                c_spec_file,
                c_out,
                generate_sfx=True,
                sfx_kit_dir=kit_root,
                verify_sfx_manifest_sha256=False,
            )
            self.assertTrue(compile_res["ok"])
            manifest = json.loads((c_out / "render_manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["sfx_kit"]["enabled"])
            self.assertEqual(manifest["sfx_kit"]["cue_count"], 1)
            self.assertEqual(len(manifest["sfx_kit"]["warnings"]), 1)
            bed_fc = manifest["ffmpeg_audio"]["with_music_bed"]["filter_complex"]
            self.assertIn("sidechaincompress=threshold=0.02:ratio=6:attack=25:release=320", bed_fc)
            self.assertIn("loudnorm=I=-16.0:TP=-1.5:LRA=11[aout]", bed_fc)
            self.assertIn("aresample=48000", bed_fc)
            self.assertIn("volume=-6dB", bed_fc)
            self.assertIn("adelay=1108:all=1", bed_fc)

            # Direct plan_engine_c_sfx_kit_cues + build_autoduck_lufs_filter check
            kit_cues, warns, _ = plan_engine_c_sfx_kit_cues(
                doc_spec,
                kit_root,
                start_input_idx=3,
                verify_manifest_sha256=False,
            )
            self.assertEqual(len(kit_cues), 1)
            self.assertEqual(len(warns), 1)
            filt, pad = build_autoduck_lufs_filter(
                True,
                [(2, 0.6)],
                target_lufs=-16.0,
                sfx_kit_cues=kit_cues,
            )
            self.assertEqual(pad, "[aout]")
            self.assertIn("[2:a]adelay=600|600", filt)
            self.assertIn("[3:a]aresample=48000,volume=-6dB,adelay=1108:all=1[sfx_kit_0]", filt)

            # Shared mix graph helper check (-14.1 LUFS volume ducking mode)
            graph_141, pad_141 = build_sfx_kit_mix_graph(
                sfx_cues=kit_cues,
                has_music_bed=True,
                music_duck_mode="volume",
                bgm_volume=0.12,
                target_lufs=-14.1,
                lra=7.0,
            )
            self.assertEqual(pad_141, "[aout]")
            self.assertIn("volume=0.120[bgm]", graph_141)
            self.assertIn("loudnorm=I=-14.1:TP=-1.5:LRA=7[aout]", graph_141)

            # Pure plan_sfx_cue call without disk access works too
            synthetic_sound = {
                "id": "synthetic-cue",
                "sync": {"at": 0.1},
                "under_voiceover_db": -5,
                "adapt": {"rate": [0.9, 1.1]},
                "avoid_for": ["On top of speech: avoid"],
            }
            direct_cue = plan_sfx_cue(synthetic_sound, t_event=0.02, overlaps_voiceover=True)
            self.assertAlmostEqual(direct_cue.trim_start_sec, 0.08, places=6)
            self.assertTrue(direct_cue.speech_overlap_warning)

    def test_workflows_cache_key_pinning_and_blueprint_notice(self) -> None:
        wf_dir = BLUEPRINT_ROOT / ".github" / "workflows"
        expected_key = f"wyzowl-sfx-kit-${{{{ runner.os }}}}-{SFX_KIT_COMMIT}"

        for wf_name in (
            "03_post_hud_tts.yml",
            "05_engine_b_procedural_shorts.yml",
            "06_engine_c_netflix_doc.yml",
        ):
            raw = (wf_dir / wf_name).read_text(encoding="utf-8")
            parsed = yaml.safe_load(raw)
            triggers = parsed.get("on", parsed.get(True))
            self.assertEqual(list(triggers.keys()), ["workflow_dispatch"])
            self.assertIn("enable_sfx_kit", triggers["workflow_dispatch"]["inputs"])
            self.assertIn("actions/cache@v4", raw, f"{wf_name} missing actions/cache@v4")
            self.assertIn(expected_key, raw, f"{wf_name} missing pinned cache key")
            self.assertIn("sfx_kit/wyzowl_sfx.py", raw, f"{wf_name} missing wyzowl_sfx.py fetch step")
            self.assertIn("--verify-all", raw, f"{wf_name} missing --verify-all flag")
            self.assertIn("WYZOWL_SFX_KIT_DIR", raw, f"{wf_name} missing WYZOWL_SFX_KIT_DIR export")

        notice_path = BLUEPRINT_ROOT / "THIRD_PARTY_NOTICES.md"
        self.assertTrue(notice_path.is_file(), f"Missing {notice_path}")
        notice_text = notice_path.read_text(encoding="utf-8")
        for token in (
            SFX_KIT_REPO,
            SFX_KIT_VERSION,
            SFX_KIT_LICENSE,
            SFX_KIT_COMMIT,
            SFX_KIT_TARBALL_SHA256,
            SFX_KIT_SOUNDS_JSON_SHA256,
            "https://github.com/wyzowl/sfx-kit",
            SFX_KIT_HF_MIRROR,
        ):
            self.assertIn(token, notice_text, f"Missing token {token!r} in engine_blueprint/THIRD_PARTY_NOTICES.md")


if __name__ == "__main__":
    unittest.main()
