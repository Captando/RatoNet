"""Browser regressions for HTML injection, key handling, durable GPS delivery and map privacy."""

import functools
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest

playwright = pytest.importorskip('playwright.sync_api')
pytestmark = pytest.mark.skipif(os.environ.get('RATONET_BROWSER_TEST') != '1',
                                reason='Set RATONET_BROWSER_TEST=1 and install Chromium')

FAKE_WEBSOCKET = '''
window.__sockets = [];
window.WebSocket = class {
  static OPEN = 1;
  static CLOSING = 2;
  constructor(url) { this.url = url; this.sent = []; this.readyState = 0; window.__sockets.push(this); }
  send(data) { this.sent.push(data); }
  close() {}
};
'''

# O Leaflet do CDN é bloqueado pelo teste (e pela SRI); este stub cobre só o que o dashboard usa.
FAKE_LEAFLET = '''
window.L = (() => {
  const layer = () => ({ addTo() { return this; }, setLatLng() {}, setLatLngs() {} });
  const map = { setView() { return this; }, invalidateSize() {}, zoomIn() {}, zoomOut() {}, removeLayer() {} };
  return { map: () => map, tileLayer: layer, polyline: layer, marker: layer, divIcon: () => ({}) };
})();
'''


@pytest.fixture(scope='module')
def web_origin():
    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith(('/pwa/', '/admin/', '/panel/')):
                self.path = '/static' + self.path
            super().do_GET()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(
        Handler, directory=str(Path(__file__).resolve().parents[1])))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{server.server_port}'
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def browser_page(web_origin):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        def block_external(route):
            if route.request.url.startswith(web_origin):
                route.continue_()
            else:
                route.fulfill(body='', content_type='text/plain')
        page.route('**/*', block_external)
        yield page
        browser.close()


def test_pending_registration_is_text_in_admin(browser_page, web_origin):
    page = browser_page
    payload = '<img src=x onerror="window.__xss=1">'
    streamer = {'id': 'test-id', 'name': payload, 'email': payload,
                'avatar_url': 'x" onerror="window.__xss=1', 'color': 'red" onmouseover="window.__xss=1',
                'approved': False, 'is_live': False}
    # Aprovado sem avatar: a inicial é local, o nome não vai para ui-avatars.com
    no_avatar = {'id': 'other', 'name': 'Sem Avatar', 'email': 'a@b.c', 'avatar_url': '',
                 'color': '#ff6600', 'approved': True, 'approved_by_admin': True, 'is_live': False}
    page.route('**/api/**', lambda route: route.fulfill(json=(
        [streamer, no_avatar] if urlsplit(route.request.url).path == '/api/admin/streamers' else {})))
    page.goto(web_origin + '/admin/')
    page.locator('#login-token').fill('fake-admin-token')
    page.evaluate('doLogin()')
    page.evaluate("switchTab('streamers')")
    page.wait_for_function("document.getElementById('streamers-table').textContent.includes('<img')")
    assert page.locator('#streamers-table').inner_text().count(payload) == 2
    assert page.locator('#streamers-table [onerror]').count() == 0
    assert page.locator('#streamers-table img').count() == 0  # pendente e sem avatar: só a inicial
    assert page.evaluate('window.__xss || 0') == 0
    assert page.evaluate("[sessionStorage.getItem('ratonet_admin_token'), "
                         "localStorage.getItem('ratonet_admin_token')]") == ['fake-admin-token', None]


def test_profile_and_destinations_do_not_inject_attributes(browser_page, web_origin):
    page = browser_page
    payload = '"><img src=x onerror="window.__xss=1">'
    profile = {'id': 'test-id', 'name': 'Test', 'pull_key': 'pk_test', 'socials': [payload]}
    seen = []
    def api(route):
        if route.request.url.startswith(web_origin):
            seen.append((route.request.url, route.request.headers.get('authorization')))
        path = urlsplit(route.request.url).path
        data = profile if path == '/api/me' else {}
        if path == '/api/me/destinations/full':
            data = {'destinations': [{'platform': payload, 'rtmp_url': payload, 'enabled': True}]}
        route.fulfill(json=data)
    page.route('**/api/**', api)
    page.goto(web_origin + '/panel/')
    page.locator('#login-key').fill('fake-api-key')
    page.evaluate('doLogin()')
    page.wait_for_function("document.querySelector('.dest-url') !== null")
    assert page.locator('#pf-socials input').input_value() == payload
    assert page.locator('.dest-url').input_value() == payload
    assert page.locator('#pf-socials img, #dest-list img').count() == 0
    assert page.evaluate('window.__xss || 0') == 0
    assert seen and all(auth == 'Bearer fake-api-key' and 'fake-api-key' not in url for url, auth in seen)


def test_panel_saves_only_changed_profile_fields(browser_page, web_origin):
    page = browser_page
    # Avatar http antigo, fora da regra nova (só https): trocar a cor não pode reenviá-lo.
    profile = {'id': 'test-id', 'name': 'Rato', 'pull_key': 'pk', 'color': '#ff6600',
               'avatar_url': 'http://cdn.legado/a.png', 'socials': ['@rato']}
    puts = []
    def api(route):
        if route.request.method == 'PUT':
            puts.append(json.loads(route.request.post_data))
        route.fulfill(json=profile if urlsplit(route.request.url).path == '/api/me' else {})
    page.route('**/api/**', api)
    page.goto(web_origin + '/panel/')
    page.locator('#login-key').fill('fake-api-key')
    page.evaluate('doLogin()')
    page.wait_for_function("document.getElementById('pf-name').value === 'Rato'")
    page.locator('#pf-color').evaluate("el => el.value = '#00aa00'")
    page.evaluate('saveProfile()')
    page.wait_for_timeout(200)
    assert puts == [{'color': '#00aa00'}]


def test_panel_camera_buttons_cut_and_revert_on_refusal(browser_page, web_origin):
    page = browser_page
    payload = '<img src=x onerror="window.__xss=1">'
    profile = {'id': 'test-id', 'name': 'Rato', 'pull_key': 'pk', 'is_live': True,
               'cameras': {'ids': ['frontal', payload], 'active': 'frontal'}}
    posts = []
    def api(route):
        path = urlsplit(route.request.url).path
        if path != '/api/me/camera':
            return route.fulfill(json=profile if path == '/api/me' else {})
        posts.append(json.loads(route.request.post_data))
        if len(posts) == 1:
            profile['cameras']['active'] = payload
            return route.fulfill(json={'status': 'selected', 'camera_id': payload})
        route.fulfill(status=409, json={'detail': {
            'status': 'unavailable', 'message': 'Câmera sem vídeo recente.', 'active_camera': payload}})
    page.route('**/api/**', api)
    page.goto(web_origin + '/panel/')
    page.locator('#login-key').fill('fake-api-key')
    page.evaluate('doLogin()')
    buttons = page.locator('#dash-cam-seg button')
    pressed = "[...document.querySelectorAll('#dash-cam-seg button')].map(b => b.getAttribute('aria-pressed')).join()"
    page.wait_for_function(f"{pressed} === 'true,false'")
    assert buttons.nth(1).text_content() == payload
    buttons.nth(1).click()
    page.get_by_text('no ar.').wait_for()
    assert page.evaluate(pressed) == 'false,true'
    buttons.nth(0).click()  # o agente recusa: o botão volta para a câmera que continua no ar
    page.get_by_text('Câmera sem vídeo recente.').wait_for()
    assert page.evaluate(pressed) == 'false,true'
    assert posts == [{'camera_id': payload}, {'camera_id': 'frontal'}]
    assert page.locator('#dash-cam-seg img').count() == 0
    assert page.evaluate('window.__xss || 0') == 0


def test_offline_queue_survives_reload_and_failed_retry(browser_page, web_origin):
    page = browser_page
    creds = {'serverUrl': web_origin, 'streamerId': 'gps-test', 'apiKey': 'fake-key', 'name': 'GPS'}
    page.add_init_script(f"localStorage.setItem('ratonet_creds', {json.dumps(json.dumps(creds))});")
    page.goto(web_origin + '/pwa/tracker.html')
    page.evaluate("gpsQueue.add({lat: 1, lng: 2, recorded_at: new Date().toISOString()})")
    page.reload()
    assert page.evaluate('(async () => (await gpsQueue.list()).length)()') == 1
    page.evaluate("window.fetch = async () => { throw new Error('offline'); }; tracking = true; flushQueue()")
    assert page.evaluate('(async () => (await gpsQueue.list()).length)()') == 1
    page.evaluate("window.fetch = async (url, opts) => { window.__sent = [url, opts.headers.Authorization];"
                  " return {ok: true, json: async () => ({accepted: true})}; }; flushQueue()")
    assert page.evaluate('(async () => (await gpsQueue.list()).length)()') == 0
    assert page.evaluate('pointsSent') == 1
    url, auth = page.evaluate('window.__sent')
    assert 'fake-key' not in url and auth == 'Bearer fake-key'


def test_pwa_websocket_sends_key_as_first_message(browser_page, web_origin):
    page = browser_page
    creds = {'serverUrl': web_origin, 'streamerId': 'gps-test', 'apiKey': 'fake-key', 'name': 'GPS'}
    page.add_init_script(f"localStorage.setItem('ratonet_creds', {json.dumps(json.dumps(creds))});"
                         + FAKE_WEBSOCKET)
    page.goto(web_origin + '/pwa/tracker.html')
    page.evaluate('tracking = true; connectWS(); __sockets[0].onopen()')
    assert page.evaluate('__sockets[0].url').endswith('/ws/field/gps-test?source=gps')
    assert json.loads(page.evaluate('__sockets[0].sent[0]')) == {'type': 'auth', 'key': 'fake-key'}
    # 4000 (sessão assumida por outra conexão) não para o rastreio; 4001 (key inválida) para.
    page.evaluate("__sockets[0].onclose({code: 4000, reason: 'Sessão substituída'})")
    assert page.evaluate('tracking') is True and page.evaluate('reconnectTimer') is not None
    page.evaluate("clearTimeout(reconnectTimer); connectWS(); __sockets[1].onclose({code: 4001})")
    assert page.evaluate('tracking') is False


def test_queue_drops_points_the_server_would_refuse(browser_page, web_origin):
    page = browser_page
    page.goto(web_origin + '/pwa/')
    page.add_script_tag(url=web_origin + '/pwa/queue.js')
    assert page.evaluate('''async () => {
      const q = new GPSQueue('expiry');
      const day = 60 * 1000, realNow = Date.now;  // mesma janela do servidor
      await q.add({recorded_at: new Date(realNow() - day - 1000).toISOString()});
      await q.add({recorded_at: new Date(realNow()).toISOString()});
      const fresh = (await q.list()).length;
      Date.now = () => realNow() + day + 1000;
      const expired = (await q.list()).length;
      Date.now = realNow;
      return [fresh, expired, (await q.list()).length];
    }''') == [1, 0, 0]


def test_dashboard_plots_only_public_positions(browser_page, web_origin):
    page = browser_page
    page.add_init_script(FAKE_WEBSOCKET + FAKE_LEAFLET)
    page.route('**/api/**', lambda route: route.fulfill(json=[]))
    page.goto(web_origin + '/')
    live = {'color': '#ff6600', 'is_live': True, 'socials': []}
    public = {**live, 'id': 'pub', 'name': 'Publico', 'gps': {'lat': -23.5, 'lng': -46.6}, 'location_public': True}
    private = {**live, 'id': 'priv', 'name': 'Privado', 'gps': None, 'location_name': None, 'location_public': False}
    no_fix = {**live, 'id': 'nofix', 'name': 'SemFix', 'gps': {'lat': 0, 'lng': 0}, 'location_public': True}
    offline = {'id': 'off', 'name': 'Desligado', 'color': '#ff6600', 'is_live': False}  # formato do REST
    send = lambda msg: page.evaluate('m => ws.onmessage({data: JSON.stringify(m)})', msg)
    markers = lambda: page.evaluate('Object.keys(markers)')

    send({'type': 'full_sync', 'data': {'streamers': [public, private, no_fix, offline]}})
    page.wait_for_function("document.getElementById('streamer-list').textContent.includes('Desligado')")
    assert markers() == ['pub']

    send({'type': 'full_sync', 'data': {'streamers': [private]}})
    page.wait_for_function('Object.keys(markers).length === 0')
    assert page.evaluate('Object.keys(trails).length') == 0

    send({'type': 'full_sync', 'data': {'streamers': [public]}})
    page.wait_for_function('Object.keys(markers).length === 1')
    hidden = {**public, 'gps': None, 'location_public': False}
    send({'type': 'streamer_update', 'data': {'streamer_id': 'pub', 'streamer': hidden}})
    page.wait_for_function('Object.keys(markers).length === 0')


def test_location_overlay_never_shows_raw_coordinates(browser_page, web_origin):
    page = browser_page
    data = {'is_live': True, 'gps': {'lat': -23.5505, 'lng': -46.6333}, 'location_name': ''}
    page.route('**/api/**', lambda route: route.fulfill(json=data))
    page.goto(web_origin + '/static/overlays/location.html?streamer_id=x&pull_key=pk')
    page.wait_for_function("document.getElementById('location').textContent === 'Localizando...'")


def test_queue_is_scoped_per_streamer(browser_page, web_origin):
    page = browser_page
    page.goto(web_origin + '/pwa/')
    page.add_script_tag(url=web_origin + '/pwa/queue.js')
    assert page.evaluate('''async () => {
      const a = new GPSQueue('streamer-a');
      const b = new GPSQueue('streamer-b');
      await a.add({lat: 1, lng: 2});
      await b.add({lat: 3, lng: 4});
      await a.clear();
      return (await a.list()).length === 0 && (await b.list()).length === 1;
    }''')


def test_dashboard_list_update_keeps_keyboard_focus(browser_page, web_origin):
    page = browser_page
    page.add_init_script(FAKE_WEBSOCKET + FAKE_LEAFLET)
    page.route('**/api/**', lambda route: route.fulfill(json=[]))
    page.goto(web_origin + '/')
    st = lambda i, kmh: {'id': f'x{i}', 'name': f'S{i}', 'color': '#ff6600', 'is_live': True, 'socials': [],
                         'location_public': True, 'gps': {'lat': -23.0 - i, 'lng': -46.0, 'speed_kmh': kmh}}
    send = lambda lst: page.evaluate('m => ws.onmessage({data: JSON.stringify(m)})',
                                     {'type': 'full_sync', 'data': {'streamers': lst}})
    send([st(1, 10), st(2, 20)])
    page.wait_for_selector('.linha[data-id="x2"]')
    page.evaluate("""() => { window.__f = 0; document.querySelector('.linha[data-id="x2"]').focus();
      window.__no = document.activeElement; document.getElementById('streamer-list').addEventListener('focusin', () => window.__f++); }""")
    send([st(1, 10), st(2, 37)])  # só a velocidade muda: a linha focada não pode ser recriada
    page.wait_for_function("document.querySelector('.linha[data-id=\"x2\"]').textContent.includes('37')")
    assert page.evaluate('[document.activeElement === window.__no, window.__f]') == [True, 0]
