from __future__ import annotations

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


build_archive_index = load_script("build_archive_index")


class ArchiveIndexTests(unittest.TestCase):
    def test_build_and_verify_archive_index(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"

            manifest_dir = storage / "manifests" / "v1"
            manifest_dir.mkdir(parents=True)
            (manifest_dir / "manifest.json").write_text('{"Response": {"version": "v1"}}\n', encoding="utf-8")
            (manifest_dir / "en-world.sqlite").write_bytes(b"sqlite")
            snapshot = {
                "version": "v1",
                "fetched_at": "2026-05-28T00:00:00+00:00",
                "source_url": "https://www.bungie.net/Platform/Destiny2/Manifest/",
                "manifest_path": str(manifest_dir / "manifest.json"),
                "available_languages": ["en"],
                "downloads": [
                    {
                        "language": "en",
                        "path": str(manifest_dir / "en-content.zip"),
                        "extracted": {"sqlite_path": str(manifest_dir / "en-world.sqlite")},
                    }
                ],
            }
            (manifest_dir / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
            (storage / "manifests" / "latest.json").write_text(json.dumps(snapshot), encoding="utf-8")

            pages_dir = storage / "pages" / "20260528T000000Z"
            pages_dir.mkdir(parents=True)
            (pages_dir / "001-page.html").write_text("<html>page</html>\n", encoding="utf-8")
            page_snapshot = {
                "snapshot_dir": str(pages_dir),
                "source_list": "sources/public-pages.txt",
                "pages": [
                    {
                        "url": "https://www.bungie.net/7/en/News/Article/example",
                        "path": str(pages_dir / "001-page.html"),
                    }
                ],
            }
            (pages_dir / "snapshot.json").write_text(json.dumps(page_snapshot), encoding="utf-8")
            (storage / "pages" / "latest.json").write_text(json.dumps(page_snapshot), encoding="utf-8")

            (storage / "exports" / "v1-en" / "definitions").mkdir(parents=True)
            (storage / "exports" / "v1-en" / "definitions" / "Items.jsonl").write_text(
                '{"name":"Fixture"}\n',
                encoding="utf-8",
            )
            (storage / "catalog").mkdir()
            (storage / "catalog" / "catalog.sqlite").write_bytes(b"catalog")
            (storage / "integrity").mkdir()
            (storage / "integrity" / "latest.json").write_text('{"files": []}\n', encoding="utf-8")
            (storage / "archive-index").mkdir()
            (storage / "archive-index" / "old.json").write_text('{"excluded": true}\n', encoding="utf-8")

            output = storage / "archive-index" / "latest.json"
            html_output = storage / "archive-index" / "latest.html"
            index = build_archive_index.build_index(
                root=storage,
                output=output,
                html_output=html_output,
                exclude_prefixes=("archive-index/",),
            )

            self.assertEqual(index["latest"]["manifest_version"], "v1")
            self.assertEqual(index["snapshots"]["manifests"][0]["existing_sqlite"], 1)
            self.assertEqual(index["snapshots"]["pages"][0]["existing_pages"], 1)
            self.assertIn("manifest_snapshot_metadata", index["summary"]["roles"])
            self.assertIn("catalog_sqlite", index["summary"]["roles"])
            self.assertTrue(output.exists())
            self.assertTrue(html_output.exists())
            self.assertFalse(any(artifact["path"].startswith("archive-index/") for artifact in index["artifacts"]))

            verified = build_archive_index.verify_index(storage, output)
            self.assertTrue(verified["ok"])
            self.assertEqual(verified["checked"], index["summary"]["artifact_count"])

    def test_verify_detects_artifact_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"
            (storage / "manifests").mkdir(parents=True)
            artifact = storage / "manifests" / "latest.json"
            artifact.write_text('{"version": "v1"}\n', encoding="utf-8")

            output = temp / "index.json"
            build_archive_index.build_index(
                root=storage,
                output=output,
                html_output=None,
                exclude_prefixes=("archive-index/",),
            )
            artifact.write_text('{"version": "v2"}\n', encoding="utf-8")

            verified = build_archive_index.verify_index(storage, output)
            self.assertFalse(verified["ok"])
            self.assertEqual(verified["mismatched"][0]["path"], "manifests/latest.json")


if __name__ == "__main__":
    unittest.main()
