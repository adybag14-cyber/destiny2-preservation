#!/usr/bin/env python3
"""Pack, verify, and restore preservation storage ZIP backups."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


DEFAULT_ROOT = Path("storage")
DEFAULT_BACKUP_DIR = Path("storage/backups")
BACKUP_MANIFEST_NAME = "PRESERVATION-BACKUP-MANIFEST.json"
EXCLUDE_PREFIXES = ("archive-index/", "backups/", "mirrors/")


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sha256_zip_member(archive: zipfile.ZipFile, member: str) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with archive.open(member) as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def safe_member_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"Unsafe archive member path: {name}")
    return path


def should_exclude(relative_path: str, prefixes: Iterable[str]) -> bool:
    return any(relative_path == prefix.rstrip("/") or relative_path.startswith(prefix) for prefix in prefixes)


def iter_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative_path = path.relative_to(root).as_posix()
        if should_exclude(relative_path, EXCLUDE_PREFIXES):
            continue
        yield path


def default_output_path(root: Path) -> Path:
    return DEFAULT_BACKUP_DIR / f"{root.name}-backup-{utc_stamp()}.zip"


def pack_archive(root: Path, output: Path | None = None) -> dict[str, Any]:
    if not root.exists():
        raise RuntimeError(f"Storage root does not exist: {root}")
    root = root.resolve()
    output = output or default_output_path(root)
    output.parent.mkdir(parents=True, exist_ok=True)

    files = []
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in iter_files(root):
            relative_path = path.relative_to(root).as_posix()
            archive_path = f"{root.name}/{relative_path}"
            stat = path.stat()
            files.append(
                {
                    "path": archive_path,
                    "bytes": stat.st_size,
                    "sha256": sha256_file(path),
                }
            )
            archive.write(path, archive_path)

        manifest = {
            "schema_version": 1,
            "created_at": utc_now_iso(),
            "root_name": root.name,
            "file_count": len(files),
            "total_bytes": sum(file["bytes"] for file in files),
            "files": files,
        }
        archive.writestr(BACKUP_MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    return {
        "ok": True,
        "archive_path": str(output),
        "file_count": len(files),
        "total_bytes": sum(file["bytes"] for file in files),
        "sha256": sha256_file(output),
    }


def read_backup_manifest(archive: zipfile.ZipFile) -> dict[str, Any]:
    if BACKUP_MANIFEST_NAME not in archive.namelist():
        raise RuntimeError(f"Backup manifest missing: {BACKUP_MANIFEST_NAME}")
    return json.loads(archive.read(BACKUP_MANIFEST_NAME).decode("utf-8"))


def verify_archive(archive_path: Path) -> dict[str, Any]:
    if not archive_path.exists():
        raise RuntimeError(f"Backup archive does not exist: {archive_path}")
    missing = []
    mismatched = []
    checked = 0
    with zipfile.ZipFile(archive_path) as archive:
        manifest = read_backup_manifest(archive)
        names = set(archive.namelist())
        for entry in manifest.get("files", []):
            member = str(entry.get("path", ""))
            safe_member_path(member)
            if member not in names:
                missing.append(member)
                continue
            actual_bytes, actual_sha256 = sha256_zip_member(archive, member)
            if actual_bytes != int(entry.get("bytes", -1)) or actual_sha256 != entry.get("sha256"):
                mismatched.append(
                    {
                        "path": member,
                        "expected_bytes": entry.get("bytes"),
                        "actual_bytes": actual_bytes,
                        "expected_sha256": entry.get("sha256"),
                        "actual_sha256": actual_sha256,
                    }
                )
            checked += 1

    return {
        "ok": not missing and not mismatched,
        "archive_path": str(archive_path),
        "checked": checked,
        "expected_files": len(manifest.get("files", [])),
        "missing": missing,
        "mismatched": mismatched,
    }


def restore_archive(archive_path: Path, target: Path, overwrite: bool) -> dict[str, Any]:
    verify_result = verify_archive(archive_path)
    if not verify_result["ok"]:
        return {"ok": False, "error": "archive verification failed", "verify": verify_result}

    target = target.resolve()
    restored = 0
    with zipfile.ZipFile(archive_path) as archive:
        manifest = read_backup_manifest(archive)
        for entry in manifest.get("files", []):
            member = str(entry["path"])
            relative = safe_member_path(member)
            destination = (target / Path(*relative.parts)).resolve()
            try:
                destination.relative_to(target)
            except ValueError:
                raise RuntimeError(f"Restore path escapes target: {member}")
            if destination.exists() and not overwrite:
                raise RuntimeError(f"Restore target exists; pass --overwrite to replace: {destination}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, destination.open("wb") as target_file:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    target_file.write(chunk)
            restored += 1

    return {
        "ok": True,
        "archive_path": str(archive_path),
        "target": str(target),
        "restored_files": restored,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pack, verify, or restore preservation storage backups.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    pack = subparsers.add_parser("pack", help="Create a ZIP backup of preservation storage.")
    pack.add_argument("--root", default=str(DEFAULT_ROOT), help="Storage root to pack.")
    pack.add_argument("--output", default=None, help="Output ZIP path.")

    verify = subparsers.add_parser("verify", help="Verify a ZIP backup.")
    verify.add_argument("archive", help="Backup ZIP path.")

    restore = subparsers.add_parser("restore", help="Restore a ZIP backup into a target directory.")
    restore.add_argument("archive", help="Backup ZIP path.")
    restore.add_argument("--target", default=".", help="Directory to restore into.")
    restore.add_argument("--overwrite", action="store_true", help="Allow replacing existing files.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "pack":
            result = pack_archive(Path(args.root), Path(args.output) if args.output else None)
        elif args.command == "verify":
            result = verify_archive(Path(args.archive))
        else:
            result = restore_archive(Path(args.archive), Path(args.target), args.overwrite)
    except Exception as exc:
        print(f"backup_archive: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
