#!/usr/bin/env python3
"""Build a searchable local catalogue from archived Destiny 2 manifest data."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


DEFAULT_SNAPSHOT = Path("storage/manifests/latest.json")
DEFAULT_CATALOG = Path("storage/catalog/catalog.sqlite")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def signed_to_unsigned(value: int) -> int:
    return value & 0xFFFFFFFF


def load_json_blob(value: Any) -> dict[str, Any]:
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if not isinstance(value, str):
        return {}
    parsed = json.loads(value)
    return parsed if isinstance(parsed, dict) else {}


def display_properties(definition: dict[str, Any]) -> dict[str, Any]:
    props = definition.get("displayProperties")
    return props if isinstance(props, dict) else {}


def definition_hash(row_id: int, definition: dict[str, Any]) -> int:
    hash_value = definition.get("hash")
    if isinstance(hash_value, int):
        return signed_to_unsigned(hash_value)
    return signed_to_unsigned(row_id)


def source_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "select name from sqlite_master where type = 'table' order by name"
    ).fetchall()
    return [str(row[0]) for row in rows]


def quote_identifier(identifier: str) -> str:
    if "\x00" in identifier:
        raise RuntimeError("SQLite identifier contains NUL byte")
    return '"' + identifier.replace('"', '""') + '"'


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        drop table if exists definitions_fts;
        drop table if exists definitions;
        drop table if exists snapshots;

        create table snapshots (
            version text not null,
            language text not null,
            fetched_at text not null,
            source_url text not null,
            manifest_sha256 text not null,
            manifest_path text not null,
            world_sqlite_path text not null,
            world_sqlite_sha256 text,
            imported_at text not null,
            primary key (version, language)
        );

        create table definitions (
            version text not null,
            language text not null,
            entity_type text not null,
            hash_signed integer not null,
            hash_unsigned integer not null,
            name text not null default '',
            description text not null default '',
            icon text not null default '',
            redacted integer not null default 0,
            blacklisted integer not null default 0,
            json text not null,
            primary key (version, language, entity_type, hash_signed)
        );

        create index idx_definitions_type
            on definitions (entity_type);
        create index idx_definitions_hash_unsigned
            on definitions (hash_unsigned);
        create index idx_definitions_name
            on definitions (name);
        """
    )

    try:
        conn.execute(
            """
            create virtual table definitions_fts using fts5(
                name,
                description,
                entity_type,
                content='definitions',
                content_rowid='rowid'
            )
            """
        )
    except sqlite3.OperationalError:
        # Some Python/SQLite builds omit FTS5. Search still works through LIKE.
        pass


def insert_snapshot(
    conn: sqlite3.Connection,
    snapshot: dict[str, Any],
    download: dict[str, Any],
    sqlite_path: Path,
) -> None:
    extracted = download.get("extracted") if isinstance(download.get("extracted"), dict) else {}
    conn.execute(
        """
        insert into snapshots (
            version,
            language,
            fetched_at,
            source_url,
            manifest_sha256,
            manifest_path,
            world_sqlite_path,
            world_sqlite_sha256,
            imported_at
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(snapshot["version"]),
            str(download["language"]),
            str(snapshot["fetched_at"]),
            str(snapshot["source_url"]),
            str(snapshot["manifest_sha256"]),
            str(snapshot["manifest_path"]),
            str(sqlite_path),
            str(extracted.get("sqlite_sha256") or ""),
            utc_now_iso(),
        ),
    )


def iter_downloads(snapshot: dict[str, Any]) -> Iterable[dict[str, Any]]:
    downloads = snapshot.get("downloads")
    if not isinstance(downloads, list):
        return []
    return (download for download in downloads if isinstance(download, dict))


def resolve_sqlite_path(download: dict[str, Any]) -> Path:
    extracted = download.get("extracted")
    if not isinstance(extracted, dict):
        raise RuntimeError(f"Download for {download.get('language')} has no extracted metadata")
    sqlite_path = extracted.get("sqlite_path")
    if not sqlite_path:
        raise RuntimeError(f"Download for {download.get('language')} has no extracted SQLite path")
    path = Path(str(sqlite_path))
    if not path.exists():
        raise RuntimeError(f"Extracted SQLite file does not exist: {path}")
    return path


def import_definitions(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    version: str,
    language: str,
) -> int:
    inserted = 0
    for table in source_tables(source):
        quoted_table = quote_identifier(table)
        columns = {row[1] for row in source.execute(f"pragma table_info({quoted_table})")}
        if not {"id", "json"}.issubset(columns):
            continue

        for row_id, json_blob in source.execute(f"select id, json from {quoted_table}"):
            definition = load_json_blob(json_blob)
            props = display_properties(definition)
            raw_json = json.dumps(definition, sort_keys=True, separators=(",", ":"))
            target.execute(
                """
                insert into definitions (
                    version,
                    language,
                    entity_type,
                    hash_signed,
                    hash_unsigned,
                    name,
                    description,
                    icon,
                    redacted,
                    blacklisted,
                    json
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version,
                    language,
                    table,
                    int(row_id),
                    definition_hash(int(row_id), definition),
                    str(props.get("name") or ""),
                    str(props.get("description") or ""),
                    str(props.get("icon") or ""),
                    1 if definition.get("redacted") else 0,
                    1 if definition.get("blacklisted") else 0,
                    raw_json,
                ),
            )
            inserted += 1
    return inserted


def populate_fts(conn: sqlite3.Connection) -> bool:
    exists = conn.execute(
        "select 1 from sqlite_master where type = 'table' and name = 'definitions_fts'"
    ).fetchone()
    if not exists:
        return False
    conn.execute(
        """
        insert into definitions_fts(rowid, name, description, entity_type)
        select rowid, name, description, entity_type from definitions
        """
    )
    return True


def build_catalog(snapshot_path: Path, catalog_path: Path) -> dict[str, Any]:
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = catalog_path.with_name(f"{catalog_path.name}.tmp")

    if temp_path.exists():
        temp_path.unlink()

    target = sqlite3.connect(temp_path)
    try:
        create_schema(target)
        total = 0
        downloads = list(iter_downloads(snapshot))
        if not downloads:
            raise RuntimeError(
                "Snapshot has no downloaded SQLite content. Run archive_manifest.py --download-world first."
            )

        for download in downloads:
            sqlite_path = resolve_sqlite_path(download)
            language = str(download["language"])
            source = sqlite3.connect(sqlite_path)
            try:
                insert_snapshot(target, snapshot, download, sqlite_path)
                total += import_definitions(
                    source=source,
                    target=target,
                    version=str(snapshot["version"]),
                    language=language,
                )
            finally:
                source.close()

        fts_enabled = populate_fts(target)
        target.commit()
    finally:
        target.close()

    temp_path.replace(catalog_path)

    return {
        "catalog_path": str(catalog_path),
        "snapshot_path": str(snapshot_path),
        "version": str(snapshot["version"]),
        "definitions": total,
        "fts_enabled": fts_enabled,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build a local Destiny 2 manifest catalogue.")
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT), help="Snapshot metadata JSON.")
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG), help="Output catalogue SQLite path.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = build_catalog(Path(args.snapshot), Path(args.catalog))
    except Exception as exc:
        print(f"build_catalog: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
