#!/usr/bin/env python3
"""Pure-stdlib + rclone Google Drive sync helper for cloud CI execution.

OPSEC & Safety Invariants:
- 0% hardcoded Google Drive folder/file IDs, emails, or credentials.
- Configuration read strictly from environment variables:
  * RCLONE_CONFIG_B64
  * RCLONE_REMOTE_NAME
  * DRIVE_WORK_SPECS_FOLDER_ID
  * DRIVE_TEMPLATES_3D_FOLDER_ID
  * DRIVE_RENDERS_CLEAN_FOLDER_ID
  * DRIVE_PRODUCTS_FINAL_FOLDER_ID
- Strict basename-only filename allowlist and Drive ID / remote name allowlists.
- Deterministic duplicate-filename resolution: sorts exact non-directory matches
  by ModTime descending and fetches the newest entry by its exact Drive file ID.
- Ephemeral 0600 rclone.conf created inside RUNNER_TEMP (or tempdir) and always
  wiped inside try/finally without ever logging secret contents.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

ENV_RCLONE_CONFIG_B64 = "RCLONE_CONFIG_B64"
ENV_RCLONE_REMOTE_NAME = "RCLONE_REMOTE_NAME"
ENV_DRIVE_WORK_SPECS_FOLDER_ID = "DRIVE_WORK_SPECS_FOLDER_ID"
ENV_DRIVE_TEMPLATES_3D_FOLDER_ID = "DRIVE_TEMPLATES_3D_FOLDER_ID"
ENV_DRIVE_RENDERS_CLEAN_FOLDER_ID = "DRIVE_RENDERS_CLEAN_FOLDER_ID"
ENV_DRIVE_PRODUCTS_FINAL_FOLDER_ID = "DRIVE_PRODUCTS_FINAL_FOLDER_ID"

DEFAULT_RCLONE_REMOTE_NAME = "gdrive"

FOLDER_ROLE_TO_ENV: dict[str, str] = {
    "specs": ENV_DRIVE_WORK_SPECS_FOLDER_ID,
    "templates": ENV_DRIVE_TEMPLATES_3D_FOLDER_ID,
    "clean": ENV_DRIVE_RENDERS_CLEAN_FOLDER_ID,
    "final": ENV_DRIVE_PRODUCTS_FINAL_FOLDER_ID,
}

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SAFE_DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
SAFE_REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def sanitize_filename(filename: str) -> str:
    """Enforce strict basename-only allowlist (^[A-Za-z0-9._-]+$, no '..' or separators)."""
    if not isinstance(filename, str):
        raise ValueError("Filename must be a string")
    cleaned = filename.strip()
    if (
        not cleaned
        or cleaned in (".", "..")
        or ".." in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or Path(cleaned).name != cleaned
        or not SAFE_FILENAME_RE.fullmatch(cleaned)
    ):
        raise ValueError(
            f"Unsafe filename '{filename}': must be basename matching ^[A-Za-z0-9._-]+$ with no '..'"
        )
    return cleaned


def sanitize_drive_id(drive_id: str, label: str = "drive_id") -> str:
    """Enforce strict Google Drive ID allowlist (^[A-Za-z0-9_-]+$)."""
    if not isinstance(drive_id, str):
        raise ValueError(f"{label} must be a string")
    cleaned = drive_id.strip()
    if not cleaned or not SAFE_DRIVE_ID_RE.fullmatch(cleaned):
        raise ValueError(
            f"Unsafe {label} '{drive_id}': must match ^[A-Za-z0-9_-]+$"
        )
    return cleaned


def sanitize_remote_name(remote_name: str | None) -> str:
    """Resolve and strictly sanitize rclone remote name."""
    raw = remote_name if remote_name is not None else os.environ.get(
        ENV_RCLONE_REMOTE_NAME, DEFAULT_RCLONE_REMOTE_NAME
    )
    cleaned = (raw or DEFAULT_RCLONE_REMOTE_NAME).strip()
    if (
        not cleaned
        or ".." in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or not SAFE_REMOTE_NAME_RE.fullmatch(cleaned)
    ):
        raise ValueError(
            f"Unsafe rclone remote name '{raw}': must match ^[A-Za-z0-9._-]+$"
        )
    return cleaned


def resolve_folder_id(
    folder_id: str | None = None,
    folder_role: str | None = None,
    env: dict[str, str] | None = None,
) -> str:
    """Resolve and validate target Drive folder ID from explicit value or role env var."""
    source_env = env if env is not None else os.environ
    if folder_id:
        return sanitize_drive_id(folder_id, label="folder_id")
    if folder_role:
        role_key = folder_role.strip().lower()
        if role_key not in FOLDER_ROLE_TO_ENV:
            raise ValueError(
                f"Unknown folder_role '{folder_role}'; expected one of {tuple(FOLDER_ROLE_TO_ENV.keys())}"
            )
        env_var = FOLDER_ROLE_TO_ENV[role_key]
        raw = str(source_env.get(env_var, "")).strip()
        if not raw:
            raise ValueError(
                f"Environment variable {env_var} is required for folder_role='{role_key}'"
            )
        return sanitize_drive_id(raw, label=env_var)
    raise ValueError("Either folder_id or folder_role must be specified")


def _decode_rclone_config_b64(config_b64: str | None) -> bytes:
    raw = config_b64 if config_b64 is not None else os.environ.get(ENV_RCLONE_CONFIG_B64, "")
    compact = re.sub(r"\s+", "", raw or "")
    if not compact:
        raise ValueError(
            f"{ENV_RCLONE_CONFIG_B64} is empty or unset; cannot initialize rclone config"
        )
    try:
        decoded = base64.b64decode(compact.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise ValueError(
            f"{ENV_RCLONE_CONFIG_B64} is not valid base64"
        ) from exc
    if not decoded.strip():
        raise ValueError(f"{ENV_RCLONE_CONFIG_B64} decoded to empty configuration")
    return decoded


@contextlib.contextmanager
def ephemeral_rclone_config(
    config_b64: str | None = None,
    temp_root: str | Path | None = None,
) -> Iterator[Path]:
    """Write decoded RCLONE_CONFIG_B64 to a 0600 file inside RUNNER_TEMP and always delete it."""
    decoded = _decode_rclone_config_b64(config_b64)
    base_dir = str(temp_root) if temp_root is not None else (os.environ.get("RUNNER_TEMP") or None)
    if base_dir:
        Path(base_dir).mkdir(parents=True, exist_ok=True)
    ephemeral_dir = Path(tempfile.mkdtemp(prefix="rclone_cfg_", dir=base_dir))
    conf_path = ephemeral_dir / "rclone.conf"
    try:
        os.chmod(ephemeral_dir, 0o700)
        fd = os.open(
            str(conf_path),
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        try:
            os.write(fd, decoded)
        finally:
            os.close(fd)
        os.chmod(conf_path, 0o600)
        yield conf_path
    finally:
        try:
            if conf_path.exists():
                size = conf_path.stat().st_size
                with open(conf_path, "wb") as fh:
                    fh.write(b"\x00" * size)
                conf_path.unlink(missing_ok=True)
        finally:
            shutil.rmtree(ephemeral_dir, ignore_errors=True)


def _parse_mod_time(mod_time: str | None) -> datetime:
    """Parse rclone RFC3339 ModTime string into UTC datetime (handling nanoseconds and Z)."""
    if not mod_time or not isinstance(mod_time, str):
        return datetime.fromtimestamp(0, tz=timezone.utc)
    cleaned = mod_time.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    # Truncate fractional seconds > 6 digits (Python fromisoformat supports up to microseconds)
    cleaned = re.sub(r"(\.\d{6})\d+", r"\1", cleaned)
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return datetime.fromtimestamp(0, tz=timezone.utc)


def resolve_newest_file_entry(
    entries: list[dict[str, Any]],
    filename: str,
) -> tuple[dict[str, Any], int]:
    """Deterministically pick the newest non-directory exact match by ModTime descending."""
    safe_name = sanitize_filename(filename)
    matches = [
        entry
        for entry in entries
        if isinstance(entry, dict)
        and not bool(entry.get("IsDir", False))
        and entry.get("Name") == safe_name
        and str(entry.get("ID", "")).strip()
    ]
    if not matches:
        raise FileNotFoundError(
            f"File '{safe_name}' not found in Drive folder listing ({len(entries)} entries inspected)"
        )
    matches.sort(
        key=lambda item: (
            _parse_mod_time(item.get("ModTime")),
            str(item.get("ModTime", "")),
            str(item.get("ID", "")),
        ),
        reverse=True,
    )
    selected = matches[0]
    sanitize_drive_id(str(selected["ID"]), label="resolved_file_id")
    return selected, len(matches)


def _run_rclone(
    cmd: list[str],
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> subprocess.CompletedProcess[str]:
    proc = runner(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "").strip()
        # Never leak config file contents; surface concise rclone stderr summary
        raise RuntimeError(f"rclone command failed (exit {proc.returncode}): {err_msg[:500]}")
    return proc


def list_drive_folder(
    folder_id: str,
    *,
    config_path: Path,
    remote_name: str = DEFAULT_RCLONE_REMOTE_NAME,
    rclone_bin: str = "rclone",
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> list[dict[str, Any]]:
    """Run `rclone lsjson --files-only` against a Drive folder ID."""
    safe_folder = sanitize_drive_id(folder_id, label="folder_id")
    safe_remote = sanitize_remote_name(remote_name)
    cmd = [
        rclone_bin,
        "lsjson",
        "--config",
        str(config_path),
        "--drive-root-folder-id",
        safe_folder,
        "--files-only",
        f"{safe_remote}:",
    ]
    proc = _run_rclone(cmd, runner=runner)
    raw = (proc.stdout or "").strip()
    if not raw:
        return []
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise RuntimeError("Unexpected rclone lsjson output (expected JSON array)")
    return parsed


def fetch_drive_file(
    *,
    dest_path: str | Path,
    folder_id: str | None = None,
    filename: str | None = None,
    file_id: str | None = None,
    config_b64: str | None = None,
    remote_name: str | None = None,
    rclone_bin: str = "rclone",
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    temp_root: str | Path | None = None,
) -> dict[str, Any]:
    """Download a file from Google Drive deterministically by explicit file_id or newest ModTime match."""
    safe_remote = sanitize_remote_name(remote_name)
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    explicit_id = sanitize_drive_id(file_id, label="file_id") if file_id and file_id.strip() else None
    safe_name = sanitize_filename(filename) if filename and filename.strip() else None
    safe_folder = sanitize_drive_id(folder_id, label="folder_id") if folder_id and folder_id.strip() else None

    if not explicit_id and (not safe_folder or not safe_name):
        raise ValueError(
            "Provide either explicit file_id or both folder_id and filename to fetch a Drive file"
        )

    expected_size: int | None = None
    mod_time: str | None = None
    duplicate_count = 0
    resolution_mode = "explicit_file_id"

    with ephemeral_rclone_config(config_b64=config_b64, temp_root=temp_root) as conf_path:
        if explicit_id:
            target_id = explicit_id
        else:
            assert safe_folder is not None and safe_name is not None
            entries = list_drive_folder(
                safe_folder,
                config_path=conf_path,
                remote_name=safe_remote,
                rclone_bin=rclone_bin,
                runner=runner,
            )
            selected, duplicate_count = resolve_newest_file_entry(entries, safe_name)
            target_id = sanitize_drive_id(str(selected["ID"]), label="resolved_file_id")
            if isinstance(selected.get("Size"), int) and int(selected["Size"]) >= 0:
                expected_size = int(selected["Size"])
            mod_time = str(selected.get("ModTime") or "") or None
            resolution_mode = (
                "newest_modtime_dedup" if duplicate_count > 1 else "folder_lsjson_exact"
            )

        copy_cmd = [
            rclone_bin,
            "backend",
            "copyid",
            "--config",
            str(conf_path),
            f"{safe_remote}:",
            target_id,
            str(dest),
        ]
        _run_rclone(copy_cmd, runner=runner)

    if not dest.is_file():
        raise RuntimeError(f"Drive download reported success but file is missing at {dest}")
    actual_size = dest.stat().st_size
    if actual_size <= 0:
        raise RuntimeError(f"Downloaded Drive file is empty: {dest}")
    if expected_size is not None and actual_size != expected_size:
        raise RuntimeError(
            f"Downloaded byte size mismatch for {dest.name}: expected {expected_size}, got {actual_size}"
        )

    return {
        "ok": True,
        "action": "fetch",
        "resolution_mode": resolution_mode,
        "filename": safe_name or dest.name,
        "file_id": target_id,
        "folder_id": safe_folder,
        "dest_path": str(dest),
        "bytes": actual_size,
        "mod_time": mod_time,
        "duplicate_count": duplicate_count,
    }


def upload_drive_file(
    *,
    local_path: str | Path,
    folder_id: str,
    remote_filename: str | None = None,
    config_b64: str | None = None,
    remote_name: str | None = None,
    rclone_bin: str = "rclone",
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    temp_root: str | Path | None = None,
) -> dict[str, Any]:
    """Upload a local artifact to target Drive folder ID and verify remote presence + byte size."""
    src = Path(local_path)
    if not src.is_file():
        raise FileNotFoundError(f"Local file to upload does not exist: {src}")
    local_size = src.stat().st_size
    if local_size <= 0:
        raise ValueError(f"Refusing to upload empty file: {src}")

    safe_folder = sanitize_drive_id(folder_id, label="folder_id")
    safe_remote = sanitize_remote_name(remote_name)
    target_name = sanitize_filename(remote_filename or src.name)

    with ephemeral_rclone_config(config_b64=config_b64, temp_root=temp_root) as conf_path:
        upload_cmd = [
            rclone_bin,
            "copyto",
            "--config",
            str(conf_path),
            "--drive-root-folder-id",
            safe_folder,
            str(src),
            f"{safe_remote}:{target_name}",
        ]
        _run_rclone(upload_cmd, runner=runner)

        entries = list_drive_folder(
            safe_folder,
            config_path=conf_path,
            remote_name=safe_remote,
            rclone_bin=rclone_bin,
            runner=runner,
        )
        selected, match_count = resolve_newest_file_entry(entries, target_name)
        remote_size = int(selected.get("Size", -1))
        if remote_size != local_size:
            raise RuntimeError(
                f"Remote upload verification failed for '{target_name}': "
                f"expected {local_size} bytes, remote reported {remote_size} bytes"
            )

    return {
        "ok": True,
        "action": "upload",
        "verified": True,
        "local_path": str(src),
        "remote_filename": target_name,
        "folder_id": safe_folder,
        "file_id": str(selected["ID"]),
        "bytes": remote_size,
        "mod_time": selected.get("ModTime"),
        "duplicate_count": match_count,
    }


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Google Drive sync CLI for Public Engine CI (0% hardcoded IDs/secrets)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_spec = sub.add_parser(
        "fetch-spec",
        help="Fetch a director JSON spec from DRIVE_WORK_SPECS_FOLDER_ID (newest ModTime or explicit file_id)",
    )
    p_spec.add_argument("--filename", default="", help="Basename of spec JSON file")
    p_spec.add_argument("--file-id", default="", help="Optional explicit Google Drive file ID override")
    p_spec.add_argument("--folder-id", default="", help="Optional override for DRIVE_WORK_SPECS_FOLDER_ID")
    p_spec.add_argument("--remote-name", default=None, help="Override RCLONE_REMOTE_NAME")
    p_spec.add_argument("--out", required=True, type=Path, help="Local destination path")

    p_fetch = sub.add_parser(
        "fetch-file",
        help="Fetch any file from a configured Drive folder role or folder ID",
    )
    p_fetch.add_argument("--folder-role", choices=tuple(FOLDER_ROLE_TO_ENV.keys()), default=None)
    p_fetch.add_argument("--folder-id", default="", help="Explicit Drive folder ID")
    p_fetch.add_argument("--filename", default="", help="Basename of remote file")
    p_fetch.add_argument("--file-id", default="", help="Optional explicit Google Drive file ID override")
    p_fetch.add_argument("--remote-name", default=None, help="Override RCLONE_REMOTE_NAME")
    p_fetch.add_argument("--out", required=True, type=Path, help="Local destination path")

    p_up = sub.add_parser(
        "upload-file",
        help="Upload a local file to a configured Drive folder and verify presence + byte size",
    )
    p_up.add_argument("--local", required=True, type=Path, help="Local file path to upload")
    p_up.add_argument("--folder-role", choices=tuple(FOLDER_ROLE_TO_ENV.keys()), default=None)
    p_up.add_argument("--folder-id", default="", help="Explicit Drive folder ID")
    p_up.add_argument("--filename", default="", help="Optional remote basename (defaults to local basename)")
    p_up.add_argument("--remote-name", default=None, help="Override RCLONE_REMOTE_NAME")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_cli_parser()
    args = parser.parse_args(argv)

    if args.command == "fetch-spec":
        folder_id: str | None = None
        if not args.file_id.strip():
            folder_id = resolve_folder_id(
                folder_id=args.folder_id or None,
                folder_role="specs",
            )
        elif args.folder_id.strip():
            folder_id = sanitize_drive_id(args.folder_id, label="folder_id")
        result = fetch_drive_file(
            dest_path=args.out,
            folder_id=folder_id,
            filename=args.filename or None,
            file_id=args.file_id or None,
            remote_name=args.remote_name,
        )
    elif args.command == "fetch-file":
        folder_id = None
        if not args.file_id.strip():
            folder_id = resolve_folder_id(
                folder_id=args.folder_id or None,
                folder_role=args.folder_role,
            )
        elif args.folder_id.strip():
            folder_id = sanitize_drive_id(args.folder_id, label="folder_id")
        result = fetch_drive_file(
            dest_path=args.out,
            folder_id=folder_id,
            filename=args.filename or None,
            file_id=args.file_id or None,
            remote_name=args.remote_name,
        )
    elif args.command == "upload-file":
        folder_id = resolve_folder_id(
            folder_id=args.folder_id or None,
            folder_role=args.folder_role,
        )
        result = upload_drive_file(
            local_path=args.local,
            folder_id=folder_id,
            remote_filename=args.filename or None,
            remote_name=args.remote_name,
        )
    else:
        raise ValueError(f"Unsupported command: {args.command}")

    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
