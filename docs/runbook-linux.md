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

