"""$0 Free Forever procedural micro-SFX synthesizer and FFmpeg Auto-Ducking LUFS filter builder.

Pure Python 3.12 stdlib only (`math`, `random`, `struct`, `wave`, `pathlib`, `collections.abc`).
Produces deterministic, original 16-bit PCM mono WAV waveforms for investigative documentary cues
and constructs valid FFmpeg `filter_complex` graphs with sidechain ducking and `-16 LUFS` loudnorm.
"""

from __future__ import annotations

import math
import random
import struct
import sys
import wave
from collections.abc import Sequence
from pathlib import Path
from typing import Any

if __package__:
    from .spec_validator import VALID_MICRO_SFX
else:  # pragma: no cover - direct script execution
    from spec_validator import VALID_MICRO_SFX

_SFX_SEEDS: dict[str, int] = {
    "paper_flip": 104729,
    "stamp_thud": 209441,
    "cctv_click": 314159,
    "typewriter_tick": 418879,
    "map_pin_ping": 523598,
    "sub_boom": 628318,
}

_MAX_PCM16 = 32000


def _clamp_pcm16(sample: float) -> int:
    scaled = int(round(sample * _MAX_PCM16))
    if scaled > _MAX_PCM16:
        return _MAX_PCM16
    if scaled < -_MAX_PCM16:
        return -_MAX_PCM16
    return scaled


def _synth_paper_flip(sample_rate: int, rng: random.Random) -> list[float]:
    """~0.32s band-shaped crisp rustle sweep mimicking an archival dossier page turn."""
    duration = 0.32
    total = int(sample_rate * duration)
    samples: list[float] = []
    prev_noise = 0.0
    lp_state = 0.0
    for i in range(total):
        t = i / sample_rate
        p = t / duration
        # Dual-crest envelope: initial page lift + crisp page settle
        crest1 = math.exp(-((p - 0.24) / 0.14) ** 2)
        crest2 = 0.72 * math.exp(-((p - 0.68) / 0.19) ** 2)
        fade_in = min(1.0, t / 0.012)
        fade_out = max(0.0, min(1.0, (duration - t) / 0.035))
        env = (crest1 + crest2) * fade_in * fade_out

        raw_noise = rng.uniform(-1.0, 1.0)
        # First-order high-pass + gentle low-pass gives airy crisp paper band
        hp = raw_noise - 0.78 * prev_noise
        prev_noise = raw_noise
        alpha = 0.32 + 0.28 * (1.0 - p)
        lp_state = lp_state + alpha * (hp - lp_state)

        body_whisp = 0.12 * math.sin(2.0 * math.pi * (420.0 + 380.0 * p) * t)
        samples.append(0.82 * env * (lp_state * 1.45 + body_whisp))
    return samples


def _synth_stamp_thud(sample_rate: int, rng: random.Random) -> list[float]:
    """~0.28s punchy low-mid transient thump + crisp rubber-on-paper slap."""
    duration = 0.28
    total = int(sample_rate * duration)
    samples: list[float] = []
    phase = 0.0
    for i in range(total):
        t = i / sample_rate
        # Fast pitch drop from 170Hz down to 52Hz
        freq = 52.0 + 118.0 * math.exp(-t * 32.0)
        phase += 2.0 * math.pi * freq / sample_rate
        thump_env = min(1.0, t / 0.003) * math.exp(-t * 15.5)
        thump = math.sin(phase) + 0.35 * math.sin(2.0 * phase)

        # Crisp initial rubber-ink paper slap (~18ms)
        slap_env = math.exp(-t * 140.0)
        slap = rng.uniform(-1.0, 1.0) * slap_env * 0.65

        tail_fade = max(0.0, min(1.0, (duration - t) / 0.025))
        samples.append(0.88 * tail_fade * (0.78 * thump_env * thump + slap))
    return samples


def _synth_cctv_click(sample_rate: int, rng: random.Random) -> list[float]:
    """~0.12s sharp high-frequency relay click + subtle mechanical housing tail."""
    duration = 0.12
    total = int(sample_rate * duration)
    samples: list[float] = []
    for i in range(total):
        t = i / sample_rate
        click_env = math.exp(-t * 220.0)
        click_tone = (
            0.55 * math.sin(2.0 * math.pi * 2850.0 * t)
            + 0.35 * math.sin(2.0 * math.pi * 4320.0 * t)
            + 0.45 * rng.uniform(-1.0, 1.0)
        )
        # Secondary latch bounce at 22ms
        t2 = max(0.0, t - 0.022)
        latch_env = math.exp(-t2 * 95.0) if t >= 0.022 else 0.0
        latch = 0.32 * math.sin(2.0 * math.pi * 1120.0 * t2) * latch_env

        tail_fade = max(0.0, min(1.0, (duration - t) / 0.015))
        samples.append(0.85 * tail_fade * (click_env * click_tone + latch))
    return samples


def _synth_typewriter_tick(sample_rate: int, rng: random.Random) -> list[float]:
    """~0.09s crisp mechanical strike impulse with metallic platen resonance."""
    duration = 0.09
    total = int(sample_rate * duration)
    samples: list[float] = []
    for i in range(total):
        t = i / sample_rate
        strike_env = math.exp(-t * 310.0)
        ring_env = math.exp(-t * 72.0)
        strike = rng.uniform(-1.0, 1.0) * strike_env * 0.72
        metal = (
            0.52 * math.sin(2.0 * math.pi * 1940.0 * t)
            + 0.34 * math.sin(2.0 * math.pi * 3480.0 * t)
            + 0.18 * math.sin(2.0 * math.pi * 5120.0 * t)
        ) * ring_env
        tail_fade = max(0.0, min(1.0, (duration - t) / 0.012))
        samples.append(0.84 * tail_fade * (strike + 0.65 * metal))
    return samples


def _synth_map_pin_ping(sample_rate: int, rng: random.Random) -> list[float]:
    """~0.38s clean damped harmonic ping sweeping 880Hz -> 1320Hz."""
    duration = 0.38
    total = int(sample_rate * duration)
    samples: list[float] = []
    phase = 0.0
    _ = rng.random()
    for i in range(total):
        t = i / sample_rate
        # Smooth upward pitch bloom from 880Hz to 1320Hz over first 45ms
        blend = 1.0 - math.exp(-t / 0.025)
        freq = 880.0 + 440.0 * blend
        phase += 2.0 * math.pi * freq / sample_rate

        attack = min(1.0, t / 0.004)
        decay = math.exp(-t * 8.2)
        tail_fade = max(0.0, min(1.0, (duration - t) / 0.03))
        env = attack * decay * tail_fade

        tone = (
            0.76 * math.sin(phase)
            + 0.22 * math.sin(2.0 * phase)
            + 0.08 * math.sin(3.0 * phase)
        )
        samples.append(0.86 * env * tone)
    return samples


def _synth_sub_boom(sample_rate: int, rng: random.Random) -> list[float]:
    """~0.75s deep documentary cinema sub drop sweeping 85Hz -> 36Hz."""
    duration = 0.75
    total = int(sample_rate * duration)
    samples: list[float] = []
    phase = 0.0
    for i in range(total):
        t = i / sample_rate
        freq = 36.0 + 49.0 * math.exp(-t * 4.4)
        phase += 2.0 * math.pi * freq / sample_rate

        attack = min(1.0, t / 0.012)
        decay = math.exp(-t * 3.1)
        tail_fade = max(0.0, min(1.0, (duration - t) / 0.06))
        env = attack * decay * tail_fade

        # Subtle punch noise transient in first 15ms + warm 2nd harmonic
        impact = 0.14 * rng.uniform(-1.0, 1.0) * math.exp(-t * 110.0)
        sub = 0.84 * math.sin(phase) + 0.18 * math.sin(2.0 * phase)
        samples.append(0.9 * (env * sub + impact))
    return samples


_SYNTH_DISPATCH = {
    "paper_flip": _synth_paper_flip,
    "stamp_thud": _synth_stamp_thud,
    "cctv_click": _synth_cctv_click,
    "typewriter_tick": _synth_typewriter_tick,
    "map_pin_ping": _synth_map_pin_ping,
    "sub_boom": _synth_sub_boom,
}


def generate_micro_sfx_wav(
    sfx_name: str,
    out_path: str | Path,
    *,
    sample_rate: int = 24000,
) -> Path:
    """Synthesize a deterministic, $0 procedural mono 16-bit PCM WAV micro-SFX file.

    Args:
        sfx_name: Cue name in VALID_MICRO_SFX.
        out_path: Output file path for the generated .wav file.
        sample_rate: PCM sample rate in Hz (default 24000).

    Returns:
        Path to the written WAV file.
    """
    if not isinstance(sfx_name, str) or sfx_name not in VALID_MICRO_SFX:
        raise ValueError(f"Unknown micro-SFX {sfx_name!r}; expected one of {sorted(VALID_MICRO_SFX)}")
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or not (8000 <= sample_rate <= 96000):
        raise ValueError(f"Invalid sample_rate {sample_rate!r}; expected integer in [8000, 96000]")

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    rng = random.Random(_SFX_SEEDS[sfx_name])
    raw_samples = _SYNTH_DISPATCH[sfx_name](sample_rate, rng)
    pcm_samples = [_clamp_pcm16(s) for s in raw_samples]

    peak = max((abs(s) for s in pcm_samples), default=0)
    if peak == 0:
        raise RuntimeError(f"Procedural synthesis produced silent waveform for {sfx_name!r}")

    packed = struct.pack(f"<{len(pcm_samples)}h", *pcm_samples)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(packed)

    return dest


def _load_sfx_kit_module():
    if __package__ and __package__.startswith("engine_blueprint."):
        from engine_blueprint.sfx_kit import wyzowl_sfx

        return wyzowl_sfx
    bp_root = Path(__file__).resolve().parent.parent
    if str(bp_root) not in sys.path:
        sys.path.append(str(bp_root))
    from sfx_kit import wyzowl_sfx

    return wyzowl_sfx


def plan_engine_c_sfx_kit_cues(
    spec: dict[str, Any],
    sfx_kit_dir: str | Path,
    *,
    start_input_idx: int,
    verify_manifest_sha256: bool = True,
) -> tuple[list[Any], list[str], dict[str, str]]:
    """Resolve & plan all optional chapter `sfx_kit` cues in an Engine C storyboard."""
    sfx_mod = _load_sfx_kit_module()
    catalog = sfx_mod.SfxKitCatalog.from_dir(
        sfx_kit_dir,
        verify_manifest_sha256=verify_manifest_sha256,
    )
    planned: list[Any] = []
    warnings: list[str] = []
    cursor = 0.0
    cue_counter = 0
    for chapter in spec.get("chapters") or []:
        dur = float(chapter["duration_sec"])
        ch_start = round(cursor, 3)
        for cue in chapter.get("sfx_kit") or []:
            t_event = round(ch_start + float(cue["offset_sec"]), 6)
            planned_cue = catalog.plan_cue(
                str(cue["sound_id"]),
                t_event=t_event,
                input_index=start_input_idx + cue_counter,
                output_pad=f"[sfx_kit_{cue_counter}]",
                rate=float(cue.get("rate", 1.0)),
                overlaps_voiceover=bool(cue.get("overlaps_voiceover", False)),
                extra_gain_db=float(cue.get("extra_gain_db", 0.0)),
                trim_end_sec=(
                    float(cue["trim_end_sec"])
                    if cue.get("trim_end_sec") is not None
                    else None
                ),
                verify_sha256=True,
            )
            planned.append(planned_cue)
            warnings.extend(planned_cue.warnings)
            cue_counter += 1
        cursor += dur
    return planned, warnings, sfx_mod.get_pin_metadata()


def build_autoduck_lufs_filter(
    has_music_bed: bool,
    sfx_cues: Sequence[tuple[int, float]],
    *,
    target_lufs: float = -16.0,
    sfx_kit_cues: Sequence[Any] | None = None,
) -> tuple[str, str]:
    """Build an FFmpeg filter_complex graph for voiceover + sidechain auto-ducking + SFX + LUFS.

    Input stream mapping:
      - Input 0 (`[0:a]`): Primary voiceover (VieNeu-TTS / OmniVoice / original).
      - Input 1 (`[1:a]`): Optional royalty-free music bed when `has_music_bed=True`.
      - Remaining inputs: Procedural micro-SFX WAV streams referenced by `sfx_cues`
        and optional `wyzowl/sfx-kit` `PlannedSfxCue` streams referenced by `sfx_kit_cues`.

    Args:
        has_music_bed: Whether input 1 is a royalty-free music bed to duck under voiceover.
        sfx_cues: Sequence of `(input_idx, delay_sec)` tuples for procedural micro-SFX overlay timing.
        target_lufs: Integrated loudness target in LUFS (must be within [-20.0, -12.0]).
        sfx_kit_cues: Optional sequence of `PlannedSfxCue` objects from `wyzowl/sfx-kit`.

    Returns:
        `(filter_complex_str, "[aout]")`.
    """
    if isinstance(target_lufs, bool) or not isinstance(target_lufs, (int, float)) or not math.isfinite(float(target_lufs)):
        raise ValueError(f"Invalid target_lufs {target_lufs!r}; expected finite number")
    lufs = float(target_lufs)
    if not (-20.0 <= lufs <= -12.0):
        raise ValueError(f"target_lufs {lufs} out of safe documentary range [-20.0, -12.0]")

    min_sfx_idx = 2 if has_music_bed else 1
    normalized_cues: list[tuple[int, int]] = []
    for idx, cue in enumerate(sfx_cues):
        if not isinstance(cue, tuple) or len(cue) != 2:
            raise ValueError(f"sfx_cues[{idx}] must be a (input_idx, delay_sec) tuple")
        input_idx, delay_sec = cue
        if isinstance(input_idx, bool) or not isinstance(input_idx, int) or input_idx < min_sfx_idx:
            raise ValueError(
                f"sfx_cues[{idx}] input_idx must be an int >= {min_sfx_idx} (got {input_idx!r})"
            )
        if (
            isinstance(delay_sec, bool)
            or not isinstance(delay_sec, (int, float))
            or not math.isfinite(float(delay_sec))
            or float(delay_sec) < 0.0
        ):
            raise ValueError(
                f"sfx_cues[{idx}] delay_sec must be a finite number >= 0.0 (got {delay_sec!r})"
            )
        normalized_cues.append((input_idx, int(round(float(delay_sec) * 1000.0))))

    kit_cues_list = list(sfx_kit_cues or ())
    for idx, kcue in enumerate(kit_cues_list):
        if not hasattr(kcue, "input_index") or not hasattr(kcue, "filter_chain") or not hasattr(kcue, "output_pad"):
            raise ValueError(f"sfx_kit_cues[{idx}] must be a PlannedSfxCue object")
        if kcue.input_index < min_sfx_idx:
            raise ValueError(
                f"sfx_kit_cues[{idx}] input_index must be >= {min_sfx_idx} (got {kcue.input_index!r})"
            )

    chains: list[str] = []
    if has_music_bed:
        chains.append("[0:a]asplit=2[vo_sc][vo]")
        chains.append(
            "[1:a][vo_sc]sidechaincompress=threshold=0.02:ratio=6:attack=25:release=320[ducked]"
        )
        chains.append(
            "[ducked][vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[base]"
        )
    else:
        chains.append("[0:a]anull[base]")

    if normalized_cues or kit_cues_list:
        sfx_labels: list[str] = []
        for cue_num, (input_idx, delay_ms) in enumerate(normalized_cues):
            lbl = f"[sfx{cue_num}]"
            chains.append(f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},volume=0.85{lbl}")
            sfx_labels.append(lbl)
        for kcue in kit_cues_list:
            chains.append(kcue.filter_chain)
            sfx_labels.append(kcue.output_pad)
        mix_inputs = "[base]" + "".join(sfx_labels)
        total_inputs = 1 + len(sfx_labels)
        chains.append(
            f"{mix_inputs}amix=inputs={total_inputs}:duration=first:dropout_transition=2:normalize=0[premaster]"
        )
        chains.append(f"[premaster]loudnorm=I={lufs:.1f}:TP=-1.5:LRA=11[aout]")
    else:
        chains.append(f"[base]loudnorm=I={lufs:.1f}:TP=-1.5:LRA=11[aout]")

    return (";".join(chains), "[aout]")
