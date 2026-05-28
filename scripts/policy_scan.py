#!/usr/bin/env python3
"""Scan tracked files for prohibited preservation inputs."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable


DENIED_EXTENSIONS = {
    ".bnk",
    ".cap",
    ".db",
    ".dll",
    ".dmp",
    ".dump",
    ".dylib",
    ".exe",
    ".har",
    ".pak",
    ".pcap",
    ".pcapng",
    ".sqlite",
    ".usm",
    ".wem",
}
DENIED_PATH_MARKERS = {
    "anti-cheat",
    "auth-bypass",
    "client-dumps",
    "decrypted-traffic",
    "extracted-assets",
    "memory-dumps",
    "packet-captures",
    "pcaps",
    "protocol-dumps",
    "retail-client",
}
MAX_TRACKED_BYTES = 5 * 1024 * 1024


def tracked_files(root: Path) -> list[Path]:
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=root,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError):
        return [path for path in root.rglob("*") if path.is_file() and ".git" not in path.parts]

    paths = []
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        paths.append(root / raw.decode("utf-8"))
    return paths


def path_markers(path: Path, root: Path) -> set[str]:
    relative = path.resolve().relative_to(root.resolve())
    markers = set()
    for part in relative.parts:
        lowered = part.lower()
        for marker in DENIED_PATH_MARKERS:
            if marker in lowered:
                markers.add(marker)
    return markers


def scan_paths(paths: Iterable[Path], root: Path, max_bytes: int = MAX_TRACKED_BYTES) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    root = root.resolve()
    for path in sorted(paths):
        if not path.exists() or not path.is_file():
            continue
        relative_path = path.resolve().relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix in DENIED_EXTENSIONS:
            findings.append(
                {
                    "path": relative_path,
                    "rule": "denied_extension",
                    "detail": suffix,
                }
            )

        markers = sorted(path_markers(path, root))
        if markers:
            findings.append(
                {
                    "path": relative_path,
                    "rule": "denied_path_marker",
                    "detail": markers,
                }
            )

        size = path.stat().st_size
        if size > max_bytes:
            findings.append(
                {
                    "path": relative_path,
                    "rule": "large_tracked_file",
                    "detail": {"bytes": size, "max_bytes": max_bytes},
                }
            )
    return findings


def run_scan(root: Path, max_bytes: int) -> dict[str, Any]:
    files = tracked_files(root)
    findings = scan_paths(files, root, max_bytes=max_bytes)
    return {
        "ok": not findings,
        "root": str(root.resolve()),
        "checked": len(files),
        "findings": findings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scan tracked files for prohibited preservation inputs.")
    parser.add_argument("--root", default=".", help="Repository root.")
    parser.add_argument("--max-bytes", type=int, default=MAX_TRACKED_BYTES, help="Maximum allowed tracked file size.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = run_scan(Path(args.root), max_bytes=args.max_bytes)
    except Exception as exc:
        print(f"policy_scan: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
