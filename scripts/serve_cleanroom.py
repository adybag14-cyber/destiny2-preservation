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

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from cleanroom_state import (  # noqa: E402
    DEFAULT_STATE,
    StateStore,
    activity_by_id,
    complete_session,
    create_profile,
    profile_by_id,
    session_by_id,
    start_session,
    state_summary,
    validate_world,
)

DEFAULT_WORLD = Path("data/cleanroom/world.json")


def load_world(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"Clean-room world file does not exist: {path}")
    world = json.loads(path.read_text(encoding="utf-8"))
    validate_world(world)
    return world


def api_index() -> dict[str, Any]:
    return {
        "name": "Clean-room Preservation Simulation API",
        "scope": "original-data mechanics sandbox; no retail client compatibility",
        "endpoints": [
            "GET /health",
            "GET /metrics",
            "GET /world",
            "GET /activities",
            "GET /activities/{id}",
            "GET /state",
            "GET /profiles",
            "GET /profiles/{id}",
            "GET /profiles/{id}/inventory",
            "GET /sessions",
            "GET /sessions/{id}",
            "POST /profiles",
            "POST /profiles/{id}/sessions",
            "POST /sessions/{id}/complete",
        ],
    }


def metric_line(name: str, value: int | float, description: str) -> list[str]:
    return [
        f"# HELP {name} {description}",
        f"# TYPE {name} gauge",
        f"{name} {value}",
    ]


def cleanroom_metrics(world: dict[str, Any], state: dict[str, Any]) -> str:
    sessions = [session for session in state.get("sessions", []) if isinstance(session, dict)]
    active_sessions = sum(1 for session in sessions if session.get("status") == "active")
    completed_sessions = sum(1 for session in sessions if session.get("status") == "completed")
    lines: list[str] = []
    lines.extend(
        metric_line(
            "d2_cleanroom_world_activities",
            len(world.get("activities", [])),
            "Original clean-room activities available in the local world.",
        )
    )
    lines.extend(
        metric_line(
            "d2_cleanroom_world_items",
            len(world.get("items", [])),
            "Original clean-room items available in the local world.",
        )
    )
    lines.extend(
        metric_line(
            "d2_cleanroom_profiles",
            len(state.get("profiles", [])),
            "Local clean-room simulation profiles.",
        )
    )
    lines.extend(
        metric_line(
            "d2_cleanroom_sessions",
            len(sessions),
            "Local clean-room simulation sessions.",
        )
    )
    lines.extend(
        metric_line(
            "d2_cleanroom_sessions_active",
            active_sessions,
            "Active local clean-room simulation sessions.",
        )
    )
    lines.extend(
        metric_line(
            "d2_cleanroom_sessions_completed",
            completed_sessions,
            "Completed local clean-room simulation sessions.",
        )
    )
    lines.extend(
        metric_line(
            "d2_cleanroom_events",
            len(state.get("events", [])),
            "Local clean-room simulation event log entries.",
        )
    )
    return "\n".join(lines) + "\n"


class CleanroomHandler(BaseHTTPRequestHandler):
    server_version = "D2PreservationCleanroom/0.1"

    def do_GET(self) -> None:
        try:
            self.route_get()
        except RuntimeError as exc:
            self.write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self.write_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        try:
            self.route_post()
        except RuntimeError as exc:
            self.write_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self.write_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def route_get(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        world: dict[str, Any] = self.server.cleanroom_world  # type: ignore[attr-defined]
        store: StateStore = self.server.cleanroom_store  # type: ignore[attr-defined]

        if path == "/":
            self.write_json(api_index())
            return

        if path == "/health":
            self.write_json({"ok": True})
            return

        if path == "/metrics":
            self.write_text(
                cleanroom_metrics(world, store.load()),
                "text/plain; version=0.0.4; charset=utf-8",
            )
            return

        if path == "/world":
            self.write_json(world)
            return

        if path == "/activities":
            self.write_json({"activities": world.get("activities", [])})
            return

        if path == "/state":
            self.write_json({"state": state_summary(store.load())})
            return

        if path == "/profiles":
            self.write_json({"profiles": store.load().get("profiles", [])})
            return

        match = re.fullmatch(r"/profiles/([^/]+)", path)
        if match:
            state = store.load()
            profile = profile_by_id(state, unquote(match.group(1)))
            if profile is None:
                self.write_json({"error": "profile not found"}, HTTPStatus.NOT_FOUND)
                return
            self.write_json(profile)
            return

        match = re.fullmatch(r"/profiles/([^/]+)/inventory", path)
        if match:
            state = store.load()
            profile = profile_by_id(state, unquote(match.group(1)))
            if profile is None:
                self.write_json({"error": "profile not found"}, HTTPStatus.NOT_FOUND)
                return
            self.write_json({"inventory": profile.get("inventory", [])})
            return

        if path == "/sessions":
            self.write_json({"sessions": store.load().get("sessions", [])})
            return

        match = re.fullmatch(r"/sessions/([^/]+)", path)
        if match:
            state = store.load()
            session = session_by_id(state, unquote(match.group(1)))
            if session is None:
                self.write_json({"error": "session not found"}, HTTPStatus.NOT_FOUND)
                return
            self.write_json(session)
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

    def route_post(self) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        world: dict[str, Any] = self.server.cleanroom_world  # type: ignore[attr-defined]
        store: StateStore = self.server.cleanroom_store  # type: ignore[attr-defined]
        body = self.read_json_body()

        if path == "/profiles":
            profile = store.update(lambda state: create_profile(state, str(body.get("display_name", ""))))
            self.write_json(profile, HTTPStatus.CREATED)
            return

        match = re.fullmatch(r"/profiles/([^/]+)/sessions", path)
        if match:
            profile_id = unquote(match.group(1))
            activity_id = str(body.get("activity_id", ""))
            session = store.update(lambda state: start_session(state, world, profile_id, activity_id))
            self.write_json(session, HTTPStatus.CREATED)
            return

        match = re.fullmatch(r"/sessions/([^/]+)/complete", path)
        if match:
            session_id = unquote(match.group(1))
            session = store.update(lambda state: complete_session(state, world, session_id))
            self.write_json(session)
            return

        self.write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 65536:
            raise RuntimeError("request body too large")
        if length == 0:
            return {}
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError("request body must be a JSON object")
        return payload

    def write_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "http://localhost")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def write_text(self, payload: str, content_type: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        data = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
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
    parser.add_argument("--state", default=str(DEFAULT_STATE), help="Clean-room state JSON path.")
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
    server.cleanroom_store = StateStore(Path(args.state))  # type: ignore[attr-defined]
    print(
        f"Serving clean-room world {args.world} with state {args.state} on http://{args.host}:{args.port}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
