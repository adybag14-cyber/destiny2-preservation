from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


cleanroom_state = load_script("cleanroom_state")
serve_cleanroom = load_script("serve_cleanroom")


class CleanroomStateTests(unittest.TestCase):
    def test_profile_session_completion_persists_original_state(self) -> None:
        world = serve_cleanroom.load_world(ROOT / "data" / "cleanroom" / "world.json")
        state = cleanroom_state.default_state()

        profile = cleanroom_state.create_profile(state, "Local Archivist")
        session = cleanroom_state.start_session(state, world, profile["id"], "range-001")
        completed = cleanroom_state.complete_session(state, world, session["id"])

        self.assertEqual(completed["status"], "completed")
        self.assertEqual(profile["stats"]["started_activities"], 1)
        self.assertEqual(profile["stats"]["completed_activities"], 1)
        self.assertEqual(profile["progression"]["xp"], 100)
        inventory = {item["item_id"]: item["quantity"] for item in profile["inventory"]}
        self.assertEqual(inventory["range-calibrator"], 1)
        self.assertEqual(inventory["archive-token"], 3)
        self.assertEqual([event["type"] for event in state["events"]], [
            "profile.created",
            "session.started",
            "session.completed",
        ])

    def test_state_store_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = cleanroom_state.StateStore(path)

            profile = store.update(lambda state: cleanroom_state.create_profile(state, "Round Trip"))
            loaded = store.load()

            self.assertEqual(loaded["profiles"][0]["id"], profile["id"])
            self.assertEqual(loaded["profiles"][0]["display_name"], "Round Trip")
            self.assertEqual(loaded["sequence"], 1)

    def test_invalid_activity_is_rejected(self) -> None:
        world = serve_cleanroom.load_world(ROOT / "data" / "cleanroom" / "world.json")
        state = cleanroom_state.default_state()
        profile = cleanroom_state.create_profile(state, "Local Archivist")

        with self.assertRaises(RuntimeError):
            cleanroom_state.start_session(state, world, profile["id"], "missing-activity")


if __name__ == "__main__":
    unittest.main()

