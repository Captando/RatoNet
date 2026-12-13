English · [Português](README.md)

# RatoNet

[![Tests](https://github.com/Captando/RatoNet/actions/workflows/tests.yml/badge.svg)](https://github.com/Captando/RatoNet/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

RatoNet is an open-source platform for IRL ("in real life") live streaming. It bonds several mobile links over SRTLA/SRT to your own server, shows live GPS on a public map, relays the video over RTMP to Twitch, YouTube, Kick or any RTMP server, and ships OBS overlays, a streamer panel, an admin panel and a GPS web app (PWA).

The Portuguese [README.md](README.md) is the full reference: hardware guide, API, overlays, panels and upgrade notes. This page is the short version.

## Who it is for

- Streamers who broadcast outdoors (roads, expeditions, remote areas), where one mobile link is not enough.
- People who run a VPS for one or more streamers. Each streamer gets an account, their own stream keys and a spot on the shared map.

## How it works

```
 Field agent                           VPS (one FastAPI process)
 Raspberry Pi / laptop                 +-----------------------------+
 +-----------------------+  WSS        | REST API + WebSockets       |
 | GPS (gpsd), hardware, | ----------> | SQLite                      |
 | network telemetry     |  telemetry  | SRT input per streamer      |
 | FFmpeg encoder        | ----------> | FFmpeg RTMP relay           |
 +-----------------------+  SRT/SRTLA  | video health + OBS control  |
                            (bonded)   +-----------------------------+
 Phone (PWA GPS tracker) --- HTTPS --->      |                  |
                                         RTMP |                  | WebSocket / HTTP
                                              v                  v
                              Twitch / YouTube / Kick     Public map, OBS overlays,
                              / custom RTMP               streamer panel, admin
```

- The **field agent** runs on the streamer's hardware. It sends telemetry over an authenticated WebSocket and, with `--video`, encodes the camera with FFmpeg and sends it over SRT (bonded with SRTLA when enabled).
- The **server** gives each streamer an SRT input and starts one FFmpeg relay that feeds all of that streamer's RTMP destinations. It also serves the dashboard, the API and the static pages.
- The **PWA** at `/pwa/` lets a phone share its position when there is no GPS receiver.

## Features

- **Bonding**: SRTLA (the BELABOX `srtla_send`/`srtla_rec` binaries) when enabled, plain SRT otherwise. The server negotiates port, transport and a random per-session SRT passphrase before the encoder starts.
- **Multi-streamer**: up to 25 streamers at once by default (`SRT_MAX_STREAMERS`), each with a 4-port block in `9000-9099/udp`.
- **RTMP relay**: up to 5 destinations per streamer (Twitch, YouTube, Kick or custom), one FFmpeg per streamer, destinations recover independently. Stream URLs are masked in `GET /api/me/destinations`; the owner's panel reads them unmasked.
- **Telemetry**: GPS via gpsd; CPU, temperature, RAM, disk and battery via psutil; RTT, jitter, packet loss and bandwidth per network interface; Starlink (experimental, needs extra gRPC protos).
- **Multi-camera capture**: DJI Osmo over USB (UVC) or DJI Mimo (RTMP) and other webcams opened in parallel (`FIELD_CAMERA_SOURCES`). Cuts without black frames, confirmed by the agent (camera buttons in the streamer panel, or `POST /api/me/camera`), and an automatic cut to the first ready backup after 2 s without frames. See [hardware-streamer/README.md](hardware-streamer/README.md#captura-dji-osmo-e-troca-de-câmera) (Portuguese).
- **Video health**: based on frames FFmpeg actually receives. States UNKNOWN, HEALTHY, DEGRADED (over 2.5 s without frames) and DOWN (over 5 s).
- **OBS automation**: switches between the `LIVE` and `BRB` scenes over OBS WebSocket, with configurable delays to avoid flapping.
- **Public map** (`/`): Leaflet served locally, OpenStreetMap tiles by default, heading-aware markers with name, speed and trail. Place names come from Nominatim reverse geocoding.
- **OBS overlays** (Browser Source): map, speed, location, connection health and LivePix donation alerts. They use a read-only pull key.
- **Streamer panel** (`/panel/`): profile, RTMP destinations, overlay URLs, key rotation, public-location toggle, account deletion.
- **Admin panel** (`/admin/`): approve, crown, rotate keys, remove streamers; live view of who is connected.
- **PWA GPS tracker** (`/pwa/`): installable, foreground `watchPosition` with Wake Lock, offline queue in IndexedDB (up to 1,000 points per streamer).

## Quick start

### Server (Docker Compose + Caddy)

On an Ubuntu 24.04 VPS with a public IP. Point a domain's DNS at the VPS first. On other systems, install Docker Engine with the Compose plugin from [Docker's guide](https://docs.docker.com/engine/install/) instead of the `apt install` line.

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
git clone https://github.com/Captando/RatoNet.git
cd RatoNet
cp .env.example .env
nano .env   # set ADMIN_TOKEN (24+ characters) and RATONET_DOMAIN=live.your-domain.com
docker compose --profile https up -d --build

sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 9000:9099/udp   # SRT/SRTLA inputs
```

Generate a token with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Then open `https://live.your-domain.com`. Caddy gets and renews the certificate; ports 80 and 443 must be reachable. Before an upgrade, stop the container and back up the data folder: `docker compose stop ratonet && sudo cp -a data "data.bak-$(date +%F)"`.

Run a single Uvicorn worker. Connections, video processes and ports live in one process; horizontal scaling is not implemented.

### Local development

Requirements: Python 3.9+, FFmpeg for video. Optional: `srtla_send`/`srtla_rec` for bonding, gpsd for a real GPS.

```bash
git clone https://github.com/Captando/RatoNet.git
cd RatoNet
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip   # editable installs need pip 21.3+
pip install -e ".[dev]"
cp .env.example .env

# dashboard, API, SRT inputs, relay and OBS on http://localhost:8000
# (same app as python -m ratonet.server.main)
python -m ratonet.dashboard.main
```

Or with Docker: `docker compose up -d --build`, then `http://localhost:8000` (bound to loopback). GPS and the Service Worker on a phone need HTTPS.

### Field agent

On a Raspberry Pi or any Linux machine:

```bash
sudo apt install -y python3 python3-venv python3-pip git ffmpeg gpsd gpsd-clients
git clone https://github.com/Captando/RatoNet.git
cd RatoNet
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip   # editable installs need pip 21.3+
pip install -e .

python -m ratonet.field.setup     # interactive setup wizard
python -m ratonet.field.main      # telemetry only
python -m ratonet.field.main --video   # telemetry + video
```

The wizard asks for the server URL (`wss://your-domain/ws/field`), registers you or uses an existing ID and key, detects and tests network interfaces, and writes a `.env` with mode 0600 (`FIELD_SERVER_WS_URL`, `FIELD_STREAMER_ID`, `FIELD_API_KEY`). If `DB_AUTO_APPROVE=false`, an admin must approve the account at `/admin/` first.

Then log in to `https://your-domain/panel/` with your API key to add RTMP destinations and copy overlay URLs. To ship only the agent, `python3 scripts/build_field_bundle.py` builds `dist/ratonet-field.tar.gz` (see [hardware-streamer/README.md](hardware-streamer/README.md)). The Portuguese README has a systemd unit and a hardware shopping list.

## Configuration

Copy `.env.example` to `.env`. Main variables:

| Variable | Default | Purpose |
|---|---|---|
| `RATONET_DOMAIN` | `localhost` | Domain Caddy serves and gets a certificate for |
| `ADMIN_TOKEN` | empty | Admin token, 24+ characters. Shorter or empty: the admin API answers 503 |
| `DASHBOARD_HOST` / `DASHBOARD_PORT` | `0.0.0.0` / `8000` | Bind address of the web server |
| `DASHBOARD_CORS_ORIGINS` | empty (all) | Comma-separated allowed origins; set your domain in production |
| `DASHBOARD_GEOCODER_USER_AGENT` | `RatoNet/1.0 (https://github.com/Captando/RatoNet)` | User-Agent sent to Nominatim; put your own contact in it |
| `DASHBOARD_MAP_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | Tile URL template for the public map |
| `DASHBOARD_MAP_ATTRIBUTION` | OpenStreetMap credit (HTML) | Attribution your tile provider requires, always shown on the map |
| `DB_PATH` | `ratonet.db` | SQLite file |
| `DB_AUTO_APPROVE` | `false` | `true` lets anonymous sign-ups send telemetry and appear on the map; video still needs admin approval |
| `SRT_BASE_PORT` / `SRT_MAX_LINKS` / `SRT_MAX_STREAMERS` | `9000` / `4` / `25` | Port range for SRT inputs; keep it in sync with Compose and the firewall |
| `SRT_LATENCY_MS` | `500` | SRT latency |
| `SRTLA_ENABLED` | `false` | Use SRTLA bonding (needs the binaries on both ends) |
| `RTMP_ALLOW_PRIVATE_HOSTS` | `false` | Accept loopback/private RTMP destinations; for tests only |
| `OBS_HOST` / `OBS_PORT` / `OBS_PASSWORD` | `localhost` / `4455` / empty | OBS WebSocket connection |
| `OBS_STREAMER_ID` | empty | Streamer whose video health drives OBS; empty disables scene switching |
| `OBS_SCENE_LIVE` / `OBS_SCENE_BRB` | `LIVE` / `BRB` | Scene names |
| `FIELD_SERVER_WS_URL` | `ws://localhost:8000/ws/field` | Agent: server to connect to. Server: URL handed to streamers; left at the default, it is derived from the request (`https` gives `wss`) |
| `FIELD_VIDEO_DEVICE` / `FIELD_AUDIO_DEVICE` | `/dev/video0` / empty | Capture devices on the field agent. Empty audio: silence for `/dev/videoN`, DirectShow without `:audio=`, AVFoundation without an audio index (`0:none`) and multi-camera, the input's own audio otherwise; `silence` and `none` force it |
| `FIELD_AUDIO_FORMAT` | `alsa` | Backend of `FIELD_AUDIO_DEVICE`: `alsa`, `pulse`, `dshow` or `avfoundation` |
| `FIELD_CAMERA_SOURCES` | `[]` | JSON list of cameras in backup priority order (`id`, `device`, optional `model` and `transport`); empty uses `FIELD_VIDEO_DEVICE` |
| `FIELD_ACTIVE_CAMERA` | empty (first) | Camera `id` on air at start |

**Map tiles.** The default is the OpenStreetMap tile server. Its [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) does not allow heavy traffic. If your map gets many visitors, set `DASHBOARD_MAP_TILE_URL` to another provider and `DASHBOARD_MAP_ATTRIBUTION` to the credit that provider requires. Visitors' browsers download the tiles directly.

## Security

- **Bearer auth.** `/api/me*` and `POST /api/location` take the API key in `Authorization: Bearer <key>`. Admin routes take `ADMIN_TOKEN` the same way. Overlays use a separate read-only pull key.
- **WebSocket auth.** On `/ws/field/{streamer_id}` the first client message must be `{"type": "auth", "key": "..."}` within 10 s, so the key stays out of URLs and logs (`?key=` still works for old clients). Close codes: 4001 bad key, 4003 not approved, 4008 timeout, 4029 rate limited.
- **Key rotation.** `POST /api/me/rotate-key` drops open sessions with 4001; `POST /api/me/rotate-pull-key` replaces the overlay key. Admins can rotate a streamer's key too.
- **Optional public position.** Position is public only while live, and a streamer can hide it (`{"public_location": false}` or the panel toggle). Overlays still get it.
- **Rate limiting** (in memory, per IP, IPv6 per /64): sign-up 5 per hour; API key failures 20 per 5 minutes; admin token failures 10 per 15 minutes.
- **Transport.** Random SRT passphrase per session. The field agent refuses `ws://` outside localhost unless `--allow-insecure`.
- **RTMP destinations.** Loopback, private and link-local addresses are refused. Stream URLs are masked in `GET /api/me/destinations`; the owner's panel reads them unmasked.
- **Container.** The app runs as the unprivileged `ratonet` user; `.env` is passed as environment, not mounted; port 8000 is bound to loopback.
- **Caddy.** Automatic HTTPS, HSTS, 1 MB request body limit, admin API off.
- **Account deletion.** `DELETE /api/me` removes the account, keys, destinations and LivePix token.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Development and tests

```bash
pip install --upgrade pip
pip install -e ".[dev]"
pytest
```

Browser and real media tests are opt-in:

```bash
pip install -e '.[dev,browser]'
python -m playwright install chromium
RATONET_BROWSER_TEST=1 pytest -q tests/test_browser.py
RATONET_MEDIA_TEST=1 pytest -q tests/test_media_integration.py
```

The media test needs FFmpeg with SRT support. Check with `ffmpeg -hide_banner -protocols | grep -w srt`; Homebrew's default FFmpeg lacks it. It streams synthetic video over encrypted SRT to two local RTMP receivers and checks the output with `ffprobe`. No platform accounts are used.

CI ([Tests](.github/workflows/tests.yml)) runs on every push and pull request: the unit suite on Python 3.9 and 3.12, and a regression job on Python 3.11 with FFmpeg, Playwright Chromium, both opt-in suites and the field bundle build.

There is no frontend build step: pages are plain HTML, CSS and JavaScript.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, conventions and the pull request flow. Bugs and ideas go to [GitHub Issues](https://github.com/Captando/RatoNet/issues).

## License

MIT. See [LICENSE](LICENSE).
