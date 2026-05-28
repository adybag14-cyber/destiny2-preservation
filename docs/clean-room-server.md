# Clean-room Server Foundation

This project can preserve more than static metadata, but only through clean-room
work.

## Non-goals

- No retail Destiny 2 client compatibility.
- No Bungie protocol compatibility.
- No authentication, entitlement, anti-cheat, DRM, or encryption bypass.
- No extracted proprietary client assets.

## Goal

Build an original open-source preservation server that can host community-made
mechanics experiments, archived metadata browsers, and eventually playable
homages or educational simulations using original/open assets.

## Separation of work

Research notes should describe behavior at a high level:

- Activity structure.
- Reward loop shape.
- Encounter-state concepts.
- Inventory and progression concepts.

Implementation should use only:

- Public manifest metadata.
- Public documentation.
- Research notes that contain no packet captures, decrypted traffic, proprietary
  code, or extracted assets.
- Original code and original/open assets.

## Current scaffold

`scripts/serve_cleanroom.py` serves `data/cleanroom/world.json` as a tiny
original-data HTTP service:

- `GET /health`
- `GET /world`
- `GET /activities`
- `GET /activities/{id}`

This gives future work a concrete server process and API surface without
pretending to be Bungie's service.

