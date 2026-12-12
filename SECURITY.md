# Security Policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 1.1.x   | Yes       |
| 1.0.x   | No. Upgrade to 1.1.x |
| Commits on `main` before v1.0.0 | No. Upgrade to 1.1.x |

## Reporting a vulnerability

Please report vulnerabilities privately. Do not open a public issue, discussion or pull
request.

- **Preferred:** [Report a vulnerability](https://github.com/Captando/RatoNet/security/advisories/new)
  on GitHub (Security tab). Only the maintainers see the report.
- **Or by email:** dev@captando.com.br.

Please include:

- The affected component (see Scope) and the version or commit.
- How the server is deployed, if it matters. For example: Docker Compose with or
  without the `https` profile, `DB_AUTO_APPROVE`, or a proxy in front.
- Steps to reproduce, or a proof of concept.
- The impact: what an attacker can read, change or stop, and what access they need first.
- Logs or screenshots, with secrets removed.

Test only against a deploy you own. Never use other people's API keys, stream keys or
location data.

## What to expect

RatoNet is a small open-source project, so there is no guaranteed response time. Please
give the maintainers reasonable time to release a fix before you disclose the issue
publicly.

## Scope

In scope: code in this repository on `main` and in published releases.

- **Server** (`ratonet/dashboard`, `ratonet/server`): REST API, WebSockets, auth and
  rate limits, SRT inputs, RTMP relay, OBS control, and the Docker, Compose and Caddy
  configuration shipped here.
- **Field agent** (`ratonet/field`): the agent, the setup wizard and the bundle built by
  `scripts/build_field_bundle.py`.
- **PWA GPS tracker** (`static/pwa`).
- **OBS overlays** (`static/overlays`).
- **Public dashboard** (`index.html`), **streamer panel** (`static/panel`) and **admin
  panel** (`static/admin`).

Out of scope:

- Third-party services and software: LivePix, OpenStreetMap tiles and Nominatim,
  streaming platforms, FFmpeg, OBS and the BELABOX SRTLA binaries. Please report those
  upstream.
- Deployments that change the documented safe settings:
  - `DB_AUTO_APPROVE=true`
  - `RTMP_ALLOW_PRIVATE_HOSTS=true`
  - `FORWARDED_ALLOW_IPS=*`
  - `ws://` outside localhost or `--allow-insecure`
  - More than one Uvicorn worker
- Limits the README already documents:
  - The RTMP destination filter checks the address written in the URL, so a DNS name
    that resolves to an internal IP passes. Block the container's outbound traffic to
    internal networks in the firewall.
  - Rate limits are in memory and per process.
  - The legacy `?key=` and `?api_key=` parameters still work for older clients.
- Actions that need a valid `ADMIN_TOKEN`. The admin is trusted.
- Volumetric denial of service, and physical access to the field hardware or the
  streamer's phone.
- Branches other than `main`, such as `Captando/feat-dji-osmo-capture`.
- Scanner output without a demonstrated impact.

## Defenses in the code

This summary helps you see what is intended. Details are in the README and in
`tests/test_security.py`.

**Authentication**

- API keys go in `Authorization: Bearer` (REST) or in the first WebSocket message
  (`{"type": "auth", ...}`, within 10 s).
- The legacy `key=`, `api_key=` and `pull_key=` URL values are masked in Uvicorn logs,
  and the access log is off.
- Streamers can rotate their API key and pull key. Rotating the API key closes open
  sessions (4001). Rotating the pull key invalidates old overlay URLs. An admin can
  rotate a streamer's API key.
- Overlays use a separate read-only pull key.
- `ADMIN_TOKEN` must have at least 24 characters, or the admin API returns 503. It is
  compared in constant time.

**Rate limits and size limits**

- Per-IP rate limits (IPv6 counted per /64):
  - Registration: 5 per hour.
  - Failed API keys: 20 per 5 minutes.
  - Failed admin tokens: 10 per 15 minutes.
- Behind the bundled Caddy, client IPs come from `X-Forwarded-For`, trusted only from
  the proxy networks in `FORWARDED_ALLOW_IPS`.
- Request fields have size limits. WebSocket messages are capped at 64 KiB.
- `/ws/dashboard` accepts at most 1,000 clients, and 20 per IP.

**RTMP destinations**

- At most 5 per streamer, `rtmp://` or `rtmps://` only.
- Localhost and non-global IP addresses are rejected, and so are characters that are
  special to FFmpeg `tee`.
- The relay checks destinations again before use.

**Data exposure**

- Admin responses use a field allowlist. Public streamer data uses a fixed public model.
- Stream URLs are masked in `GET /api/me/destinations`. The owner's panel reads them
  unmasked (`GET /api/me`, `GET /api/me/destinations/full`).
- The public map shows a position only while the streamer is live and has not hidden it
  (`public_location`).

**Headers and caching**

- `nosniff` and a strict `Referrer-Policy` on every response.
- `X-Frame-Options: DENY` and `frame-ancestors 'none'` on the admin, panel and PWA.
- `Cache-Control: no-store` on `/api/me*` and `/api/admin*`.
- No compression on `/api`.

**Transport and storage**

- The wizard defaults to `wss://`. The agent refuses `ws://` outside localhost unless
  `--allow-insecure`.
- The wizard writes `.env` with mode 0600. The server sets its SQLite database files to
  0600.
- The Docker container runs as a non-root user.
- The bundled Caddy sends HSTS, limits request bodies to 1 MB and has its admin API off.
- Pages load no third-party scripts, styles or fonts.
- The PWA service worker never caches URLs with a query string.
