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

## Snapshot public web sources

```bash
python3 scripts/archive_pages.py
```

The source list lives at `sources/public-pages.txt`. Snapshots are written under
`storage/pages/` with response metadata and SHA-256 hashes.

## Snapshot Bungie news bodies

Bungie's public news RSS API requires an API key. If you have one:

```bash
BUNGIE_API_KEY=... python3 scripts/archive_bungie_news.py
```

Snapshots are written under `storage/news/`. This can preserve richer article
body JSON than the JavaScript app shell at the public article URL.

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
raw JSON for each manifest row, and generated definition reference links.

## Serve the local preservation API

```bash
python3 scripts/serve_catalog.py --host 127.0.0.1 --port 8765
```

Open the browser UI:

```bash
http://127.0.0.1:8765/ui
```

Probe the API from another shell:

```bash
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/metrics
curl http://127.0.0.1:8765/archive-index
curl 'http://127.0.0.1:8765/archive-index/artifacts?role=manifest_world_sqlite'
curl http://127.0.0.1:8765/stats
curl 'http://127.0.0.1:8765/definitions?type=DestinyInventoryItemDefinition&q=hand%20cannon&limit=5'
curl 'http://127.0.0.1:8765/definitions/DestinyInventoryItemDefinition/3655393761/referenced-by?limit=5'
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
The clean-room simulation service has a companion unit at
`deploy/systemd/d2-preservation-cleanroom.service`.

For unattended refreshes, install
`deploy/systemd/d2-preservation-refresh.service` and
`deploy/systemd/d2-preservation-refresh.timer`. The timer refreshes public
snapshots daily, rebuilds the local catalogue, exports a ZIP mirror, and runs
the archive index and healthcheck.

## Export an offline mirror bundle

```bash
python3 scripts/export_catalog.py --zip
```

The export writes one JSONL file per manifest definition type under
`storage/exports/`, plus JSONL reference indexes, and optionally creates a ZIP
archive. This is the simplest format to mirror to cold storage or publish as
open metadata where licensing allows.

## Build a static mirror

```bash
python3 scripts/build_static_mirror.py build
python3 scripts/build_static_mirror.py verify storage/mirrors/MIRROR_NAME
```

The mirror directory contains a static `index.html`, a checksum manifest, and a
`files/` tree with copied public archive artifacts. Serve that directory with
nginx, Caddy, Apache, or a simple file browser.

## Diff two catalogues

```bash
python3 scripts/diff_catalog.py /archive/old/catalog.sqlite storage/catalog/catalog.sqlite --summary-only
```

Use this after recurring snapshots to identify definitions that were added,
removed, or changed between preserved manifest versions.

## Check archive health

```bash
python3 scripts/integrity.py create
python3 scripts/build_archive_index.py build
python3 scripts/healthcheck.py
```

The health check verifies the latest manifest snapshot, extracted SQLite file,
archive inventory index, local catalogue, offline export bundle, public page
archive metadata, per-snapshot byte counts and SHA-256 hashes, and the storage
integrity ledger.

The integrity ledger excludes mutable clean-room state by default. Backups still
include `storage/cleanroom/` so local simulation progress can be migrated.
Generated archive indexes and static mirrors are excluded because they duplicate
rebuildable artifacts.

## Create and verify a cold-storage backup

```bash
python3 scripts/backup_archive.py pack
python3 scripts/backup_archive.py verify storage/backups/storage-backup-YYYYMMDDTHHMMSSZ.zip
```

Restore into an empty target directory:

```bash
python3 scripts/backup_archive.py restore storage/backups/storage-backup-YYYYMMDDTHHMMSSZ.zip --target /srv/d2-restore
```

The restore command refuses to overwrite existing files unless `--overwrite` is
passed.

## Run the clean-room simulation scaffold

```bash
python3 scripts/serve_cleanroom.py --host 127.0.0.1 --port 8770
```

Probe it from another shell:

```bash
curl http://127.0.0.1:8770/world
curl http://127.0.0.1:8770/metrics
curl http://127.0.0.1:8770/activities
curl -X POST http://127.0.0.1:8770/profiles \
  -H 'Content-Type: application/json' \
  -d '{"display_name":"Local Archivist"}'
```

This service uses only original data from `data/cleanroom/world.json`. It is the
place to grow future open-source mechanics experiments without targeting the
retail client.
