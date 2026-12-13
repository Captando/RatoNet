# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Camera buttons in the streamer panel. In multi-camera mode the field agent reports its camera
  IDs and the one on air (new `cameras` message, sent only when something changes), `GET /api/me`
  returns them as `cameras`, and the panel shows one button per camera that calls
  `POST /api/me/camera`. Only the owner sees the camera IDs; they are not sent to the public map.
  Needs the field agent and the server updated together; an older agent just shows no buttons.

## [1.1.0] - 2026-12-12

Camera capture for DJI Osmo and multi-camera setups. Update the field agent and the server
together: an older agent does not answer the cut command, and the request ends in 504.
See the [release notes](.github/RELEASE_NOTES_v1.1.0.md).

### Added

- Multi-camera capture on the field agent. `FIELD_CAMERA_SOURCES` lists the cameras in
  backup priority order: DJI Osmo over USB (UVC), DJI Mimo over RTMP, or any V4L2,
  DirectShow or AVFoundation webcam. Each camera runs its own FFmpeg decoder in
  parallel, and one program goes out over the negotiated SRT or SRTLA link. Cuts do not
  restart the encoder and do not insert black frames. New settings:
  `FIELD_ACTIVE_CAMERA`, `FIELD_VIDEO_FPS` and `FIELD_AUDIO_FORMAT`.
- DJI compatibility matrix. A model is accepted only on the transports DJI documents
  for it (webcam or Mimo livestream); other combinations fail at start.
- Confirmed cut: `POST /api/me/camera` sends `select_camera` to the streamer's own field
  session and waits up to 5 s for the new `camera_result` message. The cut succeeds only
  if the camera delivered a frame in the last 2 s; otherwise the current camera stays on
  air and the response says which one it is.
- Automatic backup. If the camera on air drops or stops delivering frames for 2 s, the
  first ready camera in the list takes over. A failed camera is reopened on its own and
  waits in reserve until a manual cut brings it back.
- `FIELD_AUDIO_DEVICE` accepts `silence` and `none`, and, with `FIELD_AUDIO_FORMAT`, a
  master microphone over ALSA, PulseAudio, DirectShow or AVFoundation. Multi-camera
  sends AAC silence by default.
- `FIELD_VIDEO_DEVICE` accepts `/dev/v4l/by-id/...` and `dshow:NAME`. Like `/dev/videoN`,
  they get silence when `FIELD_AUDIO_DEVICE` is empty. So does `avfoundation:N:none`.
- An invalid video setting (`FIELD_CAMERA_SOURCES`, `FIELD_ACTIVE_CAMERA`,
  `FIELD_AUDIO_FORMAT`, bitrate) stops `--video` at start, before it connects.

### Changed

- In single-camera capture, the encoder adds `-shortest` whenever audio comes from a
  separate input (silence, a microphone or the test tone), so a camera that drops still
  ends FFmpeg and the monitor restarts it. Multi-camera never stops sending video, so a
  master microphone that drops leaves the program on air without audio.

### Security

- `POST /api/me/camera` uses the same authentication as the other `/api/me` routes:
  `Authorization: Bearer`, the legacy `?api_key=`, and the same rate limit on failed
  keys. It also requires the account to be confirmed by an admin, the rule that already
  gates video on `/ws/field`; accounts approved only by `DB_AUTO_APPROVE` get 403.
- A request body with a lone surrogate (`"\ud800"`) gets 422 instead of a 500 with a
  traceback in the log.
- Only the field session that received a `select_camera` command can confirm it. GPS
  sessions, other streamers and dashboard clients cannot trigger or answer a cut. The
  agent checks `camera_id` and `request_id` before acting.

## [1.0.0] - 2026-12-12

First tagged release. Before it, `main` had no releases. The Changed, Security and
Removed sections describe differences from those earlier commits. They matter if you
already run a deploy built from `main`. See the upgrade steps in the
[release notes](.github/RELEASE_NOTES_v1.0.0.md).

### Added

- Field agent (`ratonet-field`, `python -m ratonet.field.main`). It collects GPS
  through gpsd, hardware data through psutil (CPU, temperature, RAM, disk, battery) and
  per-interface network metrics (RTT, jitter, packet loss, bandwidth). Starlink telemetry
  over gRPC is experimental and needs protos that are not shipped with RatoNet.
- Video from the field with `--video`: FFmpeg sends SRT to the server. SRTLA bonding
  works with the BELABOX `srtla_send`/`srtla_rec` binaries. Without them, the session
  falls back to direct SRT.
- Session negotiation: the server sends port, transport and a random SRT passphrase in
  `session_ready` before the encoder starts.
- Setup wizard (`ratonet-field-setup`, `python -m ratonet.field.setup`). It registers a
  streamer or reuses existing credentials, then detects and tests network interfaces.
  It writes a `.env` with mode 0600.
- `scripts/build_field_bundle.py` builds `dist/ratonet-field.tar.gz`. The bundle holds
  only the field agent, the shared modules and their config.
- Server (`ratonet-server`, `python -m ratonet.server.main`). One FastAPI process runs
  the dashboard, the API, the WebSockets, the SRT inputs, the RTMP relays and OBS control.
- One SRT input per streamer, from a bounded and reusable UDP port range. The default is
  `9000-9099/udp`: 25 blocks of 4 ports.
- Per-streamer RTMP relay to up to 5 destinations (Twitch, YouTube, Kick or any
  RTMP/RTMPS server). One H.264/AAC input feeds every enabled destination through FFmpeg
  `tee`, and each destination recovers on its own.
- Video health based on frames FFmpeg actually receives: UNKNOWN, HEALTHY, DEGRADED
  (no frame for over 2.5 s) and DOWN (over 5 s).
- OBS WebSocket automation. It switches between the LIVE and BRB scenes for the streamer
  set in `OBS_STREAMER_ID`, with configurable delays, and reconnects if OBS restarts.
- Public dashboard at `/`: full-screen live map, list of live streamers and telemetry for
  the selected one. Updates arrive over `/ws/dashboard`. Place names come from
  OpenStreetMap Nominatim.
- Streamer panel at `/panel/`: live status, profile, map privacy, RTMP destinations,
  overlay URLs, LivePix token, key rotation and account deletion.
- Admin panel at `/admin/`: approve, crown, rotate a streamer's key or remove a streamer,
  plus a live view of connected streamers.
- OBS overlays for Browser Source in `static/overlays/`: map, speed, location, health
  and LivePix donation alerts. Overlays read data with the streamer's read-only pull key.
- PWA GPS tracker at `/pwa/`, installable on the phone. It shares position in the
  foreground (`watchPosition` and Wake Lock). It runs as a separate GPS session
  (`source=gps`) next to the hardware agent, and recent phone GPS wins. Points wait in an
  IndexedDB queue (up to 1,000 per streamer) and leave it only after the server confirms.
- REST API for registration, profile, destinations, overlays, location push, health and
  status, plus admin endpoints. Each streamer gets an API key (write) and a pull key
  (read-only).
- Key rotation: `POST /api/me/rotate-key`, `POST /api/me/rotate-pull-key` and
  `POST /api/admin/streamers/{id}/rotate-key`.
- Account deletion with `DELETE /api/me`.
- Map privacy: `public_location` hides a streamer's position from the public map. Overlays
  still receive it.
- `GET /api/map` returns the map tile URL and attribution, set with
  `DASHBOARD_MAP_TILE_URL` and `DASHBOARD_MAP_ATTRIBUTION`.
- Docker image and Compose file. The optional `https` profile adds Caddy with automatic
  certificates.
- Test suite (pytest), plus opt-in browser tests (Playwright, `RATONET_BROWSER_TEST=1`)
  and opt-in media tests (real SRT to FFmpeg to RTMP, `RATONET_MEDIA_TEST=1`).
- GitHub Actions CI. It runs the unit suite on Python 3.9 and 3.12, and the browser and
  media tests on Python 3.11 with FFmpeg. It also builds the field bundle.
- Hardware guide and step-by-step Raspberry Pi setup in the README, with a systemd unit.

### Changed

- New interface (the "warm glass" direction), with its own design tokens and components
  (`static/css/tokens.css`, `static/css/base.css`), a small UI script (`static/js/ui.js`)
  and an SVG icon sprite. The dashboard, the panels, the PWA and the overlays now use it.
  Design rules live in `design/REGRAS.md`.
- New pin-rat symbol, favicons, app icons and Open Graph image in `static/brand/`.
- Fonts (Barlow Semi Condensed, Atkinson Hyperlegible Next and Mono) and Leaflet 1.9.4
  are served locally. Pages make no requests to font or script CDNs.
- The map uses OpenStreetMap tiles, darkened with CSS, instead of CARTO. The provider can
  be changed with `DASHBOARD_MAP_TILE_URL`.
- New PWA manifest (`id`, `scope`, PNG icons including a maskable one). The service
  worker (cache `ratonet-pwa-v4`) also caches the shared CSS, JS, fonts and icons.
- `/` writes absolute `og:image`, `og:url` and canonical URLs, so link previews work.
- HTML and static files are gzip-compressed and sent with `Cache-Control: no-cache`, so
  browsers revalidate them by ETag.
- The public map shows a streamer's position and Live badge only while they are live:
  video reaches the server, or the PWA is sharing position. An agent that is only
  powered on does not appear.
- With `DB_AUTO_APPROVE=true`, new accounts get telemetry and the map right away. Video
  waits for admin confirmation (`approved_by_admin`). Accounts approved before this column
  existed keep video.
- The field agent waits for `session_ready` before it starts video.
- The field agent stops instead of reconnecting when the server closes with 4000 (session
  replaced), 4001 (invalid or rotated key) or 4003 (not approved). It waits 60 s after
  4029 (too many attempts).
- Encoder: with a V4L2 camera, audio comes from the ALSA device in `FIELD_AUDIO_DEVICE`,
  or a silent track if it is empty. FFmpeg exits when the camera drops, so the agent
  restarts it. FFmpeg errors are logged as WARNING.
- The SRTLA sender restarts with a backoff from 3 s to 60 s.
- GPS readings without a fix or at (0, 0) are ignored. The gpsd collector has a timeout.
- `POST /api/location` refuses points outside the live window (older than 60 s, or more
  than 30 s in the future). The PWA queue drops points older than 60 s.
- SQLite runs in WAL mode with a 5 s busy timeout, reads rows by column name and adds
  missing columns on startup.
- Nominatim requests round coordinates to 3 decimals and reuse one HTTP client. After a
  403 or 429 they pause for 10 minutes. `DASHBOARD_GEOCODER_USER_AGENT` identifies the
  installation.
- Streamer names are unique, ignoring case. A duplicate name returns 409.
- Dashboard broadcasts are coalesced to at most one every 0.2 s per streamer.
- Locks are per streamer instead of global. Closing a replaced session has a timeout.
- Docker:
  - The server runs as the unprivileged `ratonet` user.
  - `.env` is passed with `env_file` instead of being mounted.
  - Docker logs rotate at 3 files of 10 MB.
  - Port 8000 is bound to `127.0.0.1`.
- Caddy (`https` profile) runs on the host network and proxies to `127.0.0.1:8000`, so
  the rate limit sees real client IPs, IPv6 included.
- The CORS setting is now `DASHBOARD_CORS_ORIGINS`. The old `CORS_ORIGINS` is no longer
  read.
- The streamer panel sends only changed fields and shows the reason for a 422.
- The setup wizard accepts a pasted `https://` URL.
- The CI unit job runs on `ubuntu-24.04`, which still provides Python 3.9.

### Security

- API keys go in headers or WebSocket messages, not URLs. REST uses
  `Authorization: Bearer`. WebSocket clients authenticate in the first message
  (`{"type": "auth", "key": ...}`) within 10 s. The legacy `?key=` and `?api_key=`
  parameters still work for older clients.
- Fixed a path traversal in `/pwa/`. Builds from commit 72c9b8f up to abc454c (before
  af56d1b) served files outside `static/pwa/`, including `.env` (`ADMIN_TOKEN`,
  `OBS_PASSWORD`) and the SQLite database with every API key, pull key, stream key and
  LivePix token. The PWA is now served with `StaticFiles`.
- `key=`, `api_key=` and `pull_key=` values are masked in Uvicorn logs, and the access log
  is off.
- Rotating the API key closes the streamer's open sessions with code 4001. Rotating the
  pull key invalidates old overlay URLs.
- `ADMIN_TOKEN` must have at least 24 characters, or the admin endpoints return 503.
  The token is compared in constant time and kept in `sessionStorage` in the browser.
- Admin responses use a field allowlist, so stream keys, LivePix tokens and pull keys
  stay out. Admin actions are logged with the source IP.
- In-memory rate limits per IP (IPv6 counted per /64):
  - Registration: 5 per hour.
  - Failed API keys: 20 per 5 minutes (429, or close 4029 on WebSocket). A valid key
    still passes.
  - Failed admin tokens: 10 per 15 minutes. A blocked IP waits even with the right token.
- Compose trusts `X-Forwarded-For` only from the proxy networks in
  `FORWARDED_ALLOW_IPS`.
- Size limits on registration, profile and telemetry fields. WebSocket messages are
  capped at 64 KiB (`ws_max_size`).
- `/ws/dashboard` accepts at most 1,000 clients, and 20 per IP.
- RTMP destinations:
  - At most 5, and only `rtmp://` or `rtmps://` URLs.
  - No localhost, loopback, private, link-local, other non-global or multicast
    addresses. `RTMP_ALLOW_PRIVATE_HOSTS=true` allows them for tests only.
  - No characters that are special to FFmpeg `tee`.
  - The relay checks them again before use.
- Security headers on every response: `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: strict-origin-when-cross-origin`.
- `X-Frame-Options: DENY` and `frame-ancestors 'none'` on the admin, panel and PWA.
  Overlays are left out because OBS loads them.
- `Cache-Control: no-store` on `/api/me*` and `/api/admin*`. `/api` responses are never
  compressed, which guards against BREACH.
- `GET /api/streamers/{id}` returns only public fields.
- The web pages escape user content with shared helpers (`static/js/dom.js`).
- The wizard defaults to `wss://`. The agent refuses `ws://` outside localhost unless
  started with `--allow-insecure`. The wizard and the server's SQLite database files are
  written with mode 0600.
- Secret fields in the streamer and admin panels (API key, admin token, LivePix token,
  RTMP URLs) are masked as password inputs.
- The location overlay shows no raw coordinates. The admin panel no longer loads avatars
  from ui-avatars.com.
- No third-party CDN is loaded by any page.
- A PWA opened without a GPS point does not publish the agent's position.
- The service worker never caches URLs with a query string. Its cache version was bumped
  to drop entries that might hold `?key=`.
- Caddy sends HSTS, limits request bodies to 1 MB and has its admin API turned off.

### Removed

- Global relay settings `RTMP_PRIMARY_URL` and `RTMP_SECONDARY_URL`. Each streamer sets
  destinations in the panel.
- The shared `SRT_PASSPHRASE`. SRT uses a random passphrase per session.
- `SRTLA_REC_PORT` and the fixed `5001/udp` port. The SRTLA port is negotiated per session
  inside the SRT range.
- `HEALTH_THRESHOLD_*` settings, the old `HealthMonitor`, unused config and the unused
  `expeditions` table.
- The duplicate field agent sources under `hardware-streamer/ratonet/`. The bundle is now
  generated from `ratonet/`.
- Tailwind runtime, Font Awesome, Google Fonts, Inter, Michroma, JetBrains Mono and the
  unpkg copy of Leaflet.
- CARTO map tiles.
- The old SVG PWA icons.
- `srt-tools` from the Docker image. FFmpeg provides the SRT listener.
- Test dependencies from `requirements.txt`. They are in the `dev` extra.

[Unreleased]: https://github.com/Captando/RatoNet/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/Captando/RatoNet/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Captando/RatoNet/releases/tag/v1.0.0
