#!/usr/bin/env python3
"""Export the local catalogue as static JSON/JSONL files for offline mirrors."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import zipfile
from pathlib import Path
from typing import Any


DEFAULT_CATALOG = Path("storage/catalog/catalog.sqlite")
DEFAULT_OUTPUT_DIR = Path("storage/exports")


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "unknown"


def connect(catalog_path: Path) -> sqlite3.Connection:
    if not catalog_path.exists():
        raise RuntimeError(f"Catalogue does not exist: {catalog_path}")
    conn = sqlite3.connect(f"file:{catalog_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def snapshot_label(conn: sqlite3.Connection) -> str:
    rows = conn.execute("select version, language from snapshots order by version, language").fetchall()
    if not rows:
        return "catalog"
    if len(rows) == 1:
        return f"{rows[0]['version']}-{rows[0]['language']}"
    return f"{rows[0]['version']}-multi"


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    by_type = [
        {"entity_type": row["entity_type"], "definitions": row["definitions"]}
        for row in conn.execute(
            """
            select entity_type, count(*) as definitions
            from definitions
            group by entity_type
            order by entity_type
            """
        )
    ]
    return {
        "definition_count": sum(row["definitions"] for row in by_type),
        "entity_type_count": len(by_type),
        "reference_count": conn.execute("select count(*) from definition_references").fetchone()[0],
        "resolved_reference_count": conn.execute(
            "select count(*) from definition_references where target_entity_type != ''"
        ).fetchone()[0],
        "by_type": by_type,
    }


def export_catalog(catalog_path: Path, output_dir: Path, zip_bundle: bool) -> dict[str, Any]:
    conn = connect(catalog_path)
    try:
        label = safe_name(snapshot_label(conn))
        bundle_dir = output_dir / label
        definitions_dir = bundle_dir / "definitions"
        references_dir = bundle_dir / "references"
        definitions_dir.mkdir(parents=True, exist_ok=True)
        references_dir.mkdir(parents=True, exist_ok=True)

        snapshots = [dict(row) for row in conn.execute("select * from snapshots order by version, language")]
        write_json(bundle_dir / "snapshots.json", snapshots)

        catalog_stats = stats(conn)
        write_json(bundle_dir / "stats.json", catalog_stats)
        write_json(bundle_dir / "entity-types.json", catalog_stats["by_type"])

        entity_types = [
            row["entity_type"]
            for row in conn.execute(
                "select distinct entity_type from definitions order by entity_type"
            )
        ]
        files: list[str] = []
        for entity_type in entity_types:
            output_path = definitions_dir / f"{safe_name(entity_type)}.jsonl"
            with output_path.open("w", encoding="utf-8") as handle:
                rows = conn.execute(
                    """
                    select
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
                    from definitions
                    where entity_type = ?
                    order by hash_unsigned
                    """,
                    (entity_type,),
                )
                for row in rows:
                    record = dict(row)
                    record["redacted"] = bool(record["redacted"])
                    record["blacklisted"] = bool(record["blacklisted"])
                    record["definition"] = json.loads(record.pop("json"))
                    handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
            files.append(str(output_path))

        reference_files: list[str] = []
        for entity_type in entity_types:
            output_path = references_dir / f"{safe_name(entity_type)}.jsonl"
            with output_path.open("w", encoding="utf-8") as handle:
                rows = conn.execute(
                    """
                    select
                        version,
                        language,
                        source_entity_type,
                        source_hash_signed,
                        source_hash_unsigned,
                        json_path,
                        field_name,
                        target_hash_unsigned,
                        target_entity_type
                    from definition_references
                    where source_entity_type = ?
                    order by source_hash_unsigned, field_name, json_path, target_hash_unsigned
                    """,
                    (entity_type,),
                )
                wrote = False
                for row in rows:
                    wrote = True
                    handle.write(json.dumps(dict(row), sort_keys=True, separators=(",", ":")) + "\n")
            if output_path.stat().st_size == 0:
                output_path.unlink()
            if output_path.exists():
                reference_files.append(str(output_path))
    finally:
        conn.close()

    archive_path = None
    if zip_bundle:
        archive_path = output_dir / f"{bundle_dir.name}.zip"
        if archive_path.exists():
            archive_path.unlink()
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(bundle_dir.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(bundle_dir.parent))

    return {
        "bundle_dir": str(bundle_dir),
        "archive_path": str(archive_path) if archive_path else None,
        "definition_count": catalog_stats["definition_count"],
        "entity_type_count": catalog_stats["entity_type_count"],
        "definition_files": len(files),
        "reference_count": catalog_stats["reference_count"],
        "reference_files": len(reference_files),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export the local catalogue as JSON/JSONL.")
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG), help="Catalogue SQLite path.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Export output directory.")
    parser.add_argument("--zip", action="store_true", help="Also create a ZIP archive of the export.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = export_catalog(Path(args.catalog), Path(args.output_dir), args.zip)
    except Exception as exc:
        print(f"export_catalog: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
