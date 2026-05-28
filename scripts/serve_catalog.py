#!/usr/bin/env python3
"""Read-only HTTP API for the local Destiny 2 preservation catalogue."""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import sqlite3
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse


DEFAULT_CATALOG = Path("storage/catalog/catalog.sqlite")
DEFAULT_ARCHIVE_INDEX = Path("storage/archive-index/latest.json")
DEFAULT_STATIC_DIR = Path("web")
MAX_LIMIT = 250


def connect(catalog_path: Path) -> sqlite3.Connection:
    if not catalog_path.exists():
        raise RuntimeError(f"Catalogue does not exist: {catalog_path}")
    conn = sqlite3.connect(f"file:{catalog_path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def static_file_path(static_dir: Path, request_path: str) -> Path | None:
    if request_path == "/ui":
        relative = Path("index.html")
    elif request_path.startswith("/ui/"):
        raw = unquote(request_path[len("/ui/") :]) or "index.html"
        relative = Path(raw)
    else:
        return None

    root = static_dir.resolve()
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if candidate.is_dir():
        candidate = candidate / "index.html"
    return candidate if candidate.exists() and candidate.is_file() else None


def has_fts(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "select 1 from sqlite_master where type = 'table' and name = 'definitions_fts'"
    ).fetchone()
    return row is not None


def parse_limit(values: dict[str, list[str]]) -> int:
    raw = values.get("limit", ["50"])[0]
    try:
        limit = int(raw)
    except ValueError:
        return 50
    return max(1, min(MAX_LIMIT, limit))


def parse_offset(values: dict[str, list[str]]) -> int:
    raw = values.get("offset", ["0"])[0]
    try:
        offset = int(raw)
    except ValueError:
        return 0
    return max(0, offset)


def parse_bool(values: dict[str, list[str]], key: str, default: bool = False) -> bool:
    raw = values.get(key, [str(default).lower()])[0].lower()
    return raw in {"1", "true", "yes", "on"}


def load_archive_index(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"Archive index does not exist: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError("Archive index must contain a JSON object")
    return data


def archive_index_summary(path: Path) -> dict[str, Any]:
    index = load_archive_index(path)
    return {
        "schema_version": index.get("schema_version"),
        "created_at": index.get("created_at"),
        "summary": index.get("summary", {}),
        "latest": index.get("latest", {}),
        "snapshots": index.get("snapshots", {}),
    }


def archive_index_artifacts(
    path: Path,
    role: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    index = load_archive_index(path)
    artifacts = index.get("artifacts") if isinstance(index.get("artifacts"), list) else []
    filtered = [
        artifact
        for artifact in artifacts
        if isinstance(artifact, dict) and (role is None or artifact.get("role") == role)
    ]
    return {
        "total": len(filtered),
        "limit": limit,
        "offset": offset,
        "artifacts": filtered[offset : offset + limit],
    }


def row_summary(row: sqlite3.Row, include_json: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {
        "version": row["version"],
        "language": row["language"],
        "entity_type": row["entity_type"],
        "hash_signed": row["hash_signed"],
        "hash_unsigned": row["hash_unsigned"],
        "name": row["name"],
        "description": row["description"],
        "icon": row["icon"],
        "redacted": bool(row["redacted"]),
        "blacklisted": bool(row["blacklisted"]),
    }
    if include_json:
        result["definition"] = json.loads(row["json"])
    return result


def reference_summary(row: sqlite3.Row) -> dict[str, Any]:
    target_entity_type = row["target_entity_type"] or row["resolved_target_entity_type"] or ""
    return {
        "version": row["version"],
        "language": row["language"],
        "json_path": row["json_path"],
        "field_name": row["field_name"],
        "source": {
            "entity_type": row["source_entity_type"],
            "hash_signed": row["source_hash_signed"],
            "hash_unsigned": row["source_hash_unsigned"],
            "name": row["source_name"] or "",
        },
        "target": {
            "entity_type": target_entity_type,
            "hash_unsigned": row["target_hash_unsigned"],
            "name": row["target_name"] or "",
            "description": row["target_description"] or "",
            "resolved": row["target_name"] is not None,
        },
    }


def fts_query(value: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_+-]+", value)
    return " ".join(f'"{token}"' for token in tokens)


def search_definitions(
    conn: sqlite3.Connection,
    entity_type: str | None,
    query: str | None,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    params: list[Any] = []
    where: list[str] = []

    if entity_type:
        where.append("d.entity_type = ?")
        params.append(entity_type)

    if query:
        if has_fts(conn) and fts_query(query):
            sql = [
                """
                select d.*
                from definitions d
                join definitions_fts f on d.rowid = f.rowid
                where definitions_fts match ?
                """
            ]
            fts_params: list[Any] = [fts_query(query)]
            if where:
                sql.append("and " + " and ".join(where))
                fts_params.extend(params)
            sql.append("order by rank limit ? offset ?")
            fts_params.extend([limit, offset])
            try:
                rows = conn.execute(" ".join(sql), fts_params).fetchall()
                return [row_summary(row) for row in rows]
            except sqlite3.OperationalError:
                pass

        like = f"%{query}%"
        where.append("(d.name like ? or d.description like ? or d.entity_type like ?)")
        params.extend([like, like, like])

    sql = "select d.* from definitions d"
    if where:
        sql += " where " + " and ".join(where)
    sql += " order by d.entity_type, d.name, d.hash_unsigned limit ? offset ?"
    params.extend([limit, offset])
    rows = conn.execute(sql, params).fetchall()
    return [row_summary(row) for row in rows]


def get_definition(conn: sqlite3.Connection, entity_type: str, hash_value: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        select *
        from definitions
        where entity_type = ?
          and (hash_signed = ? or hash_unsigned = ?)
        limit 1
        """,
        (entity_type, hash_value, hash_value & 0xFFFFFFFF),
    ).fetchone()
    return row_summary(row, include_json=True) if row else None


def definition_references(
    conn: sqlite3.Connection,
    entity_type: str,
    hash_value: int,
    limit: int,
    offset: int,
    include_unresolved: bool,
) -> list[dict[str, Any]]:
    unresolved_clause = "" if include_unresolved else "and r.target_entity_type != ''"
    rows = conn.execute(
        f"""
        select
            r.*,
            s.name as source_name,
            t.entity_type as resolved_target_entity_type,
            t.name as target_name,
            t.description as target_description
        from definition_references r
        left join definitions s
          on s.version = r.version
         and s.language = r.language
         and s.entity_type = r.source_entity_type
         and s.hash_signed = r.source_hash_signed
        left join definitions t
          on r.target_entity_type != ''
         and t.version = r.version
         and t.language = r.language
         and t.entity_type = r.target_entity_type
         and t.hash_unsigned = r.target_hash_unsigned
        where r.source_entity_type = ?
          and r.source_hash_unsigned = ?
          {unresolved_clause}
        order by r.field_name, r.json_path, r.target_hash_unsigned
        limit ? offset ?
        """,
        (entity_type, hash_value & 0xFFFFFFFF, limit, offset),
    ).fetchall()
    return [reference_summary(row) for row in rows]


def definition_referenced_by(
    conn: sqlite3.Connection,
    entity_type: str,
    hash_value: int,
    limit: int,
    offset: int,
    include_unresolved: bool,
) -> list[dict[str, Any]]:
    unresolved_clause = "or r.target_entity_type = ''" if include_unresolved else ""
    rows = conn.execute(
        f"""
        select
            r.*,
            s.name as source_name,
            t.entity_type as resolved_target_entity_type,
            t.name as target_name,
            t.description as target_description
        from definition_references r
        left join definitions s
          on s.version = r.version
         and s.language = r.language
         and s.entity_type = r.source_entity_type
         and s.hash_signed = r.source_hash_signed
        left join definitions t
          on t.version = r.version
         and t.language = r.language
         and t.entity_type = ?
         and t.hash_unsigned = r.target_hash_unsigned
        where r.target_hash_unsigned = ?
          and (r.target_entity_type = ? {unresolved_clause})
        order by r.source_entity_type, s.name, r.field_name, r.json_path
        limit ? offset ?
        """,
        (entity_type, hash_value & 0xFFFFFFFF, entity_type, limit, offset),
    ).fetchall()
    return [reference_summary(row) for row in rows]


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    snapshots = [dict(row) for row in conn.execute("select * from snapshots order by fetched_at")]
    by_type = [
        {"entity_type": row["entity_type"], "definitions": row["definitions"]}
        for row in conn.execute(
            """
            select entity_type, count(*) as definitions
            from definitions
            group by entity_type
            order by definitions desc, entity_type
            """
        )
    ]
    total = sum(row["definitions"] for row in by_type)
    reference_count = conn.execute("select count(*) from definition_references").fetchone()[0]
    resolved_reference_count = conn.execute(
        "select count(*) from definition_references where target_entity_type != ''"
    ).fetchone()[0]
    return {
        "snapshots": snapshots,
        "definition_count": total,
        "entity_type_count": len(by_type),
        "reference_count": reference_count,
        "resolved_reference_count": resolved_reference_count,
        "by_type": by_type,
        "fts_enabled": has_fts(conn),
    }


def metric_line(name: str, value: int | float, description: str) -> list[str]:
    return [
        f"# HELP {name} {description}",
        f"# TYPE {name} gauge",
        f"{name} {value}",
    ]


def catalog_metrics(conn: sqlite3.Connection) -> str:
    catalog_stats = stats(conn)
    lines: list[str] = []
    lines.extend(
        metric_line(
            "d2_preservation_definitions",
            int(catalog_stats["definition_count"]),
            "Archived manifest definitions in the local catalogue.",
        )
    )
    lines.extend(
        metric_line(
            "d2_preservation_entity_types",
            int(catalog_stats["entity_type_count"]),
            "Distinct definition entity types in the local catalogue.",
        )
    )
    lines.extend(
        metric_line(
            "d2_preservation_references",
            int(catalog_stats["reference_count"]),
            "Generated definition hash references in the local catalogue.",
        )
    )
    lines.extend(
        metric_line(
            "d2_preservation_resolved_references",
            int(catalog_stats["resolved_reference_count"]),
            "Generated definition references resolved to known target definitions.",
        )
    )
    lines.extend(
        metric_line(
            "d2_preservation_snapshots",
            len(catalog_stats["snapshots"]),
            "Archived manifest snapshots represented in the local catalogue.",
        )
    )
    lines.extend(
        metric_line(
            "d2_preservation_fts_enabled",
            1 if catalog_stats["fts_enabled"] else 0,
            "Whether SQLite full-text search is enabled for the local catalogue.",
        )
    )
    return "\n".join(lines) + "\n"


def api_index() -> dict[str, Any]:
    return {
        "name": "Destiny 2 Preservation Catalogue API",
        "scope": "read-only public manifest metadata archive",
        "endpoints": [
            "GET /ui",
            "GET /health",
            "GET /metrics",
            "GET /archive-index",
            "GET /archive-index/artifacts?role=manifest_world_sqlite",
            "GET /stats",
            "GET /snapshots",
            "GET /definitions?type=DestinyInventoryItemDefinition&q=hand cannon&limit=25",
            "GET /definitions/{entity_type}/{hash}",
            "GET /definitions/{entity_type}/{hash}/references",
            "GET /definitions/{entity_type}/{hash}/referenced-by",
        ],
    }


class CatalogHandler(BaseHTTPRequestHandler):
    server_version = "D2PreservationCatalog/0.1"

    def do_GET(self) -> None:
        try:
            self.route_get()
        except Exception as exc:
            self.write_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def route_get(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        static_dir: Path | None = self.server.static_dir  # type: ignore[attr-defined]
        if static_dir is not None and (path == "/ui" or path.startswith("/ui/")):
            self.serve_static(static_dir, path)
            return

        catalog_path: Path = self.server.catalog_path  # type: ignore[attr-defined]
        conn = connect(catalog_path)
        try:
            self.route_with_connection(path, query, conn)
        finally:
            conn.close()

    def route_with_connection(
        self,
        path: str,
        query: dict[str, list[str]],
        conn: sqlite3.Connection,
    ) -> None:

        if path == "/":
            self.write_json(api_index())
            return

        if path == "/health":
            self.write_json({"ok": True})
            return

        if path == "/metrics":
            self.write_text(catalog_metrics(conn), "text/plain; version=0.0.4; charset=utf-8")
            return

        archive_index_path: Path = self.server.archive_index_path  # type: ignore[attr-defined]
        if path == "/archive-index":
            try:
                self.write_json(archive_index_summary(archive_index_path))
            except RuntimeError as exc:
                self.write_json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
            return

        if path == "/archive-index/artifacts":
            try:
                self.write_json(
                    archive_index_artifacts(
                        archive_index_path,
                        query.get("role", [None])[0],
                        parse_limit(query),
                        parse_offset(query),
                    )
                )
            except RuntimeError as exc:
                self.write_json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
            return

        if path == "/stats":
            self.write_json(stats(conn))
            return

        if path == "/snapshots":
            rows = conn.execute("select * from snapshots order by fetched_at").fetchall()
            self.write_json({"snapshots": [dict(row) for row in rows]})
            return

        if path == "/definitions":
            self.write_json(
                {
                    "definitions": search_definitions(
                        conn=conn,
                        entity_type=query.get("type", [None])[0],
                        query=query.get("q", [None])[0],
                        limit=parse_limit(query),
                        offset=parse_offset(query),
                    )
                }
            )
            return

        match = re.fullmatch(r"/definitions/([^/]+)/(-?\d+)/(references|referenced-by)", path)
        if match:
            entity_type = unquote(match.group(1))
            hash_value = int(match.group(2))
            mode = match.group(3)
            include_unresolved = parse_bool(query, "include_unresolved", default=False)
            if mode == "references":
                references = definition_references(
                    conn,
                    entity_type,
                    hash_value,
                    parse_limit(query),
                    parse_offset(query),
                    include_unresolved,
                )
            else:
                references = definition_referenced_by(
                    conn,
                    entity_type,
                    hash_value,
                    parse_limit(query),
                    parse_offset(query),
                    include_unresolved,
                )
            self.write_json({"references": references})
            return

        match = re.fullmatch(r"/definitions/([^/]+)/(-?\d+)", path)
        if match:
            entity_type = unquote(match.group(1))
            hash_value = int(match.group(2))
            definition = get_definition(conn, entity_type, hash_value)
            if definition is None:
                self.write_json({"error": "definition not found"}, HTTPStatus.NOT_FOUND)
                return
            self.write_json(definition)
            return

        self.write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def serve_static(self, static_dir: Path, path: str) -> None:
        file_path = static_file_path(static_dir, path)
        if file_path is None:
            self.write_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return

        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        data = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def write_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "http://localhost")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def write_text(self, payload: str, content_type: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        data = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "http://localhost")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), format % args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve the local Destiny 2 preservation catalogue.")
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG), help="Catalogue SQLite path.")
    parser.add_argument("--archive-index", default=str(DEFAULT_ARCHIVE_INDEX), help="Archive inventory index path.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host.")
    parser.add_argument("--port", type=int, default=8765, help="Bind port.")
    parser.add_argument("--static-dir", default=str(DEFAULT_STATIC_DIR), help="Static UI directory.")
    parser.add_argument("--no-ui", action="store_true", help="Disable serving the static browser UI.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        conn = connect(Path(args.catalog))
        conn.close()
    except Exception as exc:
        print(f"serve_catalog: {exc}", file=sys.stderr)
        return 1

    server = ThreadingHTTPServer((args.host, args.port), CatalogHandler)
    server.catalog_path = Path(args.catalog)  # type: ignore[attr-defined]
    server.archive_index_path = Path(args.archive_index)  # type: ignore[attr-defined]
    server.static_dir = None if args.no_ui else Path(args.static_dir)  # type: ignore[attr-defined]
    print(f"Serving {args.catalog} on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
