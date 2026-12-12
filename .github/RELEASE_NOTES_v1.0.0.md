# RatoNet v1.0.0

First tagged release of RatoNet. RatoNet is an open-source platform for IRL streaming
that combines:

- A field agent for a Raspberry Pi or any Linux machine that sends video over SRT or SRTLA
  bonding, plus GPS, hardware and network telemetry.
- A server that relays each streamer to their own RTMP destinations.
- A live map, OBS overlays, a streamer panel, an admin panel and a PWA GPS tracker.

## Highlights

- **API keys no longer need to travel in URLs.** REST uses `Authorization: Bearer`.
  WebSocket clients authenticate in their first message. The legacy `?key=` still works,
  and overlay URLs carry the read-only pull key. Rotating the API key closes open
  sessions (4001). Rotating the pull key invalidates old overlay URLs.
- **Path traversal fixed.** Builds before af56d1b served `.env` and the SQLite database
  through `/pwa/`. See step 8 below.
- **Hardened server:**
  - Per-IP rate limits.
  - Size limits on requests and messages.
  - RTMP destinations limited to 5, with internal addresses rejected.
  - Security headers.
  - An admin token of at least 24 characters, compared in constant time.
  - A container that runs without root.
- **Privacy:** the public map shows a streamer only while they are live. Streamers can
  hide their position (`public_location`) or delete their account.
- **New interface** for the map, panels, PWA and overlays. Fonts, icons and Leaflet are
  served locally, with no third-party CDN.
- **OpenStreetMap tiles by default.** Change the provider with `DASHBOARD_MAP_TILE_URL`.
- **More robust field agent.** It waits for the server's `session_ready`, refuses `ws://`
  outside localhost unless `--allow-insecure`, and stops when its key is rejected instead
  of retrying forever. The setup wizard defaults to `wss://`.
- **CI** runs the unit suite on Python 3.9 and 3.12. It also runs browser tests
  (Playwright) and a real SRT to FFmpeg to RTMP media test.

## Upgrading an existing deploy

These steps apply if you run a deploy built from `main` before this release.

1. **Back up the database:**

   ```bash
   docker compose stop ratonet && sudo cp -a data "data.bak-$(date +%F)"
   ```

   `data/` belongs to root in older deploys, so the copy needs `sudo`. It copies the
   whole folder, so SQLite's `-wal` and `-shm` files come along.

2. **Check `.env`:**
   - `ADMIN_TOKEN` needs at least 24 characters, or the admin API returns 503. You can
     generate one with
     `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
   - Rename `CORS_ORIGINS` to `DASHBOARD_CORS_ORIGINS`.
   - These settings are no longer read: `RTMP_PRIMARY_URL`, `RTMP_SECONDARY_URL`,
     `SRT_PASSPHRASE`, `SRTLA_REC_PORT` and `HEALTH_THRESHOLD_*`.
3. **Pull and recreate the containers:**

   ```bash
   git pull
   docker compose --profile https up -d --build --force-recreate
   ```

   `docker compose restart` is not enough, for three reasons:
   - Caddy now uses the host network (`network_mode: host`) and proxies to
     `127.0.0.1:8000`. An old Caddy container on the bridge network cannot reach that
     address.
   - The image now runs as a non-root user and has a new entrypoint.
   - `.env` is now read through `env_file`.

   On the host network, Caddy binds ports 80 and 443 itself, so they must be free. This
   needs Docker Engine on Linux, as in the README's VPS setup. Caddy's admin API is off,
   so restart the `caddy` container to apply Caddyfile changes.
4. **Firewall:** open `80/tcp`, `443/tcp` and `9000:9099/udp`. Port 8000 listens only on
   loopback. Port `5001/udp` is no longer used, because SRTLA ports are negotiated per
   session inside the SRT range.
5. **Update the field agents at the same time as the server.**
   - The new agent sends its key in the first WebSocket message. The server still accepts
     `?key=` from older agents.
   - The agent refuses `ws://` outside localhost. Set
     `FIELD_SERVER_WS_URL=wss://<your-domain>/ws/field`.
   - Use `Restart=on-failure` in the systemd unit. The agent exits with code 0 when its
     key is rejected.
   - If you install from the bundle, rebuild it with
     `python3 scripts/build_field_bundle.py`.
6. **Check the RTMP destinations.** The relay uses only the first 5 destinations of a
   streamer and drops the rest without a log. Invalid ones, such as a local or private
   address, are skipped with a warning. Fix them in `/panel/`.
7. **If you use `DB_AUTO_APPROVE=true`:** new accounts get video only after an admin
   confirms them in `/admin/`. Accounts approved before the upgrade keep video.
8. **If an earlier build was reachable from the internet, treat its secrets as leaked.**
   Builds before af56d1b served files outside `static/pwa/` through a `/pwa/` path
   traversal, including `.env` and `data/ratonet.db`.
   - Set a new `ADMIN_TOKEN` and, if you use OBS control, a new `OBS_PASSWORD` (change it
     in OBS too).
   - Replace stream keys at each platform and LivePix tokens.
   - Rotate API keys and pull keys (`/api/me/rotate-key` and `/api/me/rotate-pull-key`).
9. **Keep one Uvicorn worker.** Connections, video processes and ports belong to a single
   process.

## Not in this release

The DJI camera capture and multi-camera switching work is on the `Captando/feat-dji-osmo-capture` branch. It
is not merged into `main` and is not part of v1.0.0.

## Full changelog

See [CHANGELOG.md](https://github.com/Captando/RatoNet/blob/v1.0.0/CHANGELOG.md).
