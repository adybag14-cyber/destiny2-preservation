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

## Run the API with Docker Compose

```bash
docker compose up --build catalog-api
```

This mounts `./storage` read-only into the container. Build the catalogue on the
host first with `python3 scripts/build_catalog.py`.

## Run the API with systemd

For a persistent Linux host, use `deploy/systemd/d2-preservation-api.service`.
The unit assumes the repository lives at `/opt/d2-preservation` and the service
user is `d2preserve`; see `deploy/systemd/README.md`.

## Export an offline mirror bundle

```bash
python3 scripts/export_catalog.py --zip
```

The export writes one JSONL file per manifest definition type under
`storage/exports/` and optionally creates a ZIP archive. This is the simplest
format to mirror to cold storage or publish as open metadata where licensing
allows.
