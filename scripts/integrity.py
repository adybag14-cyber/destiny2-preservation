#!/usr/bin/env python3
"""Create and verify SHA-256 integrity ledgers for preservation storage."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


DEFAULT_ROOT = Path("storage")
DEFAULT_MANIFEST = Path("storage/integrity/latest.json")
DEFAULT_EXCLUDE_PREFIXES = ("archive-index/", "backups/", "cleanroom/", "integrity/", "mirrors/")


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


def relpath(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def should_exclude(relative_path: str, prefixes: Iterable[str]) -> bool:
    return any(relative_path == prefix.rstrip("/") or relative_path.startswith(prefix) for prefix in prefixes)


def iter_files(root: Path, exclude_prefixes: Iterable[str]) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative_path = relpath(path, root)
        if should_exclude(relative_path, exclude_prefixes):
            continue
        yield path


def create_manifest(root: Path, output: Path, exclude_prefixes: Iterable[str]) -> dict[str, Any]:
    if not root.exists():
        raise RuntimeError(f"Storage root does not exist: {root}")
    root = root.resolve()
    files = []
    for path in iter_files(root, exclude_prefixes):
        stat = path.stat()
        files.append(
            {
                "path": relpath(path, root),
                "bytes": stat.st_size,
                "sha256": sha256_file(path),
            }
        )

    manifest = {
        "schema_version": 1,
        "created_at": utc_now_iso(),
        "root": str(root),
        "exclude_prefixes": list(exclude_prefixes),
        "file_count": len(files),
        "total_bytes": sum(file["bytes"] for file in files),
        "files": files,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify_manifest(root: Path, manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.exists():
        raise RuntimeError(f"Integrity manifest does not exist: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = root.resolve()
    missing = []
    mismatched = []
    checked = 0
    for entry in manifest.get("files", []):
        relative_path = str(entry.get("path", ""))
        path = (root / relative_path).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            mismatched.append({"path": relative_path, "error": "path escapes storage root"})
            continue
        if not path.exists() or not path.is_file():
            missing.append(relative_path)
            continue
        stat = path.stat()
        actual_sha256 = sha256_file(path)
        if stat.st_size != int(entry.get("bytes", -1)) or actual_sha256 != entry.get("sha256"):
            mismatched.append(
                {
                    "path": relative_path,
                    "expected_bytes": entry.get("bytes"),
                    "actual_bytes": stat.st_size,
                    "expected_sha256": entry.get("sha256"),
                    "actual_sha256": actual_sha256,
                }
            )
        checked += 1

    return {
        "ok": not missing and not mismatched,
        "manifest_path": str(manifest_path),
        "checked": checked,
        "expected_files": len(manifest.get("files", [])),
        "missing": missing,
        "mismatched": mismatched,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create or verify a preservation storage integrity ledger.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create", help="Create a SHA-256 integrity ledger.")
    create.add_argument("--root", default=str(DEFAULT_ROOT), help="Storage root to hash.")
    create.add_argument("--output", default=str(DEFAULT_MANIFEST), help="Output manifest path.")
    create.add_argument(
        "--exclude-prefix",
        action="append",
        default=list(DEFAULT_EXCLUDE_PREFIXES),
        help="Relative storage prefix to exclude. May be repeated.",
    )

    verify = subparsers.add_parser("verify", help="Verify a SHA-256 integrity ledger.")
    verify.add_argument("--root", default=str(DEFAULT_ROOT), help="Storage root to verify.")
    verify.add_argument("--manifest", default=str(DEFAULT_MANIFEST), help="Integrity manifest path.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "create":
            result = create_manifest(Path(args.root), Path(args.output), args.exclude_prefix)
        else:
            result = verify_manifest(Path(args.root), Path(args.manifest))
    except Exception as exc:
        print(f"integrity: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
