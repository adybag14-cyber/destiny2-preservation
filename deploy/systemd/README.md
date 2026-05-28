# systemd Deployment

This is the minimal Linux service path for the read-only catalogue API.

Assumed install layout:

- Repository checkout: `/opt/d2-preservation`
- Catalogue path: `/opt/d2-preservation/storage/catalog/catalog.sqlite`
- Service user: `d2preserve`

## Install

```bash
sudo useradd --system --home /opt/d2-preservation --shell /usr/sbin/nologin d2preserve
sudo chown -R d2preserve:d2preserve /opt/d2-preservation
sudo cp deploy/systemd/d2-preservation-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now d2-preservation-api.service
```

## Probe

```bash
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/metrics
curl http://127.0.0.1:8765/stats
```

The service is read-only and binds to localhost by default. Put a reverse proxy
in front of it only if you want LAN access.

## Run clean-room simulation service

The clean-room service stores original local simulation state under
`/opt/d2-preservation/storage/cleanroom/state.json`.

```bash
/usr/bin/python3 /opt/d2-preservation/scripts/serve_cleanroom.py \
  --host 127.0.0.1 \
  --port 8770 \
  --world /opt/d2-preservation/data/cleanroom/world.json \
  --state /opt/d2-preservation/storage/cleanroom/state.json
```

Probe clean-room metrics:

```bash
curl http://127.0.0.1:8770/metrics
```

## Install refresh timer

The refresh service writes to `/opt/d2-preservation/storage` and runs:

1. Manifest archive.
2. Public page archive.
3. Catalogue rebuild.
4. Offline export.
5. Integrity ledger refresh.
6. Archive inventory index refresh.
7. Healthcheck.

```bash
sudo cp deploy/systemd/d2-preservation-refresh.service /etc/systemd/system/
sudo cp deploy/systemd/d2-preservation-refresh.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now d2-preservation-refresh.timer
```

Run one refresh immediately:

```bash
sudo systemctl start d2-preservation-refresh.service
sudo journalctl -u d2-preservation-refresh.service -n 100 --no-pager
```

If you want the optional Bungie news-body archive, set `BUNGIE_API_KEY` in a
systemd environment file and add `archive_bungie_news.py` to the refresh service.
