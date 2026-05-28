#!/usr/bin/env python3
"""Original clean-room state model for local preservation experiments."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_STATE = Path("storage/cleanroom/state.json")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def default_state() -> dict[str, Any]:
    now = utc_now_iso()
    return {
        "schema_version": 1,
        "created_at": now,
        "updated_at": now,
        "sequence": 0,
        "profiles": [],
        "sessions": [],
        "events": [],
    }


def validate_world(world: dict[str, Any]) -> None:
    if not isinstance(world, dict):
        raise RuntimeError("Clean-room world file must contain a JSON object")
    if "activities" not in world or not isinstance(world["activities"], list):
        raise RuntimeError("Clean-room world file must contain an activities array")
    if "items" not in world or not isinstance(world["items"], list):
        raise RuntimeError("Clean-room world file must contain an items array")


def activity_by_id(world: dict[str, Any], activity_id: str) -> dict[str, Any] | None:
    for activity in world.get("activities", []):
        if isinstance(activity, dict) and activity.get("id") == activity_id:
            return activity
    return None


def item_by_id(world: dict[str, Any], item_id: str) -> dict[str, Any] | None:
    for item in world.get("items", []):
        if isinstance(item, dict) and item.get("id") == item_id:
            return item
    return None


def profile_by_id(state: dict[str, Any], profile_id: str) -> dict[str, Any] | None:
    for profile in state.get("profiles", []):
        if isinstance(profile, dict) and profile.get("id") == profile_id:
            return profile
    return None


def session_by_id(state: dict[str, Any], session_id: str) -> dict[str, Any] | None:
    for session in state.get("sessions", []):
        if isinstance(session, dict) and session.get("id") == session_id:
            return session
    return None


def record_event(state: dict[str, Any], event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    state["sequence"] = int(state.get("sequence", 0)) + 1
    event = {
        "sequence": state["sequence"],
        "type": event_type,
        "created_at": utc_now_iso(),
        "payload": payload,
    }
    state.setdefault("events", []).append(event)
    state["updated_at"] = event["created_at"]
    return event


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return default_state()
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise RuntimeError("Clean-room state file must contain a JSON object")
        return state

    def save(self, state: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_name(f"{self.path.name}.tmp")
        temp_path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temp_path.replace(self.path)

    def update(self, operation):
        with self._lock:
            state = self.load()
            result = operation(state)
            self.save(state)
            return result


def create_profile(state: dict[str, Any], display_name: str) -> dict[str, Any]:
    cleaned_name = display_name.strip()
    if not cleaned_name:
        raise RuntimeError("display_name is required")
    profile = {
        "id": new_id("profile"),
        "display_name": cleaned_name[:80],
        "created_at": utc_now_iso(),
        "inventory": [],
        "stats": {
            "completed_activities": 0,
            "started_activities": 0,
        },
        "progression": {
            "xp": 0,
            "power": 0,
        },
    }
    state.setdefault("profiles", []).append(profile)
    record_event(state, "profile.created", {"profile_id": profile["id"]})
    return profile


def start_session(state: dict[str, Any], world: dict[str, Any], profile_id: str, activity_id: str) -> dict[str, Any]:
    profile = profile_by_id(state, profile_id)
    if profile is None:
        raise RuntimeError(f"profile not found: {profile_id}")
    activity = activity_by_id(world, activity_id)
    if activity is None:
        raise RuntimeError(f"activity not found: {activity_id}")
    session = {
        "id": new_id("session"),
        "profile_id": profile_id,
        "activity_id": activity_id,
        "status": "active",
        "started_at": utc_now_iso(),
        "completed_at": None,
        "objectives": [
            {
                "id": objective.get("id"),
                "progress": 0,
                "target": int(objective.get("target", 1)),
                "complete": False,
            }
            for objective in activity.get("objectives", [])
            if isinstance(objective, dict)
        ],
    }
    state.setdefault("sessions", []).append(session)
    profile.setdefault("stats", {})["started_activities"] = int(profile.get("stats", {}).get("started_activities", 0)) + 1
    record_event(
        state,
        "session.started",
        {"profile_id": profile_id, "session_id": session["id"], "activity_id": activity_id},
    )
    return session


def add_inventory_item(profile: dict[str, Any], world: dict[str, Any], item_id: str, quantity: int) -> dict[str, Any]:
    if quantity <= 0:
        raise RuntimeError("quantity must be positive")
    item = item_by_id(world, item_id)
    if item is None:
        raise RuntimeError(f"item not found: {item_id}")
    for inventory_item in profile.setdefault("inventory", []):
        if inventory_item.get("item_id") == item_id:
            inventory_item["quantity"] = int(inventory_item.get("quantity", 0)) + quantity
            return inventory_item
    inventory_item = {
        "item_id": item_id,
        "display_name": item.get("display_name", item_id),
        "quantity": quantity,
    }
    profile.setdefault("inventory", []).append(inventory_item)
    return inventory_item


def complete_session(state: dict[str, Any], world: dict[str, Any], session_id: str) -> dict[str, Any]:
    session = session_by_id(state, session_id)
    if session is None:
        raise RuntimeError(f"session not found: {session_id}")
    if session.get("status") == "completed":
        return session
    profile = profile_by_id(state, str(session.get("profile_id")))
    if profile is None:
        raise RuntimeError(f"profile not found: {session.get('profile_id')}")
    activity = activity_by_id(world, str(session.get("activity_id")))
    if activity is None:
        raise RuntimeError(f"activity not found: {session.get('activity_id')}")

    for objective in session.get("objectives", []):
        objective["progress"] = int(objective.get("target", 1))
        objective["complete"] = True

    rewards = []
    inventory_slots = int(world.get("rules", {}).get("inventory_slots", 9))
    for reward in activity.get("completion_rewards", []):
        if not isinstance(reward, dict):
            continue
        item_id = str(reward.get("item_id", ""))
        quantity = int(reward.get("quantity", 1))
        existing = any(item.get("item_id") == item_id for item in profile.get("inventory", []))
        if not existing and len(profile.get("inventory", [])) >= inventory_slots:
            raise RuntimeError("inventory is full")
        inventory_item = add_inventory_item(profile, world, item_id, quantity)
        rewards.append({"item_id": item_id, "quantity": quantity, "total_quantity": inventory_item["quantity"]})

    session["status"] = "completed"
    session["completed_at"] = utc_now_iso()
    profile.setdefault("stats", {})["completed_activities"] = int(profile.get("stats", {}).get("completed_activities", 0)) + 1
    profile.setdefault("progression", {})["xp"] = int(profile.get("progression", {}).get("xp", 0)) + 100
    record_event(
        state,
        "session.completed",
        {
            "profile_id": profile["id"],
            "session_id": session_id,
            "activity_id": session["activity_id"],
            "rewards": rewards,
        },
    )
    return session


def state_summary(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": state.get("schema_version"),
        "created_at": state.get("created_at"),
        "updated_at": state.get("updated_at"),
        "sequence": state.get("sequence", 0),
        "profiles": len(state.get("profiles", [])),
        "sessions": len(state.get("sessions", [])),
        "events": len(state.get("events", [])),
    }

