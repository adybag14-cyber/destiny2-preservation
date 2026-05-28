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

`scripts/serve_cleanroom.py` serves `data/cleanroom/world.json` and persists
original local state under `storage/cleanroom/state.json`:

- `GET /health`
- `GET /metrics`
- `GET /world`
- `GET /activities`
- `GET /activities/{id}`
- `GET /state`
- `GET /profiles`
- `GET /profiles/{id}`
- `GET /profiles/{id}/inventory`
- `GET /sessions`
- `GET /sessions/{id}`
- `POST /profiles`
- `POST /profiles/{id}/sessions`
- `POST /sessions/{id}/complete`

This gives future work a concrete server process and API surface without
pretending to be Bungie's service.

## Local state model

The state model is intentionally small and original:

- Profiles have display names, local inventory, simple progression, and stats.
- Sessions bind a profile to an original clean-room activity.
- Completing a session marks original objectives complete and grants original
  local items from `world.json`.
- Every mutation records an append-style event in the JSON state file.

No retail-client identifiers, Bungie entitlements, or Bungie protocol concepts
are used.
