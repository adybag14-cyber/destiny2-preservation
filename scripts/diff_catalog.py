#!/usr/bin/env python3
"""Diff two generated preservation catalogues."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


def connect(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise RuntimeError(f"Catalogue does not exist: {path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def snapshot_versions(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute("select version, language from snapshots order by version, language")]


def definition_rows(conn: sqlite3.Connection, entity_type: str | None) -> dict[tuple[str, int], sqlite3.Row]:
    params: list[Any] = []
    where = ""
    if entity_type:
        where = "where entity_type = ?"
        params.append(entity_type)
    rows = conn.execute(
        f"""
        select entity_type, hash_unsigned, name, description, json
        from definitions
        {where}
        order by entity_type, hash_unsigned
        """,
        params,
    ).fetchall()
    return {(row["entity_type"], row["hash_unsigned"]): row for row in rows}


def row_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "entity_type": row["entity_type"],
        "hash_unsigned": row["hash_unsigned"],
        "name": row["name"],
        "description": row["description"],
    }


def diff_catalogs(base_path: Path, head_path: Path, entity_type: str | None = None) -> dict[str, Any]:
    base = connect(base_path)
    head = connect(head_path)
    try:
        base_rows = definition_rows(base, entity_type)
        head_rows = definition_rows(head, entity_type)
        base_keys = set(base_rows)
        head_keys = set(head_rows)

        added = [row_summary(head_rows[key]) for key in sorted(head_keys - base_keys)]
        removed = [row_summary(base_rows[key]) for key in sorted(base_keys - head_keys)]
        changed = []
        for key in sorted(base_keys & head_keys):
            base_row = base_rows[key]
            head_row = head_rows[key]
            if base_row["json"] == head_row["json"]:
                continue
            changed.append(
                {
                    "entity_type": key[0],
                    "hash_unsigned": key[1],
                    "base": row_summary(base_row),
                    "head": row_summary(head_row),
                }
            )

        return {
            "base": {"path": str(base_path), "snapshots": snapshot_versions(base)},
            "head": {"path": str(head_path), "snapshots": snapshot_versions(head)},
            "entity_type": entity_type,
            "summary": {
                "added": len(added),
                "removed": len(removed),
                "changed": len(changed),
                "base_definitions": len(base_rows),
                "head_definitions": len(head_rows),
            },
            "added": added,
            "removed": removed,
            "changed": changed,
        }
    finally:
        base.close()
        head.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Diff two generated Destiny 2 preservation catalogues.")
    parser.add_argument("base", help="Base catalogue SQLite path.")
    parser.add_argument("head", help="Head catalogue SQLite path.")
    parser.add_argument("--entity-type", default=None, help="Limit diff to one definition type.")
    parser.add_argument("--summary-only", action="store_true", help="Only print summary counts.")
    parser.add_argument("--output", default=None, help="Optional JSON output path.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        result = diff_catalogs(Path(args.base), Path(args.head), entity_type=args.entity_type)
    except Exception as exc:
        print(f"diff_catalog: {exc}", file=sys.stderr)
        return 1

    output = result["summary"] if args.summary_only else result
    text = json.dumps(output, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

