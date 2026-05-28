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

## Repository layout

- `scripts/archive_manifest.py` - public manifest snapshot tool.
- `docs/legal-boundaries.md` - explicit lines this project will not cross.
- `docs/architecture.md` - preservation system shape.
- `docs/roadmap.md` - staged preservation plan.
- `docs/runbook-linux.md` - basic Linux home-server workflow.
- `docker-compose.yml` - optional local services for long-term storage.

## What "server" means here

The near-term server is a preservation server: it stores manifests, catalogues
metadata, serves searchable archives to local tools, and can host clean-room
simulation experiments using original/open assets.

It is not an unauthorized Destiny 2 private server.

