# Legal Boundaries

This project exists for preservation, research, and community documentation.
It must stay inside boundaries that are defensible for open-source work.

## Allowed work

- Archive public Bungie.net API responses and record source URLs, timestamps,
  checksums, and schema notes.
- Build local catalogues, search indexes, and historical diffs of public
  metadata.
- Document player-facing systems from public materials and personal notes.
- Build clean-room server experiments that use original code, original assets,
  and non-proprietary protocol contracts.
- Prepare import paths for data that Bungie or rightsholders explicitly
  release in the future.

## Disallowed work

- Bypassing Bungie authentication, entitlement checks, rate limits, or platform
  account flows.
- Circumventing anti-cheat, DRM, encryption, certificate pinning, or client
  integrity checks.
- Intercepting, decrypting, replaying, or proxying live Destiny 2 game traffic.
- Distributing copyrighted Bungie assets extracted from the game client.
- Publishing a drop-in private server intended for the retail Destiny 2 client.

## Clean-room rule

If this project ever attempts gameplay simulation, separate roles:

- Researchers may write high-level behavior notes from lawful observation.
- Implementers should work only from those notes and public documentation.
- No proprietary code, packet captures, decrypted traffic, or client dumps
  should enter the implementation repository.

## Data ownership

The repository's source code is open source. Archived Bungie metadata, page
snapshots, names, text, and media paths remain owned by their original
rightsholders and may carry separate terms. Treat local archives as preservation
inputs, and review redistribution rights before publishing generated bundles.

`scripts/policy_scan.py` enforces a source-control guardrail against committing
packet captures, client dumps, extracted assets, and oversized binary-like
files.
