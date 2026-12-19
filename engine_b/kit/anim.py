#!/usr/bin/env python3
"""Shared pure-stdlib helpers for Engine B procedural short templates.

Refactored from artemnovitckii/claude-animation-skills@e225238a715e5533c0c8f1579eb159a2b849760a
to operate with zero symlinks, zero hardlink fallback hacks, and zero local VPS installs.
All runtime JS packages (three, gsap, playwright, @fontsource/montserrat) resolve directly
from engine_blueprint/engine_b/node_modules/ on Mac mini M4 Pro or GitHub Actions runners.

Supports native declarative `aspect: "9:16" | "16:9"` (`1080x1920` or `1920x1080`, never cropping
`16:9` to produce `9:16`) and fail-closed GPU-only enforcement for `/anthropic` (`MAC_MINI_M4_PRO_GPU`).

CLI usage:
    python3 kit/anim.py sheet <video.mp4> <out.jpg> [n]
    python3 kit/anim.py still <video.mp4> <t> <out.jpg>
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

KIT = Path(__file__).resolve().parent
ENGINE_B_ROOT = KIT.parent
W, H, FPS = 1080, 1920, 30
ASPECT_CANVAS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
}
SAFE_TOP, SAFE_BOTTOM, SAFE_SIDE = 220, 1500, 100
HYPERFRAMES = "hyperframes@0.8.34"
MAC_GPU_ROUTE = "MAC_MINI_M4_PRO_GPU"
GPU_ONLY_STYLES = frozenset({"anthropic", "anthropic_locked_horizon"})


def resolve_aspect_canvas(spec_or_aspect: dict[str, Any] | str | None = None) -> tuple[str, int, int]:
    """Resolve declarative aspect (`9:16` or `16:9`) to native `(aspect, width, height)` (NO crop)."""
    if isinstance(spec_or_aspect, dict):
        raw_aspect = str(spec_or_aspect.get("aspect") or spec_or_aspect.get("aspect_ratio") or "9:16").strip()
        raw_res = spec_or_aspect.get("resolution")
    elif isinstance(spec_or_aspect, str) and spec_or_aspect.strip():
        raw_aspect = spec_or_aspect.strip()
        raw_res = None
    else:
        raw_aspect = "9:16"
        raw_res = None

    if raw_aspect not in ASPECT_CANVAS:
        raise ValueError(
            f"Unsupported aspect '{raw_aspect}'; expected one of {tuple(ASPECT_CANVAS.keys())}"
        )
    width, height = ASPECT_CANVAS[raw_aspect]
    if isinstance(raw_res, str) and raw_res.strip():
        expected_res = f"{width}x{height}"
        if raw_res.strip().lower() != expected_res:
            raise ValueError(
                f"Resolution '{raw_res}' does not match native aspect '{raw_aspect}' "
                f"(expected '{expected_res}', never crop 16:9 to 9:16)"
            )
    return raw_aspect, width, height


def is_gha_cpu_runner(env: dict[str, str] | None = None) -> bool:
    """Detect GitHub Actions CPU-only runner environment."""
    mapping = os.environ if env is None else env
    return mapping.get("GITHUB_ACTIONS", "").strip().lower() == "true"


def assert_gpu_route_allowed(
    style: str,
    spec: dict[str, Any],
    *,
    dry_run: bool = False,
    env: dict[str, str] | None = None,
    system_name: str | None = None,
    machine_name: str | None = None,
) -> None:
    """Fail-closed guard: `/anthropic` (`anthropic_locked_horizon`) MUST run on Mac mini M4 Pro GPU only."""
    norm_style = str(style or spec.get("style") or "").strip().lower()
    if norm_style not in GPU_ONLY_STYLES:
        return

    route = str(spec.get("engine_route") or "").strip()
    if route != MAC_GPU_ROUTE:
        raise RuntimeError(
            f"Style '{norm_style}' requires engine_route='{MAC_GPU_ROUTE}' (got {route!r}); "
            "refusing to run heavy procedural shader on GHA CPU-only runners."
        )

    mapping = os.environ if env is None else env
    if is_gha_cpu_runner(mapping):
        raise RuntimeError(
            f"Refusing to run '{norm_style}' on GitHub Actions CPU-only runner (GITHUB_ACTIONS=true). "
            f"Execute on {MAC_GPU_ROUTE} via scripts/render_demo05_anthropic_mac_gpu.py."
        )

    if not dry_run:
        sys_name = (system_name or platform.system()).lower()
        mach_name = (machine_name or platform.machine()).lower()
        if mapping.get("ALLOW_MAC_GPU_OVERRIDE", "").strip() != "1":
            if sys_name != "darwin" or mach_name not in ("arm64", "aarch64"):
                raise RuntimeError(
                    f"Refusing live '{norm_style}' render on non-Apple-Silicon host "
                    f"({sys_name}/{mach_name}); requires {MAC_GPU_ROUTE}."
                )


def resolve_node_modules() -> Path:
    """Resolve the real Engine B node_modules directory without symlinks."""
    override = os.environ.get("ENGINE_B_NODE_MODULES", "").strip()
    candidate = Path(override).resolve() if override else (ENGINE_B_ROOT / "node_modules")
    if candidate.is_symlink():
        raise RuntimeError(f"Symlink node_modules directory is forbidden: {candidate}")
    return candidate


def run(cmd: list[Any], **kw: Any) -> subprocess.CompletedProcess[Any]:
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def duration(video: str | Path) -> float:
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(r.stdout.strip())


def copy_asset(src: Path, dst: Path) -> None:
    """Copy an asset file cleanly without creating symlinks or hardlinks."""
    if src.is_symlink():
        raise RuntimeError(f"Refusing to copy symlink source: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def check_setup(three: bool = False, gsap: bool = False) -> None:
    """Verify required packages exist inside engine_b/node_modules before live render."""
    nm = resolve_node_modules()
    missing: list[str] = []
    if gsap and not (nm / "gsap" / "dist" / "gsap.min.js").is_file():
        missing.append("gsap")
    if three and not (nm / "three" / "build" / "three.module.js").is_file():
        missing.append("three")
    if missing:
        sys.exit(
            f"{' and '.join(missing)} not found under {nm}. "
            "Run `npm ci` inside engine_blueprint/engine_b on Mac mini M4 Pro or GitHub Actions "
            "(never install heavy runtimes on control-plane VPS)."
        )


def _load_sfx_kit_module():
    if __package__ and __package__.startswith("engine_blueprint."):
        from engine_blueprint.sfx_kit import wyzowl_sfx

        return wyzowl_sfx
    bp_root = ENGINE_B_ROOT.parent
    if str(bp_root) not in sys.path:
        sys.path.append(str(bp_root))
    from sfx_kit import wyzowl_sfx

    return wyzowl_sfx


def plan_engine_b_sfx_audio(
    spec: dict[str, Any],
    sfx_kit_dir: str | Path,
    *,
    has_music_bed: bool = False,
    target_lufs: float = -16.0,
    music_duck_mode: str = "sidechain",
    verify_manifest_sha256: bool = True,
) -> dict[str, Any]:
    """Resolve `spec['sfx_kit']` or `spec['sfx_kit_cues']` cues and build FFmpeg filter_complex preserving LUFS & ducking."""
    raw_cues = spec.get("sfx_kit") or spec.get("sfx_kit_cues") or []
    if not raw_cues:
        return {"enabled": False, "cue_count": 0, "cues": [], "warnings": [], "filter_complex": None}

    sfx_mod = _load_sfx_kit_module()
    catalog = sfx_mod.SfxKitCatalog.from_dir(
        sfx_kit_dir,
        verify_manifest_sha256=verify_manifest_sha256,
    )
    start_idx = 2 if has_music_bed else 1
    planned = []
    warnings: list[str] = []
    for idx, cue in enumerate(raw_cues):
        planned_cue = catalog.plan_cue(
            str(cue["sound_id"]),
            t_event=float(cue["t_event"]),
            input_index=start_idx + idx,
            output_pad=f"[sfx_kit_{idx}]",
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

    lra = 7.0 if abs(float(target_lufs) - (-14.1)) <= 0.2 else 11.0
    filter_complex, output_pad = sfx_mod.build_sfx_kit_mix_graph(
        sfx_cues=planned,
        has_music_bed=has_music_bed,
        music_duck_mode=music_duck_mode,
        target_lufs=target_lufs,
        lra=lra,
    )
    return {
        "enabled": True,
        "kit": sfx_mod.get_pin_metadata(),
        "cache_dir": str(Path(sfx_kit_dir)),
        "target_lufs": float(target_lufs),
        "has_music_bed": has_music_bed,
        "cue_count": len(planned),
        "cues": [c.to_dict() for c in planned],
        "warnings": warnings,
        "filter_complex": filter_complex,
        "output_pad": output_pad,
    }


def load_spec(path: str | Path, defaults: dict[str, Any]) -> dict[str, Any]:
    spec_path = Path(path)
    if spec_path.is_symlink():
        raise RuntimeError(f"Symlink spec path is forbidden: {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    for k, v in defaults.items():
        spec.setdefault(k, v)
    unknown = sorted(
        set(spec)
        - set(defaults)
        - {
            "out",
            "hold",
            "template",
            "style",
            "sfx_kit",
            "sfx_kit_cues",
            "aspect",
            "aspect_ratio",
            "resolution",
            "fps",
            "duration_sec",
            "engine_route",
            "engine_note",
            "spec_id",
            "demo_order",
            "style_bible_ref",
            "upstream_ref",
            "outputs",
            "target_channels",
            "brand_profile",
            "brand_isolation_note",
            "voice_override",
            "narration_en",
            "beats",
            "opsec",
            "clean_master_zero_text",
            "ambient_loop_cc0_required",
        }
    )
    if unknown:
        print(f"note: ignoring unknown spec fields: {', '.join(unknown)}")
    return spec


def prepare(
    template: str | Path,
    spec: dict[str, Any],
    dur: float,
    work: Path,
    three: bool = False,
    gsap: bool = False,
    width: int = W,
    height: int = H,
) -> Path:
    """Write the self-contained render work directory with zero symlinks."""
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    template_path = Path(template)
    if template_path.is_symlink():
        raise RuntimeError(f"Symlink template is forbidden: {template_path}")

    html = template_path.read_text(encoding="utf-8")
    data = json.dumps(spec, ensure_ascii=False).replace("</", "<\\/")
    rendered_html = (
        html.replace("__SPEC__", data)
        .replace("__DURATION__", f"{dur:.3f}")
        .replace("__WIDTH__", str(int(width)))
        .replace("__HEIGHT__", str(int(height)))
    )
    (work / "index.html").write_text(rendered_html, encoding="utf-8")

    nm = resolve_node_modules()
    if gsap:
        gsap_src = nm / "gsap" / "dist" / "gsap.min.js"
        if gsap_src.is_file():
            copy_asset(gsap_src, work / "vendor" / "gsap.min.js")

    if three:
        three_root = nm / "three"
        three_mod = three_root / "build" / "three.module.js"
        if three_mod.is_file():
            copy_asset(three_mod, work / "vendor" / "three" / "three.module.js")
        for rel in ("environments/RoomEnvironment.js",):
            addon = three_root / "examples" / "jsm" / rel
            if addon.is_file():
                copy_asset(addon, work / "vendor" / "three" / "addons" / rel)

    font_dir = nm / "@fontsource" / "montserrat" / "files"
    if font_dir.is_dir():
        for woff in sorted(font_dir.glob("montserrat-latin-*-normal.woff2")):
            copy_asset(woff, work / "fonts" / woff.name)

    return work


def hyperframes(*args: Any) -> subprocess.CompletedProcess[str]:
    npx = shutil.which("npx") or "npx"
    return subprocess.run(
        [npx, "--yes", HYPERFRAMES, *map(str, args)],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )


def render(work: Path, out: str | Path) -> None:
    out_path = Path(out)
    if out_path.exists():
        out_path.unlink()
    print(f"rendering {out_path.name} ...", flush=True)
    r = hyperframes("render", work, "-o", out_path, "--fps", FPS, "-q", "high")
    if not out_path.exists():
        sys.exit(f"render failed:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    rendered_lines = [line.strip() for line in r.stdout.splitlines() if "rendered in" in line]
    if rendered_lines:
        print("\n".join(rendered_lines))


def snapshots(work: Path, times: list[float], out_dir: Path) -> None:
    """Quick PNG frames at the requested timestamps without a full MP4 render."""
    r = hyperframes("snapshot", work, "--at", ",".join(f"{t:g}" for t in times))
    shots = sorted((work / "snapshots").glob("frame-*.png"))
    if not shots:
        sys.exit(f"snapshot failed:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    out_dir.mkdir(parents=True, exist_ok=True)
    for frame in shots:
        shutil.copy2(frame, out_dir / frame.name)
    print(f"wrote {len(shots)} snapshots to {out_dir}")


def sheet(video: str | Path, out: str | Path, n: int = 6) -> None:
    """Build a 1xN contact sheet with safe-zone framing overlay."""
    tw, th = 270, 480
    k = tw / W
    draw = (
        f"drawbox=x={SAFE_SIDE * k:.0f}:y={SAFE_TOP * k:.0f}:"
        f"w={(W - 2 * SAFE_SIDE) * k:.0f}:h={(SAFE_BOTTOM - SAFE_TOP) * k:.0f}:"
        "color=red@0.8:t=2"
    )
    rate = n / duration(video)
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            video,
            "-vf",
            f"fps={rate:.5f},scale={tw}:{th},{draw},tile={n}x1",
            "-frames:v",
            "1",
            out,
        ]
    )


def still(video: str | Path, t: float, out: str | Path) -> None:
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1", out])


def build(
    template: str | Path,
    defaults: dict[str, Any],
    duration_fn: Callable[[dict[str, Any]], float] | None = None,
    three: bool = False,
    gsap: bool = False,
    check: Callable[[dict[str, Any]], None] | None = None,
    argv: list[str] | None = None,
    style_name: str | None = None,
) -> dict[str, Any]:
    """Builder CLI: build.py <spec.json> [--dry-run] [--snap 1.5,3.2] [--aspect 9:16|16:9]."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        sys.exit(
            f"usage: {Path(sys.argv[0]).name} <spec.json> [--dry-run] [--snap 1.5,3.2] [--aspect 9:16|16:9]"
        )

    dry_run = "--dry-run" in args
    snap: list[float] | None = None
    sfx_kit_dir: Path | None = None
    aspect_override: str | None = None
    skip_indices: set[int] = set()
    if "--snap" in args:
        idx = args.index("--snap")
        if idx + 1 >= len(args):
            sys.exit("error: --snap requires comma-separated timestamps")
        snap = [float(x) for x in args[idx + 1].split(",")]
        skip_indices.update({idx, idx + 1})
    if "--aspect" in args:
        idx = args.index("--aspect")
        if idx + 1 >= len(args):
            sys.exit("error: --aspect requires '9:16' or '16:9'")
        aspect_override = args[idx + 1].strip()
        skip_indices.update({idx, idx + 1})
    if "--sfx-kit-dir" in args:
        idx = args.index("--sfx-kit-dir")
        if idx + 1 >= len(args):
            sys.exit("error: --sfx-kit-dir requires a directory path")
        sfx_kit_dir = Path(args[idx + 1])
        skip_indices.update({idx, idx + 1})
    elif os.environ.get("WYZOWL_SFX_KIT_DIR", "").strip():
        sfx_kit_dir = Path(os.environ["WYZOWL_SFX_KIT_DIR"].strip())

    positional = [
        a for i, a in enumerate(args) if i not in skip_indices and not a.startswith("--")
    ]
    if not positional:
        sys.exit("error: missing <spec.json> path")

    spec_path = Path(positional[0])
    if spec_path.is_symlink():
        sys.exit(f"error: symlink spec path is forbidden: {spec_path}")
    spec_path = spec_path.resolve()

    spec = load_spec(spec_path, defaults)
    if aspect_override is not None:
        spec["aspect"] = aspect_override
    aspect, width, height = resolve_aspect_canvas(spec)
    spec["aspect"] = aspect
    spec["width"] = width
    spec["height"] = height

    resolved_style = style_name or str(spec.get("style") or "")
    assert_gpu_route_allowed(resolved_style, spec, dry_run=dry_run)

    if check:
        check(spec)

    calc_dur = duration_fn(spec) if duration_fn else float(spec.get("duration_sec") or 4.0)
    dur = calc_dur + float(spec.get("hold", 0))
    out = Path(spec["out"]) if spec.get("out") else spec_path.with_suffix(".mp4")
    if not out.is_absolute():
        out = spec_path.parent / out

    template_path = Path(template)
    if spec.get("template"):
        candidate = (spec_path.parent / spec["template"]).resolve()
        if candidate.is_symlink():
            sys.exit(f"error: symlink template is forbidden: {candidate}")
        template_path = candidate

    plan = {
        "mode": "dry_run" if dry_run else ("snap" if snap else "render"),
        "spec_path": str(spec_path),
        "template": str(template_path),
        "output": str(out),
        "duration_sec": round(dur, 3),
        "aspect": aspect,
        "width": width,
        "height": height,
        "fps": int(spec.get("fps") or FPS),
        "three": three,
        "gsap": gsap,
        "node_modules": str(resolve_node_modules()),
    }
    if spec.get("sfx_kit") or spec.get("sfx_kit_cues"):
        if sfx_kit_dir is None:
            sys.exit("error: spec includes 'sfx_kit' cues but no --sfx-kit-dir or WYZOWL_SFX_KIT_DIR was provided")
        plan["sfx_kit"] = plan_engine_b_sfx_audio(spec, sfx_kit_dir)
    if dry_run:
        print(json.dumps(plan, indent=2))
        return plan

    check_setup(three=three, gsap=gsap)
    work = spec_path.parent / ".work" / out.stem
    prepare(template_path, spec, dur, work, three=three, gsap=gsap, width=width, height=height)
    if snap:
        snapshots(work, snap, out.with_suffix(".snaps"))
        return plan

    render(work, out)
    sh = out.with_suffix(".sheet.jpg")
    sheet(out, sh)
    print(f"done: {out}\nsheet: {sh}")
    return plan


def main() -> None:
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "sheet":
        sheet(a[1], a[2], int(a[3]) if len(a) > 3 else 6)
        print("wrote", a[2])
    elif len(a) == 4 and a[0] == "still":
        still(a[1], float(a[2]), a[3])
        print("wrote", a[3])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
