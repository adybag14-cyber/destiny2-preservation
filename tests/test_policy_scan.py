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


policy_scan = load_script("policy_scan")


class PolicyScanTests(unittest.TestCase):
    def test_policy_scan_accepts_source_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            source = temp / "scripts" / "tool.py"
            source.parent.mkdir()
            source.write_text("print('ok')\n", encoding="utf-8")
            findings = policy_scan.scan_paths([source], temp, max_bytes=1024)
            self.assertEqual(findings, [])

    def test_policy_scan_blocks_packet_captures_and_client_assets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            pcap = temp / "research" / "packet-captures" / "session.pcapng"
            asset = temp / "storage" / "extracted-assets" / "sound.wem"
            pcap.parent.mkdir(parents=True)
            asset.parent.mkdir(parents=True)
            pcap.write_bytes(b"capture")
            asset.write_bytes(b"asset")
            findings = policy_scan.scan_paths([pcap, asset], temp, max_bytes=1024)
            rules = {(finding["path"], finding["rule"]) for finding in findings}
            self.assertIn(("research/packet-captures/session.pcapng", "denied_extension"), rules)
            self.assertIn(("research/packet-captures/session.pcapng", "denied_path_marker"), rules)
            self.assertIn(("storage/extracted-assets/sound.wem", "denied_extension"), rules)
            self.assertIn(("storage/extracted-assets/sound.wem", "denied_path_marker"), rules)

    def test_policy_scan_blocks_large_tracked_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            large = temp / "docs" / "large.md"
            large.parent.mkdir()
            large.write_bytes(b"x" * 11)
            findings = policy_scan.scan_paths([large], temp, max_bytes=10)
            self.assertEqual(findings[0]["rule"], "large_tracked_file")


if __name__ == "__main__":
    unittest.main()
