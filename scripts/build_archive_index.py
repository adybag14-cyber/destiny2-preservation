#!/usr/bin/env python3
"""Build and verify a local inventory of preserved archive artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


DEFAULT_STORAGE_ROOT = Path("storage")
DEFAULT_OUTPUT = Path("storage/archive-index/latest.json")
DEFAULT_HTML_OUTPUT = Path("storage/archive-index/latest.html")
DEFAULT_EXCLUDE_PREFIXES = ("archive-index/",)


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


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists() or not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def relpath(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def should_exclude(relative_path: str, prefixes: Iterable[str]) -> bool:
    return any(relative_path == prefix.rstrip("/") or relative_path.startswith(prefix) for prefix in prefixes)


def iter_storage_files(root: Path, exclude_prefixes: Iterable[str]) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative_path = relpath(path, root)
        if should_exclude(relative_path, exclude_prefixes):
            continue
        yield path


def safe_member_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"Unsafe archive index path: {name}")
    return path


def classify_artifact(relative_path: str) -> str:
    path = PurePosixPath(relative_path)
    parts = path.parts
    if not parts:
        return "storage_artifact"
    if parts[0] == "manifests":
        if relative_path == "manifests/latest.json":
            return "manifest_latest"
        if path.name == "snapshot.json":
            return "manifest_snapshot_metadata"
        if path.name == "manifest.json":
            return "manifest_response"
        if path.suffix.lower() == ".sqlite":
            return "manifest_world_sqlite"
        if path.suffix.lower() == ".zip":
            return "manifest_world_container"
        return "manifest_artifact"
    if parts[0] == "pages":
        if relative_path == "pages/latest.json":
            return "pages_latest"
        if path.name == "snapshot.json":
            return "page_snapshot_metadata"
        if path.suffix.lower() in {".html", ".htm"}:
            return "page_html"
        return "page_artifact"
    if parts[0] == "news":
        if relative_path == "news/latest.json":
            return "news_latest"
        if path.name == "snapshot.json":
            return "news_snapshot_metadata"
        if path.suffix.lower() == ".json":
            return "news_json"
        return "news_artifact"
    if parts[0] == "catalog":
        if path.suffix.lower() in {".sqlite", ".db"}:
            return "catalog_sqlite"
        return "catalog_artifact"
    if parts[0] == "exports":
        if path.suffix.lower() == ".zip":
            return "catalog_export_zip"
        if path.suffix.lower() in {".json", ".jsonl"}:
            return "catalog_export"
        return "catalog_export_artifact"
    if parts[0] == "integrity":
        return "integrity_ledger" if path.suffix.lower() == ".json" else "integrity_artifact"
    if parts[0] == "backups":
        return "backup_zip" if path.suffix.lower() == ".zip" else "backup_artifact"
    if parts[0] == "mirrors":
        return "static_mirror_artifact"
    if parts[0] == "cleanroom":
        return "cleanroom_state"
    if parts[0] == "downloads":
        return "download_artifact"
    return "storage_artifact"


def artifact_record(path: Path, root: Path) -> dict[str, Any]:
    relative_path = relpath(path, root)
    stat = path.stat()
    return {
        "path": relative_path,
        "role": classify_artifact(relative_path),
        "bytes": stat.st_size,
        "sha256": sha256_file(path),
    }


def snapshot_dirs(root: Path, category: str) -> list[Path]:
    base = root / category
    if not base.exists():
        return []
    return sorted(entry for entry in base.iterdir() if entry.is_dir())


def path_exists_under_storage(value: str, root: Path) -> bool:
    if not value:
        return False
    raw = Path(value)
    candidates = [raw] if raw.is_absolute() else [raw, root.parent / raw, root / raw]
    for candidate in candidates:
        try:
            candidate.resolve().relative_to(root.resolve())
        except ValueError:
            continue
        if candidate.exists():
            return True
    return False


def manifest_snapshot_summary(snapshot_path: Path, root: Path) -> dict[str, Any]:
    metadata = read_json(snapshot_path) or {}
    downloads = metadata.get("downloads") if isinstance(metadata.get("downloads"), list) else []
    downloaded_languages = []
    existing_downloads = 0
    existing_sqlite = 0
    for download in downloads:
        if not isinstance(download, dict):
            continue
        language = str(download.get("language", ""))
        if language:
            downloaded_languages.append(language)
        if path_exists_under_storage(str(download.get("path", "")), root):
            existing_downloads += 1
        extracted = download.get("extracted")
        if isinstance(extracted, dict) and path_exists_under_storage(str(extracted.get("sqlite_path", "")), root):
            existing_sqlite += 1
    return {
        "path": relpath(snapshot_path, root),
        "version": metadata.get("version"),
        "fetched_at": metadata.get("fetched_at"),
        "source_url": metadata.get("source_url"),
        "available_languages": metadata.get("available_languages", []),
        "downloads": len(downloads),
        "downloaded_languages": sorted(downloaded_languages),
        "existing_downloads": existing_downloads,
        "existing_sqlite": existing_sqlite,
    }


def page_snapshot_summary(snapshot_path: Path, root: Path) -> dict[str, Any]:
    metadata = read_json(snapshot_path) or {}
    pages = metadata.get("pages") if isinstance(metadata.get("pages"), list) else []
    existing_pages = 0
    urls = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        url = str(page.get("url", ""))
        if url:
            urls.append(url)
        if path_exists_under_storage(str(page.get("path", "")), root):
            existing_pages += 1
    return {
        "path": relpath(snapshot_path, root),
        "snapshot_dir": metadata.get("snapshot_dir"),
        "source_list": metadata.get("source_list"),
        "pages": len(pages),
        "existing_pages": existing_pages,
        "urls": urls,
    }


def news_snapshot_summary(snapshot_path: Path, root: Path) -> dict[str, Any]:
    metadata = read_json(snapshot_path) or {}
    return {
        "path": relpath(snapshot_path, root),
        "fetched_at": metadata.get("fetched_at"),
        "source_url": metadata.get("source_url"),
        "response_path": metadata.get("path"),
        "response_exists": path_exists_under_storage(str(metadata.get("path", "")), root),
        "bytes": metadata.get("bytes"),
        "sha256": metadata.get("sha256"),
        "error_code": metadata.get("error_code"),
        "error_status": metadata.get("error_status"),
    }


def collect_snapshots(root: Path) -> dict[str, Any]:
    manifest_snapshots = [
        manifest_snapshot_summary(directory / "snapshot.json", root)
        for directory in snapshot_dirs(root, "manifests")
        if (directory / "snapshot.json").exists()
    ]
    page_snapshots = [
        page_snapshot_summary(directory / "snapshot.json", root)
        for directory in snapshot_dirs(root, "pages")
        if (directory / "snapshot.json").exists()
    ]
    news_snapshots = [
        news_snapshot_summary(directory / "snapshot.json", root)
        for directory in snapshot_dirs(root, "news")
        if (directory / "snapshot.json").exists()
    ]
    return {
        "manifests": manifest_snapshots,
        "pages": page_snapshots,
        "news": news_snapshots,
    }


def latest_metadata(root: Path) -> dict[str, Any]:
    manifest = read_json(root / "manifests" / "latest.json") or {}
    pages = read_json(root / "pages" / "latest.json") or {}
    news = read_json(root / "news" / "latest.json") or {}
    return {
        "manifest_version": manifest.get("version"),
        "manifest_fetched_at": manifest.get("fetched_at"),
        "page_snapshot_dir": pages.get("snapshot_dir"),
        "news_fetched_at": news.get("fetched_at"),
    }


def build_index(root: Path, output: Path, html_output: Path | None, exclude_prefixes: Iterable[str]) -> dict[str, Any]:
    if not root.exists():
        raise RuntimeError(f"Storage root does not exist: {root}")
    root = root.resolve()
    artifacts = [artifact_record(path, root) for path in iter_storage_files(root, exclude_prefixes)]
    roles = dict(sorted(Counter(artifact["role"] for artifact in artifacts).items()))
    index = {
        "schema_version": 1,
        "created_at": utc_now_iso(),
        "storage_root": str(root),
        "exclude_prefixes": list(exclude_prefixes),
        "summary": {
            "artifact_count": len(artifacts),
            "total_bytes": sum(int(artifact["bytes"]) for artifact in artifacts),
            "roles": roles,
        },
        "latest": latest_metadata(root),
        "snapshots": collect_snapshots(root),
        "artifacts": artifacts,
    }
    write_json(output, index)
    if html_output is not None:
        write_index_html(html_output, index)
    return index


def write_index_html(path: Path, index: dict[str, Any]) -> None:
    roles = "".join(
        f"<li>{escape(str(role))}: {int(count)}</li>"
        for role, count in index["summary"]["roles"].items()
    )
    rows = []
    for artifact in index["artifacts"]:
        rows.append(
            "<tr>"
            f"<td>{escape(str(artifact['role']))}</td>"
            f"<td>{escape(str(artifact['path']))}</td>"
            f"<td>{int(artifact['bytes'])}</td>"
            f"<td><code>{escape(str(artifact['sha256']))}</code></td>"
            "</tr>"
        )
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Destiny 2 Preservation Archive Index</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 2rem; line-height: 1.45; color: #1b1f24; }}
    code {{ word-break: break-all; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #d0d7de; padding: 0.5rem; text-align: left; vertical-align: top; }}
    th {{ background: #f6f8fa; }}
  </style>
</head>
<body>
  <h1>Destiny 2 Preservation Archive Index</h1>
  <p>Created at: {escape(str(index["created_at"]))}</p>
  <p>Artifacts: {int(index["summary"]["artifact_count"])}. Total bytes: {int(index["summary"]["total_bytes"])}.</p>
  <h2>Roles</h2>
  <ul>{roles}</ul>
  <h2>Artifacts</h2>
  <table>
    <thead><tr><th>Role</th><th>Path</th><th>Bytes</th><th>SHA-256</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</body>
</html>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")


def verify_index(root: Path, index_path: Path) -> dict[str, Any]:
    if not index_path.exists():
        raise RuntimeError(f"Archive index does not exist: {index_path}")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    root = root.resolve()
    missing = []
    mismatched = []
    checked = 0
    for artifact in index.get("artifacts", []):
        relative_path = str(artifact.get("path", ""))
        safe_member_path(relative_path)
        path = (root / relative_path).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            mismatched.append({"path": relative_path, "error": "path escapes storage root"})
            continue
        if not path.exists() or not path.is_file():
            missing.append(relative_path)
            continue
        actual_bytes = path.stat().st_size
        actual_sha256 = sha256_file(path)
        if actual_bytes != int(artifact.get("bytes", -1)) or actual_sha256 != artifact.get("sha256"):
            mismatched.append(
                {
                    "path": relative_path,
                    "expected_bytes": artifact.get("bytes"),
                    "actual_bytes": actual_bytes,
                    "expected_sha256": artifact.get("sha256"),
                    "actual_sha256": actual_sha256,
                }
            )
        checked += 1
    return {
        "ok": not missing and not mismatched and checked == len(index.get("artifacts", [])),
        "index_path": str(index_path),
        "checked": checked,
        "expected_artifacts": len(index.get("artifacts", [])),
        "missing": missing,
        "mismatched": mismatched,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build or verify the local archive inventory index.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="Build an archive inventory index.")
    build.add_argument("--storage-root", default=str(DEFAULT_STORAGE_ROOT), help="Storage root to inventory.")
    build.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output JSON index path.")
    build.add_argument("--html-output", default=str(DEFAULT_HTML_OUTPUT), help="Output HTML index path.")
    build.add_argument("--no-html", action="store_true", help="Do not write an HTML companion index.")
    build.add_argument(
        "--exclude-prefix",
        action="append",
        default=list(DEFAULT_EXCLUDE_PREFIXES),
        help="Relative storage prefix to exclude. May be repeated.",
    )

    verify = subparsers.add_parser("verify", help="Verify artifacts listed in an archive inventory index.")
    verify.add_argument("--storage-root", default=str(DEFAULT_STORAGE_ROOT), help="Storage root to verify.")
    verify.add_argument("--index", default=str(DEFAULT_OUTPUT), help="Archive index JSON path.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "build":
            result = build_index(
                root=Path(args.storage_root),
                output=Path(args.output),
                html_output=None if args.no_html else Path(args.html_output),
                exclude_prefixes=args.exclude_prefix,
            )
        else:
            result = verify_index(Path(args.storage_root), Path(args.index))
    except Exception as exc:
        print(f"build_archive_index: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
