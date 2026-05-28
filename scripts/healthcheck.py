#!/usr/bin/env python3
"""Validate the local preservation archive state."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


DEFAULT_MANIFEST_LATEST = Path("storage/manifests/latest.json")
DEFAULT_ARCHIVE_INDEX = Path("storage/archive-index/latest.json")
DEFAULT_CATALOG = Path("storage/catalog/catalog.sqlite")
DEFAULT_EXPORTS = Path("storage/exports")
DEFAULT_INTEGRITY_MANIFEST = Path("storage/integrity/latest.json")
DEFAULT_PAGES_LATEST = Path("storage/pages/latest.json")
DEFAULT_CLEANROOM_WORLD = Path("data/cleanroom/world.json")
DEFAULT_CLEANROOM_STATE = Path("storage/cleanroom/state.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def check_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"ok": False, "error": f"missing manifest snapshot metadata: {path}"}
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = []
    mismatched = []
    manifest_path = Path(str(data.get("manifest_path", "")))
    if not manifest_path.exists() or not manifest_path.is_file():
        missing.append(str(manifest_path))
    else:
        expected_sha256 = str(data.get("manifest_sha256", ""))
        if expected_sha256 and sha256_file(manifest_path) != expected_sha256:
            mismatched.append({"path": str(manifest_path), "field": "manifest_sha256"})
    downloads = data.get("downloads") if isinstance(data.get("downloads"), list) else []
    existing_downloads = 0
    existing_sqlite = 0
    for download in downloads:
        if not isinstance(download, dict):
            continue
        download_path = Path(str(download.get("path", "")))
        if download_path.exists() and download_path.is_file():
            existing_downloads += 1
            expected_bytes = download.get("bytes")
            expected_sha256 = str(download.get("sha256", ""))
            if (
                expected_bytes is not None
                and download_path.stat().st_size != int(expected_bytes)
                or expected_sha256
                and sha256_file(download_path) != expected_sha256
            ):
                mismatched.append({"path": str(download_path), "field": "download"})
        else:
            missing.append(str(download_path))
        extracted = download.get("extracted")
        if isinstance(extracted, dict):
            sqlite_path = Path(str(extracted.get("sqlite_path", "")))
            if sqlite_path.exists() and sqlite_path.is_file():
                existing_sqlite += 1
                expected_bytes = extracted.get("sqlite_bytes")
                expected_sha256 = str(extracted.get("sqlite_sha256", ""))
                if (
                    expected_bytes is not None
                    and sqlite_path.stat().st_size != int(expected_bytes)
                    or expected_sha256
                    and sha256_file(sqlite_path) != expected_sha256
                ):
                    mismatched.append({"path": str(sqlite_path), "field": "sqlite"})
            else:
                missing.append(str(sqlite_path))
    return {
        "ok": bool(data.get("version")) and existing_sqlite > 0 and not missing and not mismatched,
        "version": data.get("version"),
        "manifest_path": str(manifest_path),
        "manifest_sha256_ok": not any(item.get("field") == "manifest_sha256" for item in mismatched),
        "downloads": len(downloads),
        "existing_downloads": existing_downloads,
        "existing_sqlite": existing_sqlite,
        "missing": missing,
        "mismatched": mismatched,
    }


def check_archive_index(root: Path, path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"ok": False, "error": f"missing archive index: {path}"}
    data = json.loads(path.read_text(encoding="utf-8"))
    artifacts = data.get("artifacts") if isinstance(data.get("artifacts"), list) else []
    missing = []
    mismatched = []
    checked = 0
    root = root.resolve()
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            continue
        relative_path = str(artifact.get("path", ""))
        artifact_path = (root / relative_path).resolve()
        try:
            artifact_path.relative_to(root)
        except ValueError:
            mismatched.append({"path": relative_path, "error": "path escapes storage root"})
            continue
        if not artifact_path.exists() or not artifact_path.is_file():
            missing.append(relative_path)
            continue
        actual_bytes = artifact_path.stat().st_size
        actual_sha256 = sha256_file(artifact_path)
        if actual_bytes != int(artifact.get("bytes", -1)) or actual_sha256 != artifact.get("sha256"):
            mismatched.append({"path": relative_path})
        checked += 1
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    return {
        "ok": bool(artifacts) and not missing and not mismatched and checked == len(artifacts),
        "index_path": str(path),
        "checked": checked,
        "expected_artifacts": len(artifacts),
        "summary_artifacts": summary.get("artifact_count"),
        "total_bytes": summary.get("total_bytes"),
        "missing": missing,
        "mismatched": mismatched,
    }


def check_catalog(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"ok": False, "error": f"missing catalogue: {path}"}
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        definitions = conn.execute("select count(*) from definitions").fetchone()[0]
        entity_types = conn.execute("select count(distinct entity_type) from definitions").fetchone()[0]
        snapshots = conn.execute("select count(*) from snapshots").fetchone()[0]
        references = conn.execute("select count(*) from definition_references").fetchone()[0]
        resolved_references = conn.execute(
            "select count(*) from definition_references where target_entity_type != ''"
        ).fetchone()[0]
    finally:
        conn.close()
    return {
        "ok": definitions > 0 and entity_types > 0 and snapshots > 0 and references > 0,
        "definitions": definitions,
        "entity_types": entity_types,
        "references": references,
        "resolved_references": resolved_references,
        "snapshots": snapshots,
    }


def check_exports(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"ok": False, "error": f"missing exports directory: {path}"}
    bundles = [entry for entry in path.iterdir() if entry.is_dir()]
    archives = sorted(path.glob("*.zip"))
    jsonl_files = sum(1 for bundle in bundles for _ in bundle.glob("definitions/*.jsonl"))
    reference_jsonl_files = sum(1 for bundle in bundles for _ in bundle.glob("references/*.jsonl"))
    return {
        "ok": (jsonl_files > 0 and reference_jsonl_files > 0) or bool(archives),
        "bundle_dirs": len(bundles),
        "zip_archives": len(archives),
        "jsonl_files": jsonl_files,
        "reference_jsonl_files": reference_jsonl_files,
    }


def check_pages(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"ok": False, "error": f"missing page snapshot metadata: {path}"}
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = data.get("pages") if isinstance(data.get("pages"), list) else []
    existing = 0
    missing = []
    mismatched = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        page_path = Path(str(page.get("path", "")))
        if page_path.exists() and page_path.is_file():
            existing += 1
            expected_bytes = page.get("bytes")
            expected_sha256 = str(page.get("sha256", ""))
            if (
                expected_bytes is not None
                and page_path.stat().st_size != int(expected_bytes)
                or expected_sha256
                and sha256_file(page_path) != expected_sha256
            ):
                mismatched.append({"path": str(page_path)})
        else:
            missing.append(str(page_path))
    return {
        "ok": len(pages) > 0 and existing == len(pages) and not missing and not mismatched,
        "pages": len(pages),
        "existing_pages": existing,
        "missing": missing,
        "mismatched": mismatched,
    }


def check_integrity(root: Path, manifest_path: Path) -> dict[str, Any]:
    if not manifest_path.exists():
        return {"ok": False, "error": f"missing integrity manifest: {manifest_path}"}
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
            mismatched.append({"path": relative_path})
        checked += 1
    return {
        "ok": not missing and not mismatched and checked == len(manifest.get("files", [])),
        "manifest_path": str(manifest_path),
        "checked": checked,
        "expected_files": len(manifest.get("files", [])),
        "missing": missing,
        "mismatched": mismatched,
    }


def check_cleanroom(world_path: Path, state_path: Path) -> dict[str, Any]:
    if not world_path.exists():
        return {"ok": False, "error": f"missing clean-room world: {world_path}"}
    world = json.loads(world_path.read_text(encoding="utf-8"))
    activities = world.get("activities") if isinstance(world.get("activities"), list) else []
    items = world.get("items") if isinstance(world.get("items"), list) else []
    state_ok = True
    state_summary: dict[str, Any] | None = None
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state_ok = isinstance(state, dict) and isinstance(state.get("profiles", []), list)
        state_summary = {
            "profiles": len(state.get("profiles", [])),
            "sessions": len(state.get("sessions", [])),
            "events": len(state.get("events", [])),
        }
    return {
        "ok": bool(activities) and bool(items) and state_ok,
        "world_path": str(world_path),
        "activities": len(activities),
        "items": len(items),
        "state_path": str(state_path),
        "state_exists": state_path.exists(),
        "state": state_summary,
    }


def run_healthcheck(args: argparse.Namespace) -> dict[str, Any]:
    checks = {
        "manifest": check_manifest(Path(args.manifest_latest)),
        "archive_index": check_archive_index(Path(args.storage_root), Path(args.archive_index)),
        "catalog": check_catalog(Path(args.catalog)),
        "cleanroom": check_cleanroom(Path(args.cleanroom_world), Path(args.cleanroom_state)),
        "exports": check_exports(Path(args.exports_dir)),
        "integrity": check_integrity(Path(args.storage_root), Path(args.integrity_manifest)),
        "pages": check_pages(Path(args.pages_latest)),
    }
    return {
        "ok": all(check.get("ok") for check in checks.values()),
        "checks": checks,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate local preservation archive state.")
    parser.add_argument("--manifest-latest", default=str(DEFAULT_MANIFEST_LATEST))
    parser.add_argument("--archive-index", default=str(DEFAULT_ARCHIVE_INDEX))
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    parser.add_argument("--exports-dir", default=str(DEFAULT_EXPORTS))
    parser.add_argument("--storage-root", default="storage")
    parser.add_argument("--integrity-manifest", default=str(DEFAULT_INTEGRITY_MANIFEST))
    parser.add_argument("--pages-latest", default=str(DEFAULT_PAGES_LATEST))
    parser.add_argument("--cleanroom-world", default=str(DEFAULT_CLEANROOM_WORLD))
    parser.add_argument("--cleanroom-state", default=str(DEFAULT_CLEANROOM_STATE))
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = run_healthcheck(args)
    except Exception as exc:
        print(f"healthcheck: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
