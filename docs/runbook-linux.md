# Linux Runbook

## Prerequisites

- Python 3.11 or newer.
- Docker Engine with Docker Compose v2, optional for database and object store.
- Enough disk space for repeated manifest snapshots.

## Snapshot the public manifest

```bash
cd destiny2-preservation
python3 scripts/archive_manifest.py
```

Download the English world-content SQLite file:

```bash
python3 scripts/archive_manifest.py --download-world --language en
```

Download every localized world-content SQLite file referenced by the manifest:

```bash
python3 scripts/archive_manifest.py --download-world --all-languages
```

## Start optional storage services

```bash
docker compose up -d postgres minio
```

Postgres listens on `localhost:15432`. MinIO listens on
`http://localhost:19000`, with the console at `http://localhost:19001`.

These services are scaffolding for future catalogue work. The manifest archiver
does not require them.

## Build the local catalogue

After at least one `--download-world` snapshot exists:

```bash
python3 scripts/build_catalog.py
```

This creates `storage/catalog/catalog.sqlite`, a normalized read-only catalogue
containing definition type, signed hash, unsigned hash, display text, icon path,
and raw JSON for each manifest row.

## Serve the local preservation API

```bash
python3 scripts/serve_catalog.py --host 127.0.0.1 --port 8765
```

Probe it from another shell:

```bash
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/stats
curl 'http://127.0.0.1:8765/definitions?type=DestinyInventoryItemDefinition&q=hand%20cannon&limit=5'
```

The API is intentionally read-only. It serves archived public metadata for
preservation tools; it is not a compatibility layer for the retail Destiny 2
client.
