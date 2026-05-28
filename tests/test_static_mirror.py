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


build_static_mirror = load_script("build_static_mirror")


class StaticMirrorTests(unittest.TestCase):
    def test_build_and_verify_static_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"
            manifest_dir = storage / "manifests" / "test-version"
            manifest_dir.mkdir(parents=True)
            (manifest_dir / "manifest.json").write_text('{"Response": {"version": "test-version"}}\n', encoding="utf-8")
            (manifest_dir / "en-content.zip").write_bytes(b"zip bytes")
            (manifest_dir / "en-world.sqlite").write_bytes(b"sqlite bytes")
            (storage / "manifests" / "latest.json").write_text(
                json.dumps(
                    {
                        "version": "test-version",
                        "source_url": "https://www.bungie.net/Platform/Destiny2/Manifest/",
                        "manifest_path": str(manifest_dir / "manifest.json"),
                        "downloads": [
                            {
                                "source_url": "https://www.bungie.net/common/destiny2_content/sqlite/en.zip",
                                "path": str(manifest_dir / "en-content.zip"),
                                "extracted": {"sqlite_path": str(manifest_dir / "en-world.sqlite")},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            export_dir = storage / "exports" / "test-version-en"
            (export_dir / "definitions").mkdir(parents=True)
            (export_dir / "stats.json").write_text('{"definition_count": 1}\n', encoding="utf-8")
            (export_dir / "definitions" / "DestinyInventoryItemDefinition.jsonl").write_text(
                '{"name":"Fixture"}\n',
                encoding="utf-8",
            )
            (storage / "exports" / "test-version-en.zip").write_bytes(b"export zip")

            pages_dir = storage / "pages" / "20260528T000000Z"
            pages_dir.mkdir(parents=True)
            (pages_dir / "001-page.html").write_text("<html>page</html>\n", encoding="utf-8")
            (storage / "pages" / "latest.json").write_text(
                json.dumps(
                    {
                        "pages": [
                            {
                                "url": "https://www.bungie.net/7/en/News/Article/example",
                                "path": str(pages_dir / "001-page.html"),
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            (storage / "integrity").mkdir()
            (storage / "integrity" / "latest.json").write_text('{"files": []}\n', encoding="utf-8")
            world = temp / "world.json"
            world.write_text('{"world_id": "fixture"}\n', encoding="utf-8")

            result = build_static_mirror.build_mirror(
                storage_root=storage,
                output_dir=temp / "mirrors",
                world_path=world,
                name="fixture-mirror",
                copy_files=True,
                overwrite=False,
            )
            self.assertTrue(result["ok"])
            mirror_dir = Path(result["mirror_dir"])
            self.assertTrue((mirror_dir / "index.html").exists())
            self.assertTrue((mirror_dir / "mirror-manifest.json").exists())
            self.assertTrue((mirror_dir / "files" / "manifests" / "latest.json").exists())
            self.assertTrue((mirror_dir / "files" / "project" / "data" / "cleanroom" / "world.json").exists())

            manifest = json.loads((mirror_dir / "mirror-manifest.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(manifest["file_count"], 9)
            self.assertEqual(manifest["version"], "test-version")
            self.assertIn("manifest_world_sqlite", manifest["roles"])

            verified = build_static_mirror.verify_mirror(mirror_dir)
            self.assertTrue(verified["ok"])
            self.assertEqual(verified["checked"], manifest["file_count"])

    def test_verify_detects_mirror_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"
            (storage / "manifests").mkdir(parents=True)
            (storage / "manifests" / "latest.json").write_text(
                '{"version": "mutation-test", "downloads": []}\n',
                encoding="utf-8",
            )
            world = temp / "world.json"
            world.write_text('{"world_id": "fixture"}\n', encoding="utf-8")

            result = build_static_mirror.build_mirror(
                storage_root=storage,
                output_dir=temp / "mirrors",
                world_path=world,
                name="mutation-mirror",
                copy_files=True,
                overwrite=False,
            )
            mirror_dir = Path(result["mirror_dir"])
            copied_latest = mirror_dir / "files" / "manifests" / "latest.json"
            copied_latest.write_text('{"version": "changed"}\n', encoding="utf-8")

            verified = build_static_mirror.verify_mirror(mirror_dir)
            self.assertFalse(verified["ok"])
            self.assertEqual(verified["mismatched"][0]["path"], "files/manifests/latest.json")

    def test_metadata_paths_cannot_escape_storage_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            storage = temp / "storage"
            (storage / "manifests").mkdir(parents=True)
            outside = temp / "outside.json"
            outside.write_text('{"secret": true}\n', encoding="utf-8")
            (storage / "manifests" / "latest.json").write_text(
                json.dumps(
                    {
                        "version": "escape-test",
                        "manifest_path": str(outside),
                        "downloads": [],
                    }
                ),
                encoding="utf-8",
            )
            world = temp / "world.json"
            world.write_text('{"world_id": "fixture"}\n', encoding="utf-8")

            result = build_static_mirror.build_mirror(
                storage_root=storage,
                output_dir=temp / "mirrors",
                world_path=world,
                name="escape-mirror",
                copy_files=True,
                overwrite=False,
            )
            self.assertTrue(result["ok"])
            manifest = json.loads(
                (Path(result["mirror_dir"]) / "mirror-manifest.json").read_text(encoding="utf-8")
            )
            self.assertNotIn(str(outside.resolve()), {entry["source_path"] for entry in manifest["files"]})


if __name__ == "__main__":
    unittest.main()
