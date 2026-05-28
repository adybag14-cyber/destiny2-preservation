# Destiny 2 Preservation Lab

Linux-first tooling for lawful Destiny 2 preservation work.

This repository is deliberately scoped. It preserves data exposed through
official public surfaces, documents systems at a high level, and builds
clean-room-compatible infrastructure for future community work. It does not
clone Bungie's servers, bypass authentication, evade anti-cheat, decrypt game
traffic, or extract proprietary assets from the game client.

## Current status

Bungie's May 21, 2026 post says the final Destiny 2 live-service content update
is scheduled for June 9, 2026, and that Destiny 2 should remain playable after
active development concludes:

- https://www.bungie.net/7/en/News/Article/d2_may_21_2026
- https://www.bungie.net/platform/destiny2/help/

## First objective

Archive the officially exposed Destiny 2 manifest metadata while it is still
available. The manifest is a public Bungie.net API endpoint containing static
definition metadata used by community tools.

```bash
python3 scripts/archive_manifest.py
```

Optional SQLite manifest download:

```bash
python3 scripts/archive_manifest.py --download-world --language en
```

The script writes versioned snapshots under `storage/manifests/`.

Archive public Bungie pages listed in `sources/public-pages.txt`:

```bash
python3 scripts/archive_pages.py
```

If you have a Bungie API key, archive the richer news RSS API with article
bodies:

```bash
BUNGIE_API_KEY=... python3 scripts/archive_bungie_news.py
```

## Build the local catalogue

```bash
python3 scripts/build_catalog.py
```

The importer reads the latest archived SQLite manifest and writes a normalized,
searchable local catalogue to `storage/catalog/catalog.sqlite`.

Start the read-only local API:

```bash
python3 scripts/serve_catalog.py
```

Open the local browser UI at `http://127.0.0.1:8765/ui`.

Useful endpoints:

- `GET /health`
- `GET /metrics`
- `GET /archive-index`
- `GET /archive-index/artifacts?role=manifest_world_sqlite`
- `GET /stats`
- `GET /snapshots`
- `GET /definitions?type=DestinyInventoryItemDefinition&q=hand cannon`
- `GET /definitions/DestinyInventoryItemDefinition/3655393761`
- `GET /definitions/DestinyInventoryItemDefinition/3655393761/referenced-by`
- `GET /definitions/DestinyActivityDefinition/1234/references`

Container path:

```bash
docker compose up --build catalog-api
```

Create an offline JSONL export bundle:

```bash
python3 scripts/export_catalog.py --zip
```

Diff two generated catalogue files:

```bash
python3 scripts/diff_catalog.py old.sqlite new.sqlite --summary-only
```

Check local archive health:

```bash
python3 scripts/policy_scan.py
python3 scripts/integrity.py create
python3 scripts/build_archive_index.py build
python3 scripts/healthcheck.py
```

Create a cold-storage ZIP backup:

```bash
python3 scripts/backup_archive.py pack
python3 scripts/backup_archive.py verify storage/backups/storage-backup-YYYYMMDDTHHMMSSZ.zip
```

The integrity ledger is for immutable archive artifacts and excludes mutable
clean-room state and generated archive indexes by default. ZIP backups include
clean-room state. The healthcheck also verifies per-snapshot byte counts and
SHA-256 hashes recorded by manifest and page archive metadata.

Build a static offline mirror that can be hosted without Python:

```bash
python3 scripts/build_static_mirror.py build
python3 scripts/build_static_mirror.py verify storage/mirrors/MIRROR_NAME
```

Static mirrors are generated under `storage/mirrors/` and are excluded from
integrity ledgers and backups because they duplicate rebuildable artifacts.

## Repository layout

- `CONTRIBUTING.md` - contribution rules for lawful preservation work.
- `scripts/archive_manifest.py` - public manifest snapshot tool.
- `scripts/archive_bungie_news.py` - optional API-key-based news body archive.
- `scripts/archive_pages.py` - immutable public web page snapshot tool.
- `scripts/build_catalog.py` - converts archived manifest SQLite files into a
  normalized local catalogue, including reverse-reference indexes.
- `scripts/diff_catalog.py` - compares two generated catalogue SQLite files.
- `scripts/export_catalog.py` - exports the local catalogue as JSON/JSONL
  bundles for offline mirrors.
- `scripts/healthcheck.py` - verifies local snapshots, catalogue, exports, and
  page archives.
- `scripts/build_archive_index.py` - creates a JSON/HTML inventory of archived
  artifacts and verifies listed checksums.
- `scripts/policy_scan.py` - rejects prohibited tracked packet captures, client
  dumps, extracted assets, and oversized source files.
- `scripts/integrity.py` - creates and verifies SHA-256 ledgers for storage.
- `scripts/backup_archive.py` - packs, verifies, and restores storage ZIP
  backups.
- `scripts/build_static_mirror.py` - creates checksum-indexed static mirrors for
  offline hosting.
- `scripts/serve_catalog.py` - dependency-free read-only HTTP API for the
  catalogue.
- `deploy/systemd/` - Linux service template for the catalogue API.
  Also includes a clean-room API unit and daily refresh timer for unattended
  home-server archival.
- `docs/legal-boundaries.md` - explicit lines this project will not cross.
- `docs/architecture.md` - preservation system shape.
- `docs/static-mirror.md` - static offline mirror workflow.
- `docs/roadmap.md` - staged preservation plan.
- `docs/runbook-linux.md` - basic Linux home-server workflow.
- `web/` - dependency-free catalogue browser served by `serve_catalog.py`.
- `docker-compose.yml` - optional local services for long-term storage.

## What "server" means here

The near-term server is a preservation server: it stores manifests, catalogues
metadata, serves searchable archives to local tools, and can host clean-room
simulation experiments using original/open assets.

It is not an unauthorized Destiny 2 private server.

## Clean-room simulation foundation

The repo includes a tiny original-data simulation server scaffold:

```bash
python3 scripts/serve_cleanroom.py
```

It serves only data from `data/cleanroom/world.json`. This is a legal foundation
for future mechanics experiments, not a retail-client protocol target.

Create a local clean-room profile:

```bash
curl -X POST http://127.0.0.1:8770/profiles \
  -H 'Content-Type: application/json' \
  -d '{"display_name":"Local Archivist"}'
```

Useful clean-room endpoints include `GET /health`, `GET /metrics`,
`GET /state`, `POST /profiles`, `POST /profiles/{id}/sessions`, and
`POST /sessions/{id}/complete`.

Container path:

```bash
docker compose up --build cleanroom-api
```
