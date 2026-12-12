# Contributing to RatoNet

> Issues e pull requests em português também são bem-vindos.

Thanks for helping. This guide covers four things: how to run RatoNet locally, how to
test it, the conventions the code follows, and what a pull request needs.

For security problems, do not open a public issue. Follow [SECURITY.md](SECURITY.md).

## Run it locally

You need Python 3.9 or newer. FFmpeg is needed for video and for the media tests. gpsd
and the BELABOX `srtla_send`/`srtla_rec` binaries are optional.

```bash
git clone https://github.com/Captando/RatoNet.git
cd RatoNet
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip   # editable installs need pip 21.3+
pip install -e '.[dev]'
cp .env.example .env
```

To use the admin panel, set `ADMIN_TOKEN` in `.env` to at least 24 characters:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Start the server:

```bash
python -m ratonet.dashboard.main   # same app as python -m ratonet.server.main
```

Then open <http://localhost:8000>. The panels are at `/panel/`, `/admin/` and `/pwa/`.

Start a field agent against your local server:

```bash
python -m ratonet.field.setup        # interactive: registers a streamer and writes .env
python -m ratonet.field.main         # telemetry only
python -m ratonet.field.main --video # also sends video over SRT (needs FFmpeg)
```

The agent accepts `ws://` only for localhost. Configuration comes from environment
variables, which `ratonet/config.py` reads. `.env.example` lists them.

## Run the tests

```bash
pytest -q
```

Tests live in `tests/`. `asyncio_mode = "auto"` is set, so `async def` tests need no
decorator.

The browser tests and the media tests are opt-in.

Browser tests use Playwright and Chromium:

```bash
pip install -e '.[dev,browser]'
python -m playwright install chromium
RATONET_BROWSER_TEST=1 pytest -q tests/test_browser.py
```

Media tests use real SRT to FFmpeg to RTMP. They need FFmpeg with SRT support and
`ffprobe`. Check with `ffmpeg -hide_banner -protocols | grep -w srt`; Homebrew's
default FFmpeg lacks it, and the tests fail without it:

```bash
RATONET_MEDIA_TEST=1 pytest -q tests/test_media_integration.py
```

Build the field agent bundle:

```bash
python scripts/build_field_bundle.py   # writes dist/ratonet-field.tar.gz
```

CI (`.github/workflows/tests.yml`) runs on every push and pull request:

- The unit suite on Python 3.9 and 3.12.
- On Python 3.11 with FFmpeg: the whole suite with `RATONET_BROWSER_TEST=1` and
  `RATONET_MEDIA_TEST=1`, then the bundle build.

## Project layout

```
ratonet/
├── common/      # logger, WebSocket protocol
├── config.py    # settings from environment variables
├── dashboard/   # FastAPI app: API, WebSockets, admin
├── field/       # field agent: telemetry, encoder, bonding, setup wizard
└── server/      # SRT inputs, RTMP relay, video health, OBS control
```

## Code conventions

The project has no linter or formatter configured. Match the code around your change.

**Python**

- Keep Python 3.9 compatibility, because Raspberry Pi OS Bullseye ships 3.9.
  - Use `Optional[X]`, `List[X]` and `Dict[K, V]` from `typing`, not `X | None`.
  - Most modules start with `from __future__ import annotations`.
- Do not create asyncio primitives (locks, events, queues) at import time. Create them
  inside a running loop.
- New settings go in `ratonet/config.py`, under the matching prefix (`DASHBOARD_`,
  `FIELD_`, `SRT_`, ...). Document them in `.env.example` and the README.
- Validate input at the boundary, with Pydantic models and limits in
  `ratonet/dashboard/models.py`.
- Never log secrets. Never put API keys in URLs.
- Comments explain why, not what. Existing comments are mostly in Portuguese. English is
  fine too.
- When code takes a shortcut with a known limit, mark it with a `shortcut:` comment that
  names the limit.

**Frontend**

- Plain HTML and vanilla JavaScript. No framework, no bundler, no build step.
- No CDN. Fonts, icons and Leaflet are served from `static/`.
- Use the tokens in `static/css/tokens.css` and the components in `static/css/base.css`.
  Do not write raw colors.
- Read `design/REGRAS.md` and `design/BASE.md` before you change the UI.
- Animate only `transform` and `opacity`, and respect `prefers-reduced-motion`.
- Escape user content with `RatoNetUI.escapeHTML` from `static/js/dom.js`.

## Issues

Use the issue templates. For bugs, include:

- The component.
- The version or commit.
- Your environment (OS or Raspberry Pi model, Python, FFmpeg).
- Steps to reproduce.
- Logs, with secrets removed.

## Pull requests

1. Fork the repository and create a branch, for example `fix/pwa-queue` or
   `feat/overlay-altitude`.
2. Keep the change focused. Open an issue first for a large change.
3. Open the pull request against `main`. Describe what changed and why.

A pull request is ready when:

- New logic has tests in `tests/`. A bug fix should come with a test that fails without
  it.
- CI is green.
- It contains no secrets: no `.env`, API keys, pull keys, admin tokens, stream keys,
  LivePix tokens or SRT passphrases. Check logs, fixtures and screenshots too.
- The README and `.env.example` are updated when behavior or configuration changes.
- Visual changes include screenshots, on desktop and mobile when the layout differs.

## Commit messages

Follow the style of the history:

- A type prefix and a short summary in lowercase, without a final period.
  - Types: `feat:`, `fix:`, `docs:`, `ci:`, `chore:`.
  - An optional scope: `fix(security):`.
- In English, in the imperative ("add feature", not "added feature").
- When the change needs it, a body that lists what changed and why.

```
fix: stop the agent on close 4000

- two agents with the same key no longer take the stream from each other
```

## License

RatoNet is released under the [MIT License](LICENSE). By submitting a contribution,
you agree that it is licensed under the same terms.
