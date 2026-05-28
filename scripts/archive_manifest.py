#!/usr/bin/env python3
"""Archive the public Destiny 2 manifest metadata from Bungie.net.

This script only uses official public HTTP endpoints. It does not interact with
the game client, authentication flows, game servers, anti-cheat, or live traffic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


BUNGIE_ROOT = "https://www.bungie.net"
MANIFEST_URL = f"{BUNGIE_ROOT}/Platform/Destiny2/Manifest/"
USER_AGENT = "destiny2-preservation-lab/0.1 (+local archival)"
SQLITE_MAGIC = b"SQLite format 3\x00"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "unknown"


def request_bytes(
    url: str,
    api_key: str | None = None,
    retries: int = 2,
    retry_delay: float = 2.0,
) -> bytes:
    headers = {
        "Accept": "application/json,application/octet-stream;q=0.9,*/*;q=0.8",
        "User-Agent": USER_AGENT,
    }
    if api_key:
        headers["X-API-Key"] = api_key

    request = Request(url, headers=headers)
    for attempt in range(retries + 1):
        try:
            with urlopen(request, timeout=60) as response:
                return response.read()
        except HTTPError as exc:
            retryable = exc.code == 429 or 500 <= exc.code <= 599
            if retryable and attempt < retries:
                time.sleep(retry_delay * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code} while fetching {url}") from exc
        except URLError as exc:
            if attempt < retries:
                time.sleep(retry_delay * (attempt + 1))
                continue
            raise RuntimeError(f"Network error while fetching {url}: {exc}") from exc

    raise RuntimeError(f"Unable to fetch {url}")


def request_json(url: str, api_key: str | None = None, retries: int = 2) -> dict[str, Any]:
    data = request_bytes(url, api_key=api_key, retries=retries)
    try:
        parsed = json.loads(data.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON from {url}") from exc

    error_code = parsed.get("ErrorCode")
    if error_code not in (1, 200, None):
        status = parsed.get("ErrorStatus", "unknown")
        message = parsed.get("Message", "")
        raise RuntimeError(f"Bungie API returned ErrorCode={error_code} {status}: {message}")
    return parsed


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def manifest_paths(manifest: dict[str, Any]) -> dict[str, str]:
    response = manifest.get("Response") or {}
    paths = response.get("mobileWorldContentPaths") or {}
    if not isinstance(paths, dict):
        return {}
    return {str(language): str(path) for language, path in paths.items()}


def extract_sqlite_if_zip(archive_path: Path, snapshot_dir: Path, language: str) -> dict[str, Any]:
    if not zipfile.is_zipfile(archive_path):
        with archive_path.open("rb") as handle:
            first_bytes = handle.read(len(SQLITE_MAGIC))
        return {
            "container": "raw",
            "sqlite_path": str(archive_path) if first_bytes == SQLITE_MAGIC else None,
        }

    members: list[str] = []
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            members.append(info.filename)
            with archive.open(info) as source:
                first_bytes = source.read(len(SQLITE_MAGIC))
                if first_bytes != SQLITE_MAGIC:
                    continue

                output_name = f"{safe_name(language)}-{Path(info.filename).stem}.sqlite"
                output_path = snapshot_dir / output_name
                digest = hashlib.sha256()
                bytes_written = 0
                with output_path.open("wb") as target:
                    target.write(first_bytes)
                    digest.update(first_bytes)
                    bytes_written += len(first_bytes)
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        target.write(chunk)
                        digest.update(chunk)
                        bytes_written += len(chunk)

                return {
                    "container": "zip",
                    "members": members,
                    "sqlite_path": str(output_path),
                    "sqlite_bytes": bytes_written,
                    "sqlite_sha256": digest.hexdigest(),
                }

    return {"container": "zip", "members": members, "sqlite_path": None}


def download_world_content(
    snapshot_dir: Path,
    paths: dict[str, str],
    language: str | None,
    all_languages: bool,
    api_key: str | None,
    retries: int,
) -> list[dict[str, Any]]:
    if not paths:
        raise RuntimeError("Manifest response did not include mobileWorldContentPaths")

    selected = paths if all_languages else {language or "en": paths[language or "en"]}
    downloads: list[dict[str, Any]] = []

    for lang, relative_path in selected.items():
        url = urljoin(BUNGIE_ROOT, relative_path)
        data = request_bytes(url, api_key=api_key, retries=retries)
        filename = f"{safe_name(lang)}-{Path(relative_path).name}"
        output_path = snapshot_dir / filename
        output_path.write_bytes(data)
        extracted = extract_sqlite_if_zip(output_path, snapshot_dir, lang)
        downloads.append(
            {
                "language": lang,
                "source_url": url,
                "path": str(output_path),
                "bytes": len(data),
                "sha256": sha256_bytes(data),
                "extracted": extracted,
            }
        )
    return downloads


def archive(args: argparse.Namespace) -> dict[str, Any]:
    api_key = args.api_key or os.environ.get("BUNGIE_API_KEY")
    fetched_at = utc_now_iso()
    raw_manifest = request_json(MANIFEST_URL, api_key=api_key, retries=args.retries)
    raw_bytes = json.dumps(raw_manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")

    response = raw_manifest.get("Response") or {}
    version = str(response.get("version") or f"snapshot-{int(time.time())}")
    snapshot_id = safe_name(version)
    snapshot_dir = Path(args.output_dir) / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    manifest_file = snapshot_dir / "manifest.json"
    write_json(manifest_file, raw_manifest)
    manifest_file_sha256 = sha256_file(manifest_file)

    paths = manifest_paths(raw_manifest)
    downloads: list[dict[str, Any]] = []
    if args.download_world:
        if args.language and args.language not in paths:
            languages = ", ".join(sorted(paths))
            raise RuntimeError(f"Language '{args.language}' not in manifest. Available: {languages}")
        downloads = download_world_content(
            snapshot_dir=snapshot_dir,
            paths=paths,
            language=args.language,
            all_languages=args.all_languages,
            api_key=api_key,
            retries=args.retries,
        )

    metadata = {
        "fetched_at": fetched_at,
        "source_url": MANIFEST_URL,
        "version": version,
        "manifest_path": str(manifest_file),
        "manifest_sha256": manifest_file_sha256,
        "manifest_canonical_sha256": sha256_bytes(raw_bytes),
        "available_languages": sorted(paths),
        "downloads": downloads,
    }
    write_json(snapshot_dir / "snapshot.json", metadata)
    write_json(Path(args.output_dir) / "latest.json", metadata)
    return metadata


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Archive public Destiny 2 manifest metadata.")
    parser.add_argument(
        "--output-dir",
        default="storage/manifests",
        help="Directory for versioned manifest snapshots.",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="Optional Bungie API key. The manifest endpoint is public, but a key is accepted.",
    )
    parser.add_argument(
        "--download-world",
        action="store_true",
        help="Download referenced world-content SQLite files.",
    )
    parser.add_argument(
        "--language",
        default="en",
        help="World-content language to download when --download-world is set.",
    )
    parser.add_argument(
        "--all-languages",
        action="store_true",
        help="Download every language listed in mobileWorldContentPaths.",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="Retry count for transient HTTP 429/5xx and network failures.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        metadata = archive(args)
    except Exception as exc:
        print(f"archive_manifest: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(metadata, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
