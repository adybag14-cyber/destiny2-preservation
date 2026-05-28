# Roadmap

## Phase 0: Source control and scope

- Keep legal boundaries explicit.
- Keep raw archives separate from source code.
- Prefer reproducible scripts over manual downloads.

## Phase 1: Public manifest preservation

- Snapshot `https://www.bungie.net/Platform/Destiny2/Manifest/`.
- Download referenced world-content SQLite files by language.
- Store checksums and fetch metadata.
- Generate an archive inventory index across stored artifacts.
- Add a manifest diff tool.

## Phase 2: Searchable local catalogue

- Parse archived SQLite databases. Done for the current English manifest.
- Index definitions by type, hash, name, and description. Done locally with
  SQLite and FTS when available.
- Provide a local read-only HTTP API. Initial dependency-free server added.
- Index definition relationships and reverse references. Initial generated hash
  reference index added.
- Add a manifest diff tool. Initial catalogue-to-catalogue diff added.
- Export static JSON bundles.
- Build static checksum-indexed mirror bundles for simple offline hosting.

## Phase 3: Public web archive

- Archive Bungie news posts, patch notes, and help pages with source metadata.
- Link posts to manifest versions where possible.
- Keep redistribution review separate from private local archival.

## Phase 4: System documentation

- Document activities, reward structures, economy systems, and progression
  loops from public observation.
- Preserve community guides with attribution and permission where required.

## Phase 5: Clean-room server experiments

- Build a small open-source MMO sandbox inspired by documented mechanics.
- Use original data contracts and original/open assets.
- Avoid retail-client compatibility unless rightsholder permission exists.
