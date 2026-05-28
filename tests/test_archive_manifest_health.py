from __future__ import annotations

import argparse
import importlib.util
import json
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


archive_manifest = load_script("archive_manifest")
healthcheck = load_script("healthcheck")


class ArchiveManifestHealthTests(unittest.TestCase):
    def test_archive_manifest_hashes_stored_manifest_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            original_request_json = archive_manifest.request_json
            try:
                archive_manifest.request_json = lambda url, api_key=None, retries=2: {
                    "ErrorCode": 1,
                    "Response": {
                        "version": "fixture-version",
                        "mobileWorldContentPaths": {"en": "/common/destiny2_content/sqlite/en.zip"},
                    },
                }
                result = archive_manifest.archive(
                    argparse.Namespace(
                        api_key=None,
                        retries=0,
                        output_dir=str(temp / "manifests"),
                        download_world=False,
                        language="en",
                        all_languages=False,
                    )
                )
            finally:
                archive_manifest.request_json = original_request_json

            manifest_path = Path(result["manifest_path"])
            self.assertEqual(result["manifest_sha256"], archive_manifest.sha256_file(manifest_path))
            self.assertIn("manifest_canonical_sha256", result)
            latest = json.loads((temp / "manifests" / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(latest["manifest_sha256"], archive_manifest.sha256_file(manifest_path))

    def test_healthcheck_verifies_manifest_snapshot_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            manifest_file = temp / "manifest.json"
            manifest_file.write_text('{"Response":{"version":"v1"}}\n', encoding="utf-8")
            world_zip = temp / "en.zip"
            world_zip.write_bytes(b"zip bytes")
            sqlite_file = temp / "en.sqlite"
            sqlite_file.write_bytes(b"sqlite bytes")
            snapshot = {
                "version": "v1",
                "fetched_at": "2026-05-28T00:00:00+00:00",
                "source_url": "https://www.bungie.net/Platform/Destiny2/Manifest/",
                "manifest_path": str(manifest_file),
                "manifest_sha256": healthcheck.sha256_file(manifest_file),
                "downloads": [
                    {
                        "language": "en",
                        "path": str(world_zip),
                        "bytes": world_zip.stat().st_size,
                        "sha256": healthcheck.sha256_file(world_zip),
                        "extracted": {
                            "sqlite_path": str(sqlite_file),
                            "sqlite_bytes": sqlite_file.stat().st_size,
                            "sqlite_sha256": healthcheck.sha256_file(sqlite_file),
                        },
                    }
                ],
            }
            snapshot_path = temp / "snapshot.json"
            snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
            self.assertTrue(healthcheck.check_manifest(snapshot_path)["ok"])

            manifest_file.write_text('{"Response":{"version":"v2"}}\n', encoding="utf-8")
            result = healthcheck.check_manifest(snapshot_path)
            self.assertFalse(result["ok"])
            self.assertEqual(result["mismatched"][0]["field"], "manifest_sha256")

    def test_healthcheck_verifies_page_snapshot_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            page_file = temp / "page.html"
            page_file.write_text("<html>fixture</html>\n", encoding="utf-8")
            snapshot = {
                "pages": [
                    {
                        "url": "https://www.bungie.net/7/en/News/Article/example",
                        "path": str(page_file),
                        "bytes": page_file.stat().st_size,
                        "sha256": healthcheck.sha256_file(page_file),
                    }
                ]
            }
            snapshot_path = temp / "pages.json"
            snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
            self.assertTrue(healthcheck.check_pages(snapshot_path)["ok"])

            page_file.write_text("<html>changed</html>\n", encoding="utf-8")
            result = healthcheck.check_pages(snapshot_path)
            self.assertFalse(result["ok"])
            self.assertEqual(result["mismatched"][0]["path"], str(page_file))


if __name__ == "__main__":
    unittest.main()
