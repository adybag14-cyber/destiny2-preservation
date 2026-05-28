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
NON_REFERENCE_HASH_FIELDS = {
    "colorHash",
    "iconHash",
    "secondaryIconHash",
}
REFERENCE_TYPE_OVERRIDES = {
    "activityHash": "DestinyActivityDefinition",
    "activityHashes": "DestinyActivityDefinition",
    "activityModeHash": "DestinyActivityModeDefinition",
    "activityModeHashes": "DestinyActivityModeDefinition",
    "activityTypeHash": "DestinyActivityTypeDefinition",
    "acquireUnlockHash": "DestinyUnlockDefinition",
    "bucketHash": "DestinyInventoryBucketDefinition",
    "bucketTypeHash": "DestinyInventoryBucketDefinition",
    "classHash": "DestinyClassDefinition",
    "classHashes": "DestinyClassDefinition",
    "collectibleHash": "DestinyCollectibleDefinition",
    "damageTypeHash": "DestinyDamageTypeDefinition",
    "destinationHash": "DestinyDestinationDefinition",
    "energyTypeHash": "DestinyEnergyTypeDefinition",
    "equipmentSlotTypeHash": "DestinyEquipmentSlotDefinition",
    "genderHash": "DestinyGenderDefinition",
    "inventoryBucketHash": "DestinyInventoryBucketDefinition",
    "itemCategoryHashes": "DestinyItemCategoryDefinition",
    "itemHash": "DestinyInventoryItemDefinition",
    "itemHashes": "DestinyInventoryItemDefinition",
    "licenseUnlockHash": "DestinyUnlockDefinition",
    "objectiveHash": "DestinyObjectiveDefinition",
    "objectiveHashes": "DestinyObjectiveDefinition",
    "placeHash": "DestinyPlaceDefinition",
    "plugItemHash": "DestinyInventoryItemDefinition",
    "plugSetHash": "DestinyPlugSetDefinition",
    "powerCapHash": "DestinyPowerCapDefinition",
    "presentationNodeHash": "DestinyPresentationNodeDefinition",
    "progressionHash": "DestinyProgressionDefinition",
    "raceHash": "DestinyRaceDefinition",
    "recoveryBucketTypeHash": "DestinyInventoryBucketDefinition",
    "recordHash": "DestinyRecordDefinition",
    "reusablePlugSetHash": "DestinyPlugSetDefinition",
    "rewardSourceHash": "DestinyRewardSourceDefinition",
    "sandboxPerkHash": "DestinySandboxPerkDefinition",
    "seasonHash": "DestinySeasonDefinition",
    "socketCategoryHash": "DestinySocketCategoryDefinition",
    "socketTypeHash": "DestinySocketTypeDefinition",
    "statGroupHash": "DestinyStatGroupDefinition",
    "statHash": "DestinyStatDefinition",
    "statTypeHash": "DestinyStatDefinition",
    "singleInitialItemHash": "DestinyInventoryItemDefinition",
    "traitHash": "DestinyTraitDefinition",
    "unlockHash": "DestinyUnlockDefinition",
    "vendorHash": "DestinyVendorDefinition",
    "vendorHashes": "DestinyVendorDefinition",
}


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
        drop table if exists definition_references;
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
        create index idx_definitions_entity_signed
            on definitions (entity_type, hash_signed);
        create index idx_definitions_entity_unsigned
            on definitions (entity_type, hash_unsigned);
        create index idx_definitions_version_entity_unsigned
            on definitions (version, language, entity_type, hash_unsigned);
        create index idx_definitions_name
            on definitions (name);

        create table definition_references (
            version text not null,
            language text not null,
            source_entity_type text not null,
            source_hash_signed integer not null,
            source_hash_unsigned integer not null,
            json_path text not null,
            field_name text not null,
            target_hash_unsigned integer not null,
            target_entity_type text not null default '',
            primary key (
                version,
                language,
                source_entity_type,
                source_hash_signed,
                json_path,
                field_name,
                target_hash_unsigned,
                target_entity_type
            )
        );

        create index idx_references_source
            on definition_references (
                source_entity_type,
                source_hash_unsigned
            );
        create index idx_references_source_signed
            on definition_references (
                source_entity_type,
                source_hash_signed
            );
        create index idx_references_target
            on definition_references (
                target_entity_type,
                target_hash_unsigned
            );
        create index idx_references_target_hash
            on definition_references (target_hash_unsigned);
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


def pascal_from_hash_field(field_name: str) -> str:
    stem = field_name
    if stem.endswith("Hashes"):
        stem = stem[:-6]
    elif stem.endswith("Hash"):
        stem = stem[:-4]

    words = []
    current = ""
    for char in stem:
        if char in "_- ":
            if current:
                words.append(current)
                current = ""
        elif char.isupper() and current:
            words.append(current)
            current = char
        else:
            current += char
    if current:
        words.append(current)
    return "".join(word[:1].upper() + word[1:] for word in words if word)


def infer_reference_type(field_name: str) -> str:
    if field_name in REFERENCE_TYPE_OVERRIDES:
        return REFERENCE_TYPE_OVERRIDES[field_name]
    stem = pascal_from_hash_field(field_name)
    if not stem:
        return ""
    if stem in {"Item", "ParentItem", "PreviewItem"}:
        return "DestinyInventoryItemDefinition"
    return f"Destiny{stem}Definition"


def is_reference_hash_field(field_name: str) -> bool:
    if field_name == "hash" or field_name in NON_REFERENCE_HASH_FIELDS:
        return False
    return field_name.endswith("Hash") or field_name.endswith("Hashes")


def extract_references(value: Any, path: str = "$", field_name: str = "") -> list[dict[str, Any]]:
    references: list[dict[str, Any]] = []

    if isinstance(value, dict):
        for key, child in value.items():
            references.extend(extract_references(child, f"{path}.{key}", str(key)))
        return references

    if isinstance(value, list):
        for index, child in enumerate(value):
            references.extend(extract_references(child, f"{path}[{index}]", field_name))
        return references

    if isinstance(value, int) and field_name and is_reference_hash_field(field_name):
        references.append(
            {
                "json_path": path,
                "field_name": field_name,
                "target_hash_unsigned": signed_to_unsigned(value),
                "target_entity_type": infer_reference_type(field_name),
            }
        )

    return references


def import_definitions(
    source: sqlite3.Connection,
    target: sqlite3.Connection,
    version: str,
    language: str,
) -> tuple[int, int]:
    inserted = 0
    references = 0
    for table in source_tables(source):
        quoted_table = quote_identifier(table)
        columns = {row[1] for row in source.execute(f"pragma table_info({quoted_table})")}
        if not {"id", "json"}.issubset(columns):
            continue

        for row_id, json_blob in source.execute(f"select id, json from {quoted_table}"):
            definition = load_json_blob(json_blob)
            props = display_properties(definition)
            hash_unsigned = definition_hash(int(row_id), definition)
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
                    hash_unsigned,
                    str(props.get("name") or ""),
                    str(props.get("description") or ""),
                    str(props.get("icon") or ""),
                    1 if definition.get("redacted") else 0,
                    1 if definition.get("blacklisted") else 0,
                    raw_json,
                ),
            )
            for reference in extract_references(definition):
                target.execute(
                    """
                    insert or ignore into definition_references (
                        version,
                        language,
                        source_entity_type,
                        source_hash_signed,
                        source_hash_unsigned,
                        json_path,
                        field_name,
                        target_hash_unsigned,
                        target_entity_type
                    ) values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        version,
                        language,
                        table,
                        int(row_id),
                        hash_unsigned,
                        str(reference["json_path"]),
                        str(reference["field_name"]),
                        int(reference["target_hash_unsigned"]),
                        str(reference["target_entity_type"]),
                    ),
                )
                references += 1
            inserted += 1
    return inserted, references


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


def prune_unresolved_reference_types(conn: sqlite3.Connection) -> int:
    cleared = 0
    rows = conn.execute(
        """
        select distinct target_entity_type
        from definition_references
        where target_entity_type != ''
        """
    ).fetchall()
    for row in rows:
        target_entity_type = str(row[0])
        exists = conn.execute(
            "select 1 from definitions where entity_type = ? limit 1",
            (target_entity_type,),
        ).fetchone()
        if exists:
            continue
        cursor = conn.execute(
            """
            update definition_references
            set target_entity_type = ''
            where target_entity_type = ?
            """,
            (target_entity_type,),
        )
        cleared += cursor.rowcount
    return cleared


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
        reference_total = 0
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
                definitions, references = import_definitions(
                    source=source,
                    target=target,
                    version=str(snapshot["version"]),
                    language=language,
                )
                total += definitions
                reference_total += references
            finally:
                source.close()

        fts_enabled = populate_fts(target)
        unresolved_reference_types = prune_unresolved_reference_types(target)
        target.commit()
    finally:
        target.close()

    temp_path.replace(catalog_path)

    return {
        "catalog_path": str(catalog_path),
        "snapshot_path": str(snapshot_path),
        "version": str(snapshot["version"]),
        "definitions": total,
        "references": reference_total,
        "unresolved_reference_types": unresolved_reference_types,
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
