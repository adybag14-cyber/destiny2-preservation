#!/usr/bin/env python3
"""Archive public web pages with source metadata and checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


DEFAULT_SOURCES = Path("sources/public-pages.txt")
DEFAULT_OUTPUT_DIR = Path("storage/pages")
USER_AGENT = "destiny2-preservation-lab/0.1 (+public web archival)"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "page"


def read_sources(path: Path) -> list[str]:
    urls: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        urls.append(stripped)
    return urls


def request_page(url: str, retries: int) -> tuple[bytes, dict[str, Any]]:
    request = Request(
        url,
        headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "User-Agent": USER_AGENT,
        },
    )
    for attempt in range(retries + 1):
        try:
            with urlopen(request, timeout=60) as response:
                data = response.read()
                headers = {
                    "status": response.status,
                    "content_type": response.headers.get("Content-Type", ""),
                    "last_modified": response.headers.get("Last-Modified", ""),
                    "etag": response.headers.get("ETag", ""),
                }
                return data, headers
        except HTTPError as exc:
            if (exc.code == 429 or 500 <= exc.code <= 599) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code} while fetching {url}") from exc
        except URLError as exc:
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"Network error while fetching {url}: {exc}") from exc
    raise RuntimeError(f"Unable to fetch {url}")


def page_filename(url: str, index: int) -> str:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "index"
    name = safe_name(f"{parsed.netloc}_{path}")
    if parsed.query:
        name = f"{name}_{safe_name(parsed.query)}"
    return f"{index:03d}-{name}.html"


def archive_pages(sources_path: Path, output_dir: Path, retries: int) -> dict[str, Any]:
    urls = read_sources(sources_path)
    if not urls:
        raise RuntimeError(f"No URLs found in {sources_path}")

    snapshot_dir = output_dir / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    pages: list[dict[str, Any]] = []
    for index, url in enumerate(urls, start=1):
        fetched_at = utc_now_iso()
        data, headers = request_page(url, retries=retries)
        output_path = snapshot_dir / page_filename(url, index)
        output_path.write_bytes(data)
        pages.append(
            {
                "url": url,
                "fetched_at": fetched_at,
                "path": str(output_path),
                "bytes": len(data),
                "sha256": sha256_bytes(data),
                "response": headers,
            }
        )

    metadata = {
        "source_list": str(sources_path),
        "snapshot_dir": str(snapshot_dir),
        "page_count": len(pages),
        "pages": pages,
    }
    metadata_path = snapshot_dir / "snapshot.json"
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    latest_path = output_dir / "latest.json"
    latest_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metadata


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Archive public preservation source pages.")
    parser.add_argument("--sources", default=str(DEFAULT_SOURCES), help="Text file containing source URLs.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Output directory.")
    parser.add_argument("--retries", type=int, default=3, help="Retry count for transient failures.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = archive_pages(Path(args.sources), Path(args.output_dir), retries=args.retries)
    except Exception as exc:
        print(f"archive_pages: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

