# Contributing

This project accepts preservation work that can be maintained in the open.

## Acceptable contributions

- Public Bungie.net API archival improvements.
- Catalogue import, search, export, and validation tooling.
- Clean-room mechanics documentation written at a high level.
- Original code for archive services, local APIs, and clean-room simulations.
- Original/open assets for clean-room experiments.
- Linux deployment, backup, monitoring, and reproducibility improvements.

## Do not contribute

- Retail Destiny 2 packet captures or protocol traces.
- Decompiled, disassembled, or extracted proprietary client code.
- Extracted Bungie assets.
- Anti-cheat, DRM, authentication, entitlement, or encryption bypasses.
- Code intended to make the retail Destiny 2 client connect to a private server.

Run the policy scanner before opening changes:

```bash
python3 scripts/policy_scan.py
```

CI rejects tracked packet captures, client dumps, extracted asset extensions,
and unusually large tracked files.

## Data policy

Code in this repository is MIT licensed unless stated otherwise. Archived public
metadata and page snapshots remain subject to their original owners' rights and
terms. Keep generated archives under `storage/`; do not commit large snapshots
unless the project has reviewed redistribution rights.

## Clean-room notes

High-level notes should describe observable behavior without implementation
secrets. Good notes describe concepts like "three-player cooperative activity
with staged encounters." Bad notes include packet formats, decrypted payloads,
memory offsets, or proprietary scripts.
