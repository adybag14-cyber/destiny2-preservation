#!/usr/bin/env python3
"""Tiny clean-room simulation server scaffold.

This serves original local data only. It is not a Destiny 2 client-compatible
server and it does not implement Bungie protocols.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


DEFAULT_WORLD = Path("data/cleanroom/world.json")


def load_world(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"Clean-room world file does not exist: {path}")
    world = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(world, dict):
        raise RuntimeError("Clean-room world file must contain a JSON object")
    if "activities" not in world or not isinstance(world["activities"], list):
        raise RuntimeError("Clean-room world file must contain an activities array")
    return world


def activity_by_id(world: dict[str, Any], activity_id: str) -> dict[str, Any] | None:
    for activity in world.get("activities", []):
        if isinstance(activity, dict) and activity.get("id") == activity_id:
            return activity
    return None


def api_index() -> dict[str, Any]:
    return {
        "name": "Clean-room Preservation Simulation API",
        "scope": "original-data mechanics sandbox; no retail client compatibility",
        "endpoints": [
            "GET /health",
            "GET /world",
            "GET /activities",
            "GET /activities/{id}",
        ],
    }


class CleanroomHandler(BaseHTTPRequestHandler):
    server_version = "D2PreservationCleanroom/0.1"

    def do_GET(self) -> None:
        try:
            self.route_get()
        except Exception as exc:
            self.write_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def route_get(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        world: dict[str, Any] = self.server.cleanroom_world  # type: ignore[attr-defined]

        if path == "/":
            self.write_json(api_index())
            return

        if path == "/health":
            self.write_json({"ok": True})
            return

        if path == "/world":
            self.write_json(world)
            return

        if path == "/activities":
            self.write_json({"activities": world.get("activities", [])})
            return

        match = re.fullmatch(r"/activities/([^/]+)", path)
        if match:
            activity = activity_by_id(world, unquote(match.group(1)))
            if activity is None:
                self.write_json({"error": "activity not found"}, HTTPStatus.NOT_FOUND)
                return
            self.write_json(activity)
            return

        self.write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def write_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "http://localhost")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), format % args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve the clean-room simulation scaffold.")
    parser.add_argument("--world", default=str(DEFAULT_WORLD), help="Clean-room world JSON path.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host.")
    parser.add_argument("--port", type=int, default=8770, help="Bind port.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        world = load_world(Path(args.world))
    except Exception as exc:
        print(f"serve_cleanroom: {exc}", file=sys.stderr)
        return 1

    server = ThreadingHTTPServer((args.host, args.port), CleanroomHandler)
    server.cleanroom_world = world  # type: ignore[attr-defined]
    print(f"Serving clean-room world {args.world} on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

