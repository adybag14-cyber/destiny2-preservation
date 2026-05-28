from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SYSTEMD = ROOT / "deploy" / "systemd"


class SystemdUnitTests(unittest.TestCase):
    def test_catalog_unit_runs_read_only_api(self) -> None:
        unit = (SYSTEMD / "d2-preservation-api.service").read_text(encoding="utf-8")
        self.assertIn("scripts/serve_catalog.py", unit)
        self.assertIn("--host 127.0.0.1", unit)
        self.assertIn("--port 8765", unit)
        self.assertIn("--archive-index /opt/d2-preservation/storage/archive-index/latest.json", unit)
        self.assertIn("ProtectSystem=strict", unit)

    def test_cleanroom_unit_has_writable_state_path(self) -> None:
        unit = (SYSTEMD / "d2-preservation-cleanroom.service").read_text(encoding="utf-8")
        self.assertIn("scripts/serve_cleanroom.py", unit)
        self.assertIn("--world /opt/d2-preservation/data/cleanroom/world.json", unit)
        self.assertIn("--state /opt/d2-preservation/storage/cleanroom/state.json", unit)
        self.assertIn("ReadWritePaths=/opt/d2-preservation/storage/cleanroom", unit)
        self.assertIn("ProtectSystem=strict", unit)

    def test_refresh_unit_rebuilds_archive_index_before_healthcheck(self) -> None:
        unit = (SYSTEMD / "d2-preservation-refresh.service").read_text(encoding="utf-8")
        archive_index = unit.index("scripts/build_archive_index.py build")
        healthcheck = unit.index("scripts/healthcheck.py")
        self.assertLess(archive_index, healthcheck)


if __name__ == "__main__":
    unittest.main()
