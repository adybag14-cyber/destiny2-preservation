from __future__ import annotations

import importlib.util
import json
import sqlite3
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


build_catalog = load_script("build_catalog")
export_catalog = load_script("export_catalog")
archive_bungie_news = load_script("archive_bungie_news")
serve_catalog = load_script("serve_catalog")
serve_cleanroom = load_script("serve_cleanroom")


class CatalogTests(unittest.TestCase):
    def test_build_and_query_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            source_db = temp / "manifest.sqlite"
            snapshot_path = temp / "snapshot.json"
            catalog_path = temp / "catalog.sqlite"

            source = sqlite3.connect(source_db)
            try:
                source.execute("create table DestinyInventoryItemDefinition (id integer primary key, json blob)")
                source.execute(
                    "insert into DestinyInventoryItemDefinition (id, json) values (?, ?)",
                    (
                        -639573535,
                        json.dumps(
                            {
                                "hash": 3655393761,
                                "displayProperties": {
                                    "name": "Titan Test Cannon",
                                    "description": "A clean-room fixture weapon.",
                                    "icon": "/icons/test.png",
                                },
                                "redacted": False,
                                "blacklisted": False,
                            }
                        ),
                    ),
                )
                source.commit()
            finally:
                source.close()

            snapshot_path.write_text(
                json.dumps(
                    {
                        "version": "test-version",
                        "fetched_at": "2026-05-28T00:00:00+00:00",
                        "source_url": "https://www.bungie.net/Platform/Destiny2/Manifest/",
                        "manifest_sha256": "abc123",
                        "manifest_path": str(temp / "manifest.json"),
                        "downloads": [
                            {
                                "language": "en",
                                "extracted": {
                                    "sqlite_path": str(source_db),
                                    "sqlite_sha256": "def456",
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            result = build_catalog.build_catalog(snapshot_path, catalog_path)
            self.assertEqual(result["definitions"], 1)

            conn = serve_catalog.connect(catalog_path)
            try:
                stats = serve_catalog.stats(conn)
                self.assertEqual(stats["definition_count"], 1)

                rows = serve_catalog.search_definitions(
                    conn,
                    entity_type="DestinyInventoryItemDefinition",
                    query="fixture weapon",
                    limit=10,
                    offset=0,
                )
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["hash_unsigned"], 3655393761)

                detail = serve_catalog.get_definition(
                    conn,
                    "DestinyInventoryItemDefinition",
                    3655393761,
                )
                self.assertIsNotNone(detail)
                self.assertEqual(detail["definition"]["displayProperties"]["name"], "Titan Test Cannon")
            finally:
                conn.close()

            export_result = export_catalog.export_catalog(catalog_path, temp / "exports", zip_bundle=True)
            self.assertEqual(export_result["definition_count"], 1)
            self.assertEqual(export_result["definition_files"], 1)
            self.assertTrue(Path(export_result["archive_path"]).exists())

            jsonl_path = (
                Path(export_result["bundle_dir"])
                / "definitions"
                / "DestinyInventoryItemDefinition.jsonl"
            )
            record = json.loads(jsonl_path.read_text(encoding="utf-8").strip())
            self.assertEqual(record["name"], "Titan Test Cannon")

    def test_cleanroom_world_loads(self) -> None:
        world = serve_cleanroom.load_world(ROOT / "data" / "cleanroom" / "world.json")
        self.assertEqual(world["world_id"], "archive-sandbox")
        activity = serve_cleanroom.activity_by_id(world, "arena-001")
        self.assertIsNotNone(activity)
        self.assertEqual(activity["display_name"], "Fireteam Arena")

    def test_bungie_news_url_builder(self) -> None:
        url = archive_bungie_news.news_url("0", include_body=True, category_filter="Destiny")
        self.assertEqual(
            url,
            "https://www.bungie.net/Platform/Content/Rss/NewsArticles/0/?includebody=true&categoryfilter=Destiny",
        )


if __name__ == "__main__":
    unittest.main()
