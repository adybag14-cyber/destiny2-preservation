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
diff_catalog = load_script("diff_catalog")
export_catalog = load_script("export_catalog")
archive_bungie_news = load_script("archive_bungie_news")
serve_catalog = load_script("serve_catalog")
serve_cleanroom = load_script("serve_cleanroom")


class CatalogTests(unittest.TestCase):
    def test_build_and_query_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            source_db = temp / "manifest.sqlite"
            head_source_db = temp / "manifest-head.sqlite"
            snapshot_path = temp / "snapshot.json"
            head_snapshot_path = temp / "snapshot-head.json"
            catalog_path = temp / "catalog.sqlite"
            head_catalog_path = temp / "catalog-head.sqlite"

            source = sqlite3.connect(source_db)
            try:
                source.execute("create table DestinyInventoryItemDefinition (id integer primary key, json blob)")
                source.execute("create table DestinyActivityDefinition (id integer primary key, json blob)")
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
                source.execute(
                    "insert into DestinyActivityDefinition (id, json) values (?, ?)",
                    (
                        1234,
                        json.dumps(
                            {
                                "hash": 1234,
                                "displayProperties": {
                                    "name": "Archive Range",
                                    "description": "Fixture activity with a reward item.",
                                },
                                "rewards": [
                                    {
                                        "rewardItems": [
                                            {
                                                "itemHash": 3655393761,
                                            }
                                        ]
                                    }
                                ],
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
            head_source_db.write_bytes(source_db.read_bytes())
            head = sqlite3.connect(head_source_db)
            try:
                head.execute(
                    "update DestinyInventoryItemDefinition set json = ? where id = ?",
                    (
                        json.dumps(
                            {
                                "hash": 3655393761,
                                "displayProperties": {
                                    "name": "Titan Test Cannon Mk II",
                                    "description": "A changed clean-room fixture weapon.",
                                    "icon": "/icons/test.png",
                                },
                            }
                        ),
                        -639573535,
                    ),
                )
                head.commit()
            finally:
                head.close()
            head_snapshot_path.write_text(
                json.dumps(
                    {
                        "version": "test-version-2",
                        "fetched_at": "2026-05-29T00:00:00+00:00",
                        "source_url": "https://www.bungie.net/Platform/Destiny2/Manifest/",
                        "manifest_sha256": "abc456",
                        "manifest_path": str(temp / "manifest-head.json"),
                        "downloads": [
                            {
                                "language": "en",
                                "extracted": {
                                    "sqlite_path": str(head_source_db),
                                    "sqlite_sha256": "def789",
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            result = build_catalog.build_catalog(snapshot_path, catalog_path)
            build_catalog.build_catalog(head_snapshot_path, head_catalog_path)
            self.assertEqual(result["definitions"], 2)
            self.assertEqual(result["references"], 1)

            conn = serve_catalog.connect(catalog_path)
            try:
                stats = serve_catalog.stats(conn)
                self.assertEqual(stats["definition_count"], 2)
                self.assertEqual(stats["reference_count"], 1)

                metrics = serve_catalog.catalog_metrics(conn)
                self.assertIn("d2_preservation_definitions 2", metrics)
                self.assertIn("d2_preservation_references 1", metrics)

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

                referenced_by = serve_catalog.definition_referenced_by(
                    conn,
                    "DestinyInventoryItemDefinition",
                    3655393761,
                    limit=10,
                    offset=0,
                    include_unresolved=False,
                )
                self.assertEqual(len(referenced_by), 1)
                self.assertEqual(referenced_by[0]["source"]["name"], "Archive Range")

                outgoing = serve_catalog.definition_references(
                    conn,
                    "DestinyActivityDefinition",
                    1234,
                    limit=10,
                    offset=0,
                    include_unresolved=False,
                )
                self.assertEqual(len(outgoing), 1)
                self.assertEqual(outgoing[0]["target"]["name"], "Titan Test Cannon")
            finally:
                conn.close()

            export_result = export_catalog.export_catalog(catalog_path, temp / "exports", zip_bundle=True)
            self.assertEqual(export_result["definition_count"], 2)
            self.assertEqual(export_result["definition_files"], 2)
            self.assertEqual(export_result["reference_count"], 1)
            self.assertEqual(export_result["reference_files"], 1)
            self.assertTrue(Path(export_result["archive_path"]).exists())

            jsonl_path = (
                Path(export_result["bundle_dir"])
                / "definitions"
                / "DestinyInventoryItemDefinition.jsonl"
            )
            record = json.loads(jsonl_path.read_text(encoding="utf-8").strip())
            self.assertEqual(record["name"], "Titan Test Cannon")

            references_path = (
                Path(export_result["bundle_dir"])
                / "references"
                / "DestinyActivityDefinition.jsonl"
            )
            reference_record = json.loads(references_path.read_text(encoding="utf-8").strip())
            self.assertEqual(reference_record["target_hash_unsigned"], 3655393761)

            diff = diff_catalog.diff_catalogs(catalog_path, head_catalog_path)
            self.assertEqual(diff["summary"]["changed"], 1)
            self.assertEqual(diff["changed"][0]["head"]["name"], "Titan Test Cannon Mk II")

            archive_index_path = temp / "archive-index.json"
            archive_index_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "created_at": "2026-05-28T00:00:00+00:00",
                        "summary": {
                            "artifact_count": 2,
                            "roles": {"manifest_latest": 1, "manifest_world_sqlite": 1},
                            "total_bytes": 12,
                        },
                        "latest": {"manifest_version": "test-version"},
                        "snapshots": {"manifests": [], "pages": [], "news": []},
                        "artifacts": [
                            {
                                "path": "manifests/latest.json",
                                "role": "manifest_latest",
                                "bytes": 4,
                                "sha256": "a",
                            },
                            {
                                "path": "manifests/v1/en.sqlite",
                                "role": "manifest_world_sqlite",
                                "bytes": 8,
                                "sha256": "b",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            index_summary = serve_catalog.archive_index_summary(archive_index_path)
            self.assertEqual(index_summary["summary"]["artifact_count"], 2)
            index_artifacts = serve_catalog.archive_index_artifacts(
                archive_index_path,
                role="manifest_world_sqlite",
                limit=10,
                offset=0,
            )
            self.assertEqual(index_artifacts["total"], 1)
            self.assertEqual(index_artifacts["artifacts"][0]["path"], "manifests/v1/en.sqlite")

    def test_cleanroom_world_loads(self) -> None:
        world = serve_cleanroom.load_world(ROOT / "data" / "cleanroom" / "world.json")
        self.assertEqual(world["world_id"], "archive-sandbox")
        activity = serve_cleanroom.activity_by_id(world, "arena-001")
        self.assertIsNotNone(activity)
        self.assertEqual(activity["display_name"], "Fireteam Arena")

        metrics = serve_cleanroom.cleanroom_metrics(
            world,
            {
                "profiles": [{"id": "profile-1"}],
                "sessions": [
                    {"id": "session-1", "status": "active"},
                    {"id": "session-2", "status": "completed"},
                ],
                "events": [{"sequence": 1}, {"sequence": 2}],
            },
        )
        self.assertIn("d2_cleanroom_world_activities 2", metrics)
        self.assertIn("d2_cleanroom_profiles 1", metrics)
        self.assertIn("d2_cleanroom_sessions_active 1", metrics)
        self.assertIn("d2_cleanroom_sessions_completed 1", metrics)

    def test_bungie_news_url_builder(self) -> None:
        url = archive_bungie_news.news_url("0", include_body=True, category_filter="Destiny")
        self.assertEqual(
            url,
            "https://www.bungie.net/Platform/Content/Rss/NewsArticles/0/?includebody=true&categoryfilter=Destiny",
        )

    def test_static_file_path_blocks_traversal(self) -> None:
        web_root = ROOT / "web"
        index_path = serve_catalog.static_file_path(web_root, "/ui")
        self.assertEqual(index_path, web_root.resolve() / "index.html")
        self.assertIsNone(serve_catalog.static_file_path(web_root, "/ui/../README.md"))
        self.assertIsNone(serve_catalog.static_file_path(web_root, "/definitions"))


if __name__ == "__main__":
    unittest.main()
