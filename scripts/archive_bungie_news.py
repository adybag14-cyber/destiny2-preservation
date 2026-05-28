#!/usr/bin/env python3
"""Archive Bungie.net news feed JSON when a Bungie API key is available."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BUNGIE_ROOT = "https://www.bungie.net"
DEFAULT_OUTPUT_DIR = Path("storage/news")
USER_AGENT = "destiny2-preservation-lab/0.1 (+public news archival)"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request_json(url: str, api_key: str, retries: int) -> tuple[dict[str, Any], bytes]:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "X-API-Key": api_key,
        },
    )
    for attempt in range(retries + 1):
        try:
            with urlopen(request, timeout=60) as response:
                data = response.read()
                parsed = json.loads(data.decode("utf-8"))
                if not isinstance(parsed, dict):
                    raise RuntimeError("Bungie news API returned non-object JSON")
                return parsed, data
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if (exc.code == 429 or 500 <= exc.code <= 599) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code} while fetching {url}: {body}") from exc
        except URLError as exc:
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"Network error while fetching {url}: {exc}") from exc
    raise RuntimeError(f"Unable to fetch {url}")


def news_url(page_token: str, include_body: bool, category_filter: str | None) -> str:
    query: dict[str, str] = {"includebody": "true" if include_body else "false"}
    if category_filter:
        query["categoryfilter"] = category_filter
    return f"{BUNGIE_ROOT}/Platform/Content/Rss/NewsArticles/{page_token}/?{urlencode(query)}"


def archive_news(args: argparse.Namespace) -> dict[str, Any]:
    api_key = args.api_key or os.environ.get("BUNGIE_API_KEY")
    if not api_key:
        raise RuntimeError("BUNGIE_API_KEY is required for the Bungie news RSS API")

    url = news_url(args.page_token, args.include_body, args.category_filter)
    fetched_at = utc_now_iso()
    payload, raw = request_json(url, api_key=api_key, retries=args.retries)

    snapshot_dir = Path(args.output_dir) / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    response_path = snapshot_dir / f"news-page-{args.page_token}.json"
    response_path.write_bytes(raw)

    metadata = {
        "fetched_at": fetched_at,
        "source_url": url,
        "path": str(response_path),
        "bytes": len(raw),
        "sha256": sha256_bytes(raw),
        "error_code": payload.get("ErrorCode"),
        "error_status": payload.get("ErrorStatus"),
        "message": payload.get("Message"),
    }
    metadata_path = snapshot_dir / "snapshot.json"
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    latest_path = Path(args.output_dir) / "latest.json"
    latest_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metadata


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Archive Bungie.net news feed JSON.")
    parser.add_argument("--api-key", default=None, help="Bungie API key. Defaults to BUNGIE_API_KEY.")
    parser.add_argument("--page-token", default="0", help="Zero-based Bungie news page token.")
    parser.add_argument("--category-filter", default=None, help="Optional Bungie news category filter.")
    parser.add_argument("--no-body", dest="include_body", action="store_false", help="Do not include article bodies.")
    parser.set_defaults(include_body=True)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Output directory.")
    parser.add_argument("--retries", type=int, default=3, help="Retry count for transient failures.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = archive_news(args)
    except Exception as exc:
        print(f"archive_bungie_news: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

