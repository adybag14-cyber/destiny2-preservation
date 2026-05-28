#!/usr/bin/env python3
"""Build and verify static mirror bundles for offline archive hosting."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORAGE_ROOT = PROJECT_ROOT / "storage"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "storage" / "mirrors"
DEFAULT_WORLD = PROJECT_ROOT / "data" / "cleanroom" / "world.json"
MANIFEST_NAME = "mirror-manifest.json"


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "mirror"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def safe_member_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"Unsafe mirror member path: {name}")
    return path


def resolve_existing_path(value: str, storage_root: Path) -> Path | None:
    if not value:
        return None
    raw = Path(value)
    candidates = [raw] if raw.is_absolute() else [raw, storage_root.parent / raw, storage_root / raw]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def resolve_storage_artifact(value: str, storage_root: Path) -> Path | None:
    path = resolve_existing_path(value, storage_root)
    if path is None or path_under(path, storage_root) is None:
        return None
    return path


def path_under(path: Path, root: Path) -> str | None:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def role_counts(files: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for file in files:
        role = str(file["role"])
        counts[role] = counts.get(role, 0) + 1
    return dict(sorted(counts.items()))


class ArtifactCollector:
    def __init__(self, storage_root: Path, copy_files: bool) -> None:
        self.storage_root = storage_root
        self.copy_files = copy_files
        self.files: list[dict[str, Any]] = []
        self.missing_sources: list[dict[str, str]] = []
        self._source_keys: set[str] = set()
        self._dest_keys: set[str] = set()

    def add(
        self,
        path: Path | None,
        role: str,
        *,
        destination: str | None = None,
        source_url: str | None = None,
        required: bool = False,
    ) -> None:
        if path is None or not path.exists() or not path.is_file():
            if required:
                self.missing_sources.append({"role": role, "path": str(path or "")})
            return

        resolved = path.resolve()
        source_key = str(resolved)
        if source_key in self._source_keys:
            return
        self._source_keys.add(source_key)

        storage_relative = path_under(resolved, self.storage_root)
        if destination is None:
            destination = storage_relative or f"external/{safe_name(path.name)}"
        safe_member_path(destination)

        mirror_path = f"files/{destination}" if self.copy_files else None
        if mirror_path:
            safe_member_path(mirror_path)
            if mirror_path in self._dest_keys:
                raise RuntimeError(f"Duplicate mirror destination: {mirror_path}")
            self._dest_keys.add(mirror_path)

        stat = resolved.stat()
        record: dict[str, Any] = {
            "path": destination,
            "role": role,
            "source_path": str(resolved),
            "bytes": stat.st_size,
            "sha256": sha256_file(resolved),
        }
        if mirror_path:
            record["mirror_path"] = mirror_path
        if storage_relative:
            record["storage_path"] = storage_relative
        if source_url:
            record["source_url"] = source_url
        self.files.append(record)


def collect_manifest_artifacts(collector: ArtifactCollector) -> str | None:
    latest = collector.storage_root / "manifests" / "latest.json"
    metadata = read_json_if_exists(latest)
    if metadata is None:
        collector.add(latest, "manifest_metadata", required=True)
        return None

    collector.add(latest, "manifest_metadata", required=True)
    collector.add(
        resolve_storage_artifact(str(metadata.get("manifest_path", "")), collector.storage_root),
        "manifest_response",
        source_url=str(metadata.get("source_url", "")) or None,
    )
    for download in metadata.get("downloads", []):
        if not isinstance(download, dict):
            continue
        collector.add(
            resolve_storage_artifact(str(download.get("path", "")), collector.storage_root),
            "manifest_world_container",
            source_url=str(download.get("source_url", "")) or None,
        )
        extracted = download.get("extracted")
        if isinstance(extracted, dict):
            collector.add(
                resolve_storage_artifact(str(extracted.get("sqlite_path", "")), collector.storage_root),
                "manifest_world_sqlite",
            )
    return str(metadata.get("version") or "")


def collect_page_artifacts(collector: ArtifactCollector) -> None:
    latest = collector.storage_root / "pages" / "latest.json"
    metadata = read_json_if_exists(latest)
    if metadata is None:
        collector.add(latest, "page_metadata")
        return
    collector.add(latest, "page_metadata")
    for page in metadata.get("pages", []):
        if not isinstance(page, dict):
            continue
        collector.add(
            resolve_storage_artifact(str(page.get("path", "")), collector.storage_root),
            "page_html",
            source_url=str(page.get("url", "")) or None,
        )


def collect_news_artifacts(collector: ArtifactCollector) -> None:
    latest = collector.storage_root / "news" / "latest.json"
    metadata = read_json_if_exists(latest)
    if metadata is None:
        return
    collector.add(latest, "news_metadata")
    collector.add(
        resolve_storage_artifact(str(metadata.get("path", "")), collector.storage_root),
        "news_json",
        source_url=str(metadata.get("source_url", "")) or None,
    )


def latest_directory(path: Path) -> Path | None:
    directories = [entry for entry in path.iterdir() if entry.is_dir()] if path.exists() else []
    if not directories:
        return None
    return max(directories, key=lambda entry: (entry.stat().st_mtime, entry.name))


def latest_file(path: Path, pattern: str) -> Path | None:
    files = [entry for entry in path.glob(pattern) if entry.is_file()] if path.exists() else []
    if not files:
        return None
    return max(files, key=lambda entry: (entry.stat().st_mtime, entry.name))


def collect_catalog_export_artifacts(collector: ArtifactCollector) -> None:
    exports_root = collector.storage_root / "exports"
    bundle_dir = latest_directory(exports_root)
    if bundle_dir is not None:
        for path in sorted(bundle_dir.rglob("*")):
            if path.is_file():
                collector.add(path, "catalog_export")
        bundle_zip = exports_root / f"{bundle_dir.name}.zip"
        collector.add(bundle_zip, "catalog_export_zip")
        return

    bundle_zip = latest_file(exports_root, "*.zip")
    collector.add(bundle_zip, "catalog_export_zip")


def collect_archive_index_artifacts(collector: ArtifactCollector) -> None:
    archive_index_root = collector.storage_root / "archive-index"
    for filename in ("latest.json", "latest.html"):
        collector.add(archive_index_root / filename, "archive_index")


def collect_project_context(collector: ArtifactCollector, world_path: Path) -> None:
    collector.add(world_path, "cleanroom_world", destination="project/data/cleanroom/world.json")
    for relative in (
        "README.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "docs/architecture.md",
        "docs/clean-room-server.md",
        "docs/legal-boundaries.md",
        "docs/roadmap.md",
        "docs/runbook-linux.md",
        "docs/static-mirror.md",
    ):
        collector.add(PROJECT_ROOT / relative, "project_documentation", destination=f"project/{relative}")


def collect_artifacts(
    storage_root: Path,
    world_path: Path,
    copy_files: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, str]], str | None]:
    collector = ArtifactCollector(storage_root.resolve(), copy_files=copy_files)
    version = collect_manifest_artifacts(collector)
    collect_archive_index_artifacts(collector)
    collect_catalog_export_artifacts(collector)
    collect_page_artifacts(collector)
    collect_news_artifacts(collector)
    collector.add(storage_root / "integrity" / "latest.json", "integrity_ledger")
    collect_project_context(collector, world_path)
    return collector.files, collector.missing_sources, version


def copy_artifacts(mirror_dir: Path, files: list[dict[str, Any]]) -> None:
    for file in files:
        mirror_path = file.get("mirror_path")
        if not mirror_path:
            continue
        member = safe_member_path(str(mirror_path))
        destination = (mirror_dir / Path(*member.parts)).resolve()
        try:
            destination.relative_to(mirror_dir.resolve())
        except ValueError:
            raise RuntimeError(f"Mirror copy path escapes output directory: {mirror_path}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(str(file["source_path"])), destination)
        if destination.stat().st_size != int(file["bytes"]) or sha256_file(destination) != file["sha256"]:
            raise RuntimeError(f"Copied artifact failed checksum verification: {mirror_path}")


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_index(path: Path, manifest: dict[str, Any]) -> None:
    rows = []
    for file in manifest["files"]:
        link = escape(str(file.get("mirror_path") or file["path"]))
        label = escape(str(file["path"]))
        if file.get("mirror_path"):
            path_html = f'<a href="{link}">{label}</a>'
        else:
            path_html = label
        rows.append(
            "<tr>"
            f"<td>{escape(str(file['role']))}</td>"
            f"<td>{path_html}</td>"
            f"<td>{int(file['bytes'])}</td>"
            f"<td><code>{escape(str(file['sha256']))}</code></td>"
            "</tr>"
        )

    role_items = "".join(
        f"<li>{escape(role)}: {count}</li>" for role, count in manifest["roles"].items()
    )
    missing = ""
    if manifest["missing_sources"]:
        items = "".join(
            f"<li>{escape(entry['role'])}: {escape(entry['path'])}</li>"
            for entry in manifest["missing_sources"]
        )
        missing = f"<h2>Missing Optional Sources</h2><ul>{items}</ul>"

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Destiny 2 Preservation Static Mirror</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 2rem; line-height: 1.45; color: #1b1f24; }}
    code {{ word-break: break-all; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #d0d7de; padding: 0.5rem; text-align: left; vertical-align: top; }}
    th {{ background: #f6f8fa; }}
    .notice {{ border-left: 4px solid #0969da; padding: 0.75rem 1rem; background: #f6f8fa; }}
  </style>
</head>
<body>
  <h1>Destiny 2 Preservation Static Mirror</h1>
  <p class="notice">This mirror contains public archive metadata, catalogue exports, documentation, and original clean-room data. It is not a Destiny 2 private server and does not include Bungie client assets, protocol implementations, authentication bypasses, or anti-cheat circumvention.</p>
  <p>Created at: {escape(str(manifest["created_at"]))}</p>
  <p>Files: {int(manifest["file_count"])}. Total bytes: {int(manifest["total_bytes"])}.</p>
  <p><a href="{MANIFEST_NAME}">Download the checksum manifest</a>.</p>
  <h2>Contents</h2>
  <ul>{role_items}</ul>
  {missing}
  <h2>Files</h2>
  <table>
    <thead><tr><th>Role</th><th>Path</th><th>Bytes</th><th>SHA-256</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")


def build_mirror(
    storage_root: Path,
    output_dir: Path,
    world_path: Path,
    name: str | None,
    copy_files: bool,
    overwrite: bool,
) -> dict[str, Any]:
    if not storage_root.exists():
        raise RuntimeError(f"Storage root does not exist: {storage_root}")

    files, missing_sources, version = collect_artifacts(storage_root, world_path, copy_files=copy_files)
    if not files:
        raise RuntimeError("No archive artifacts were found to mirror")

    mirror_name = safe_name(name or f"{utc_stamp()}-{version or 'archive'}")
    output_root = output_dir.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    mirror_dir = (output_root / mirror_name).resolve()
    try:
        mirror_dir.relative_to(output_root)
    except ValueError:
        raise RuntimeError(f"Mirror output escapes output directory: {mirror_dir}")

    if mirror_dir.exists():
        if not overwrite:
            raise RuntimeError(f"Mirror output already exists: {mirror_dir}")
        shutil.rmtree(mirror_dir)
    mirror_dir.mkdir(parents=True)

    files = sorted(files, key=lambda file: (str(file["role"]), str(file["path"])))
    if copy_files:
        copy_artifacts(mirror_dir, files)

    manifest = {
        "schema_version": 1,
        "created_at": utc_now_iso(),
        "source_storage": str(storage_root.resolve()),
        "mirror_dir": str(mirror_dir),
        "copy_files": copy_files,
        "version": version,
        "file_count": len(files),
        "total_bytes": sum(int(file["bytes"]) for file in files),
        "roles": role_counts(files),
        "missing_sources": missing_sources,
        "files": files,
    }
    write_json(mirror_dir / MANIFEST_NAME, manifest)
    write_index(mirror_dir / "index.html", manifest)
    write_json(output_root / "latest.json", {"mirror_dir": str(mirror_dir), **manifest})

    verify = verify_mirror(mirror_dir) if copy_files else {"ok": True, "checked": 0, "missing": [], "mismatched": []}
    return {
        "ok": verify["ok"],
        "mirror_dir": str(mirror_dir),
        "manifest_path": str(mirror_dir / MANIFEST_NAME),
        "index_path": str(mirror_dir / "index.html"),
        "file_count": len(files),
        "total_bytes": manifest["total_bytes"],
        "missing_sources": missing_sources,
        "verify": verify,
    }


def verify_mirror(mirror_dir: Path) -> dict[str, Any]:
    manifest_path = mirror_dir / MANIFEST_NAME
    if not manifest_path.exists():
        raise RuntimeError(f"Mirror manifest does not exist: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing = []
    mismatched = []
    checked = 0
    for file in manifest.get("files", []):
        mirror_path = file.get("mirror_path")
        if not mirror_path:
            continue
        member = safe_member_path(str(mirror_path))
        path = (mirror_dir / Path(*member.parts)).resolve()
        try:
            path.relative_to(mirror_dir.resolve())
        except ValueError:
            mismatched.append({"path": mirror_path, "error": "path escapes mirror directory"})
            continue
        if not path.exists() or not path.is_file():
            missing.append(str(mirror_path))
            continue
        actual_size = path.stat().st_size
        actual_sha256 = sha256_file(path)
        if actual_size != int(file.get("bytes", -1)) or actual_sha256 != file.get("sha256"):
            mismatched.append(
                {
                    "path": mirror_path,
                    "expected_bytes": file.get("bytes"),
                    "actual_bytes": actual_size,
                    "expected_sha256": file.get("sha256"),
                    "actual_sha256": actual_sha256,
                }
            )
        checked += 1

    return {
        "ok": not missing and not mismatched,
        "mirror_dir": str(mirror_dir),
        "checked": checked,
        "expected_files": sum(1 for file in manifest.get("files", []) if file.get("mirror_path")),
        "missing": missing,
        "mismatched": mismatched,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build or verify a static preservation mirror.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="Build a static mirror bundle.")
    build.add_argument("--storage-root", default=str(DEFAULT_STORAGE_ROOT), help="Storage root to mirror.")
    build.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Directory for mirror bundles.")
    build.add_argument("--world", default=str(DEFAULT_WORLD), help="Clean-room world JSON to include.")
    build.add_argument("--name", default=None, help="Mirror directory name. Defaults to timestamp plus manifest version.")
    build.add_argument("--no-copy", dest="copy_files", action="store_false", help="Only write the manifest and index.")
    build.set_defaults(copy_files=True)
    build.add_argument("--overwrite", action="store_true", help="Replace an existing mirror with the same name.")

    verify = subparsers.add_parser("verify", help="Verify copied mirror files against the checksum manifest.")
    verify.add_argument("mirror_dir", help="Mirror directory containing mirror-manifest.json.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "build":
            result = build_mirror(
                storage_root=Path(args.storage_root),
                output_dir=Path(args.output_dir),
                world_path=Path(args.world),
                name=args.name,
                copy_files=args.copy_files,
                overwrite=args.overwrite,
            )
        else:
            result = verify_mirror(Path(args.mirror_dir))
    except Exception as exc:
        print(f"build_static_mirror: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
