# Architecture

The preservation system has four layers.

## 1. Archive ingest

Collect immutable snapshots from public sources:

- Bungie.net Destiny 2 manifest metadata.
- Manifest SQLite files referenced by the public manifest response.
- Public news posts, patch notes, and help documentation.
- Community-authored notes with clear provenance.

Every snapshot should record:

- Source URL.
- UTC fetch time.
- Upstream version string when available.
- SHA-256 hash.
- Local path.
- Byte counts and hashes should verify the stored local files, not only a
  normalized in-memory representation.

The generated archive index under `storage/archive-index/` summarizes every
known storage artifact by role, size, SHA-256 hash, and snapshot metadata so
long-running home archives can prove what they currently hold.

## 2. Catalogue

Normalize archived data into queryable tables:

- Definitions by type and hash.
- Localized display names and descriptions.
- Activity, item, triumph, vendor, socket, plug, and damage-type metadata.
- Relationships between definitions.

The catalogue should be reproducible from raw snapshots.

The first implementation uses local SQLite so a single Linux host can rebuild
and serve the archive without Postgres, MinIO, or a package manager. Postgres
and object storage remain optional scaling paths.

The catalogue also stores a generated `definition_references` table. It walks
public manifest JSON for hash reference fields and records both outgoing links
from a source definition and reverse links back to referenced definitions.

## 3. Preservation API

Expose local read-only endpoints for tools:

- Snapshot inventory.
- Archive artifact inventory.
- Definition lookup.
- Definition reference lookup.
- Full-text search.
- Diff between manifest versions.
- Export bundles for offline mirrors.
- Metrics for simple home-server monitoring.

This API is for archives, not retail-client compatibility.

The first API is a dependency-free Python HTTP service over the local catalogue.
It should remain read-only and deterministic: if the archived snapshot does not
change, API results should not change.

Static mirror bundles are generated from the same archived artifacts. They copy
selected immutable files into a checksum-indexed directory with a plain HTML
index so an archive can still be browsed when Python services are not running.

## 4. Clean-room simulation

Long-term gameplay preservation should be a clean-room project:

- Original server code.
- Original/open assets.
- Mechanics implemented from public behavior descriptions.
- No retail-client protocol compatibility unless Bungie grants permission or
  releases suitable materials.
