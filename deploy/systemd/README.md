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
curl http://127.0.0.1:8765/stats
```

The service is read-only and binds to localhost by default. Put a reverse proxy
in front of it only if you want LAN access.

