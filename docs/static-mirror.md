# Static Mirror

The static mirror builder creates a self-contained directory that can be served
by nginx, Caddy, Apache, a file browser, or removable media. It copies the
latest public archive metadata, manifest files, catalogue export files, public
page snapshots, archive index, integrity ledger, project documentation, and
original clean-room world data into one checksum-indexed bundle.

Build a mirror:

```bash
python3 scripts/build_static_mirror.py build
```

The output is written under `storage/mirrors/`. Each mirror contains:

- `index.html` - a static browser entry point.
- `mirror-manifest.json` - file list, byte sizes, SHA-256 hashes, and source
  provenance.
- `files/` - copied archive artifacts when build copy mode is enabled.

Verify a mirror:

```bash
python3 scripts/build_static_mirror.py verify storage/mirrors/MIRROR_NAME
```

Or, after building through the default path:

```bash
make verify-static-mirror
```

Generated mirrors are excluded from the immutable integrity ledger and from
storage backups by default because they duplicate artifacts that can be rebuilt
from `storage/`.

This mirror is for public archive preservation. It is not a private server, it
does not target the retail client, and it does not contain proprietary client
assets.
