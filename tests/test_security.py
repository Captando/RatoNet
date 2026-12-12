"""Correções da auditoria: auth por header/1ª mensagem, rotação, privacidade, limites e logs."""

import io
import logging
import logging.config
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ratonet.config import settings
from ratonet.dashboard import db, main as dashboard_main, ratelimit, ws_handler
from ratonet.dashboard.main import app
from ratonet.dashboard.ws_handler import manager

ADMIN_TOKEN = "admin-token-with-more-than-24-chars"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.database, 'path', str(tmp_path / 'sec.db'))
    monkeypatch.setattr(settings.database, 'auto_approve', True)
    monkeypatch.setattr(settings.admin, 'token', ADMIN_TOKEN)
    monkeypatch.setattr(manager, '_update_location', AsyncMock())
    for limiter in (ratelimit.register_limit, ratelimit.api_key_failures, ratelimit.admin_failures):
        limiter.hits.clear()
    with TestClient(app) as c:
        yield c


def register(client, email='s@example.com'):
    response = client.post('/api/register', json={'name': 'Sec', 'email': email})
    assert response.status_code == 200, response.text
    return response.json()


def bearer(key):
    return {'Authorization': f'Bearer {key}'}


def connect_field(client, s, source='field'):
    ws = client.websocket_connect(f"/ws/field/{s['id']}?source={source}")
    session = ws.__enter__()
    session.send_json({'type': 'auth', 'key': s['api_key']})
    assert session.receive_json()['type'] == 'session_ready'
    return ws, session


def close_code(session):
    with pytest.raises(WebSocketDisconnect) as closed:
        session.receive_json()
    return closed.value.code


# --- Logs ---

def test_uvicorn_websocket_log_masks_keys():
    from uvicorn.config import LOGGING_CONFIG
    logging.config.dictConfig(LOGGING_CONFIG)  # o que o uvicorn aplica no startup
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger('uvicorn.error')
    logger.addHandler(handler)
    try:
        logger.info('%s - "WebSocket %s" [accepted]', '1.2.3.4:5678',
                    '/ws/field/abc?key=rn_SECRET&source=gps')
    finally:
        logger.removeHandler(handler)
    assert 'rn_SECRET' not in stream.getvalue()
    assert 'key=***&source=gps' in stream.getvalue()


def test_access_log_masks_keys_and_still_formats():
    from uvicorn.logging import AccessFormatter
    record = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '%s - "%s %s HTTP/%s" %d',
                               ('1.2.3.4:5', 'GET', '/api/overlay/data/x?pull_key=pk_SECRET', '1.1', 200), None)
    assert logging.getLogger('uvicorn.access').filter(record)
    line = AccessFormatter().format(record)
    assert 'pk_SECRET' not in line and 'pull_key=***' in line


# --- Auth REST (C1) e WebSocket (C2) ---

def test_rest_accepts_bearer_header(client):
    s = register(client)
    assert client.get('/api/me', headers=bearer(s['api_key'])).json()['id'] == s['id']
    response = client.post('/api/location', params={'streamer_id': s['id']},
                           headers=bearer(s['api_key']), json={'lat': 1, 'lng': 2})
    assert response.json()['accepted'] is True
    assert client.get('/api/me', headers=bearer('rn_wrong')).status_code == 401


@pytest.mark.parametrize('first', [{'type': 'auth', 'key': 'rn_wrong'}, 'not json', b'\x00binary'])
def test_field_ws_rejects_bad_auth_message(client, first):
    s = register(client)
    with client.websocket_connect(f"/ws/field/{s['id']}") as ws:
        if isinstance(first, dict):
            ws.send_json(first)
        elif isinstance(first, bytes):
            ws.send_bytes(first)
        else:
            ws.send_text(first)
        assert close_code(ws) == 4001
    assert s['id'] not in manager.field_agents


def test_field_ws_auth_timeout(client, monkeypatch):
    s = register(client)
    monkeypatch.setattr(dashboard_main, 'AUTH_TIMEOUT_S', 0.05)
    with client.websocket_connect(f"/ws/field/{s['id']}") as ws:
        assert close_code(ws) == 4008  # link lento: o cliente reconecta, não desiste como no 4001


def test_binary_frames_close_with_1003(client):
    s = register(client)
    with client.websocket_connect('/ws/dashboard') as dashboard:
        dashboard.receive_json()
        dashboard.send_bytes(b'\x01\x02')
        assert close_code(dashboard) == 1003
    ws, field = connect_field(client, s)
    field.send_bytes(b'\x01\x02')
    assert close_code(field) == 1003
    ws.__exit__(None, None, None)


# --- Rotação (C3) ---

def test_rotate_api_key_revokes_old_key_and_closes_sessions(client):
    s = register(client)
    ws, field = connect_field(client, s)
    response = client.post('/api/me/rotate-key', headers=bearer(s['api_key']))
    new_key = response.json()['api_key']
    assert new_key.startswith('rn_') and new_key != s['api_key']
    assert close_code(field) == 4001
    ws.__exit__(None, None, None)
    assert client.get('/api/me', headers=bearer(s['api_key'])).status_code == 401
    assert client.get('/api/me', headers=bearer(new_key)).status_code == 200
    assert s['id'] not in manager.field_agents


def test_rotate_pull_key(client):
    s = register(client)
    new_pull = client.post('/api/me/rotate-pull-key', headers=bearer(s['api_key'])).json()['pull_key']
    assert client.get(f"/api/overlay/data/{s['id']}", params={'pull_key': s['pull_key']}).status_code == 401
    assert client.get(f"/api/overlay/data/{s['id']}", params={'pull_key': new_pull}).status_code == 200


# --- Privacidade da localização (C4) ---

def test_hidden_location_is_removed_from_public_outputs(client):
    s = register(client)
    client.post('/api/location', params={'streamer_id': s['id']}, headers=bearer(s['api_key']),
                json={'lat': -23.5, 'lng': -46.6})
    with client.websocket_connect('/ws/dashboard') as dashboard:
        synced = dashboard.receive_json()['data']['streamers'][0]
        assert synced['gps']['lat'] == -23.5 and synced['location_public'] is True
        ws, field = connect_field(client, s)
        dashboard.receive_json()  # sessão nova
        # Mudança durante a live chega na hora aos dashboards abertos
        assert client.put('/api/me', headers=bearer(s['api_key']), json={'public_location': False}).status_code == 200
        update = dashboard.receive_json()['data']['streamer']
        assert update['gps'] is None and update['location_name'] is None and update['location_public'] is False
        ws.__exit__(None, None, None)
    assert client.get('/api/me', headers=bearer(s['api_key'])).json()['public_location'] is False
    client.post('/api/location', params={'streamer_id': s['id']}, headers=bearer(s['api_key']),
                json={'lat': -22.9, 'lng': -43.2})
    with client.websocket_connect('/ws/dashboard') as dashboard:
        synced = dashboard.receive_json()['data']['streamers'][0]
        assert synced['gps'] is None and synced['location_public'] is False
    listed = client.get('/api/streamers').json()[0]
    assert listed['gps'] is None and listed['location_name'] is None and listed['location_public'] is False
    single = client.get(f"/api/streamers/{s['id']}").json()
    assert single['gps'] is None and single['location_public'] is False
    # O overlay (pull_key, do próprio streamer) continua com a posição
    overlay = client.get(f"/api/overlay/data/{s['id']}", params={'pull_key': s['pull_key']}).json()
    assert overlay['gps']['lat'] == -22.9


async def test_concurrent_config_writes_are_not_lost(tmp_path, monkeypatch):
    import asyncio
    from ratonet.dashboard import routes
    monkeypatch.setattr(settings.database, 'path', str(tmp_path / 'cfg.db'))
    await db.init_db(settings.database.path)
    s = await db.create_streamer('Cfg', 'cfg@example.com', db_path=settings.database.path)
    original = db.update_streamer

    async def slow_update(*args, **kwargs):
        await asyncio.sleep(0.01)  # abre a janela entre ler e gravar
        return await original(*args, **kwargs)

    monkeypatch.setattr(db, 'update_streamer', slow_update)
    await asyncio.gather(routes._update_config(s['id'], livepix_token='t'),
                         routes._update_config(s['id'], public_location=False))
    config = (await db.get_streamer_by_id(s['id'], db_path=settings.database.path))['config']
    assert config == {'livepix_token': 't', 'public_location': False}


# --- Admin (C6, API-12) ---

def test_admin_list_has_only_allowlisted_fields(client):
    s = register(client)
    client.put('/api/me/livepix', headers=bearer(s['api_key']), json={'token': 'lp_secret'})
    rows = client.get('/api/admin/streamers', headers=bearer(ADMIN_TOKEN)).json()
    assert set(rows[0]) == {'id', 'name', 'email', 'avatar_url', 'color', 'is_crown',
                            'approved', 'created_at', 'is_live'}


def test_short_admin_token_is_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings.admin, 'token', 'short-token')
    response = client.get('/api/admin/stats', headers=bearer('short-token'))
    assert response.status_code == 503 and '24' in response.json()['detail']


def test_admin_failures_are_rate_limited(client):
    for _ in range(10):
        assert client.get('/api/admin/stats', headers=bearer('wrong')).status_code == 401
    assert client.get('/api/admin/stats', headers=bearer('wrong')).status_code == 429
    # O token certo também espera: senão o 200 entre os 429 denunciaria o acerto
    assert client.get('/api/admin/stats', headers=bearer(ADMIN_TOKEN)).status_code == 429


def test_admin_rotates_streamer_key(client):
    s = register(client)
    ws, field = connect_field(client, s)
    response = client.post(f"/api/admin/streamers/{s['id']}/rotate-key", headers=bearer(ADMIN_TOKEN))
    new_key = response.json()['api_key']
    assert close_code(field) == 4001
    ws.__exit__(None, None, None)
    assert client.get('/api/me', headers=bearer(s['api_key'])).status_code == 401
    assert client.get('/api/me', headers=bearer(new_key)).status_code == 200
    assert client.post('/api/admin/streamers/nope/rotate-key', headers=bearer(ADMIN_TOKEN)).status_code == 404
    assert client.post(f"/api/admin/streamers/{s['id']}/rotate-key", headers=bearer('wrong')).status_code == 401


# --- Rate limit (C7) ---

def test_register_is_rate_limited(client):
    for i in range(5):
        register(client, f'r{i}@example.com')
    assert client.post('/api/register', json={'name': 'X', 'email': 'x@example.com'}).status_code == 429


def test_api_key_failures_are_rate_limited_rest_and_ws(client):
    s = register(client)
    for _ in range(20):
        assert client.get('/api/me', headers=bearer('rn_guess')).status_code == 401
    assert client.get('/api/me', headers=bearer('rn_guess')).status_code == 429
    with client.websocket_connect(f"/ws/field/{s['id']}") as ws:
        ws.send_json({'type': 'auth', 'key': 'rn_guess'})
        assert close_code(ws) == 4029
    # A key válida passa mesmo do IP bloqueado (CGNAT do 4G divide o IP entre muitos)
    assert client.get('/api/me', headers=bearer(s['api_key'])).status_code == 200
    ws, field = connect_field(client, s)
    ws.__exit__(None, None, None)


def test_rate_limit_key_groups_ipv6_by_64():
    def key(host):
        return ratelimit.client_key(SimpleNamespace(client=SimpleNamespace(host=host)))
    assert key('2001:db8:1:2::1') == key('2001:db8:1:2:ffff::9') == '2001:db8:1:2::/64'
    assert key('2001:db8:1:3::1') != key('2001:db8:1:2::1')
    assert key('::ffff:203.0.113.7') == key('203.0.113.7') == '203.0.113.7'
    assert key('testclient') == 'testclient'
    assert ratelimit.client_key(SimpleNamespace(client=None)) == ''


def test_rate_limiter_caps_keys():
    limiter = ratelimit.RateLimiter(1, 60, max_keys=3)
    for ip in ('a', 'b', 'c', 'd'):
        limiter.hit(ip)
    assert len(limiter.hits) == 3 and 'a' not in limiter.hits
    assert limiter.blocked('d') and not limiter.blocked('a')


# --- Cadastro (API-5, API-14) ---

def test_email_is_normalized_and_race_returns_409(client, monkeypatch):
    register(client, 'Mixed@Example.com')
    assert client.post('/api/register', json={'name': 'X', 'email': ' mixed@EXAMPLE.com '}).status_code == 409
    monkeypatch.setattr(db, 'get_streamer_by_email', AsyncMock(return_value=None))  # simula a corrida
    assert client.post('/api/register', json={'name': 'X', 'email': 'mixed@example.com'}).status_code == 409


# --- server_ws_url (C8) ---

def test_field_config_derives_ws_url_from_request(client, monkeypatch):
    s = register(client)
    assert client.get('https://ratonet.example/api/me/config',
                      headers=bearer(s['api_key'])).json()['server_ws_url'] == 'wss://ratonet.example/ws/field'
    assert client.get('/api/me/config', headers=bearer(s['api_key'])).json()['server_ws_url'] == 'ws://testserver/ws/field'
    monkeypatch.setattr(settings.field, 'server_ws_url', 'wss://configured.example/ws/field')
    config = client.get('/api/me/config', headers=bearer(s['api_key'])).json()
    assert 'FIELD_SERVER_WS_URL=wss://configured.example/ws/field' in config['env_content']


# --- Headers (WEB-9) e teto do dashboard (API-8) ---

def test_security_headers(client):
    admin = client.get('/admin')
    assert admin.headers['X-Frame-Options'] == 'DENY'
    assert admin.headers['Content-Security-Policy'] == "frame-ancestors 'none'"
    overlay = client.get('/static/overlays/map.html')
    assert overlay.headers['X-Content-Type-Options'] == 'nosniff'
    assert 'X-Frame-Options' not in overlay.headers
    assert client.get('/api/status').headers['Referrer-Policy'] == 'strict-origin-when-cross-origin'
    assert 'Cache-Control' not in client.get('/api/status').headers
    s = register(client)
    assert client.get('/api/me/config', headers=bearer(s['api_key'])).headers['Cache-Control'] == 'no-store'
    assert client.get('/api/admin/streamers', headers=bearer(ADMIN_TOKEN)).headers['Cache-Control'] == 'no-store'


def test_dashboard_connection_cap(client, monkeypatch):
    monkeypatch.setattr(ws_handler, 'MAX_DASHBOARD_CLIENTS', 1)
    with client.websocket_connect('/ws/dashboard') as first:
        first.receive_json()
        with client.websocket_connect('/ws/dashboard') as second:
            assert close_code(second) == 1013


async def test_dashboard_cap_per_ip(monkeypatch):
    monkeypatch.setattr(ws_handler, 'MAX_DASHBOARD_PER_IP', 2)
    m = ws_handler.ConnectionManager()

    def fake_ws(host):
        ws = AsyncMock()
        ws.client = SimpleNamespace(host=host)
        return ws

    same = [fake_ws('203.0.113.7') for _ in range(3)]
    assert [await m.connect_dashboard(w) for w in same] == [True, True, False]
    assert same[2].close.await_args.kwargs['code'] == 1013
    assert await m.connect_dashboard(fake_ws('198.51.100.1'))  # outro IP ainda entra
    m.disconnect_dashboard(same[0])
    m.disconnect_dashboard(same[0])  # desconexão dupla (broadcast + finally) não libera vaga extra
    assert await m.connect_dashboard(fake_ws('203.0.113.7'))
    assert not await m.connect_dashboard(fake_ws('203.0.113.7'))
