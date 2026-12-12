from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock
import pytest

from ratonet.field.bonding import SRTLASender
from ratonet.field.encoder import SRTEncoder
from ratonet.field.main import FieldAgent


@pytest.mark.parametrize('url', ['vps.example:9012', 'srt://vps.example:9012?mode=caller'])
def test_encoder_url_has_one_protocol_and_query(url):
    output = SRTEncoder(srt_url=url, passphrase='test-secret-123', latency_ms=750)._build_command()[-1]
    parsed = urlsplit(output)
    assert parsed.hostname == 'vps.example'
    assert parsed.port == 9012
    assert output.count('srt://') == 1
    assert output.count('?') == 1
    assert parse_qs(parsed.query)['latency'] == ['750000']
    assert parse_qs(parsed.query)['passphrase'] == ['test-secret-123']


def test_srtla_url_is_not_double_prefixed():
    sender = SRTLASender(5000, 'vps.example', 9013)
    output = SRTEncoder(bonding=sender)._build_command()[-1]
    assert urlsplit(output).hostname == '127.0.0.1'
    assert output.count('srt://') == 1


async def test_agent_uses_negotiated_port_and_hostname(monkeypatch):
    monkeypatch.setattr(SRTEncoder, 'start', AsyncMock())
    agent = FieldAgent('id', 'wss://vps.example/ws/field', enable_video=True)
    await agent._start_video({'transport': 'srt', 'port': 9012, 'passphrase': 'private-token', 'latency_ms': 500})
    parsed = urlsplit(agent._encoder._build_command()[-1])
    assert parsed.hostname == 'vps.example'
    assert parsed.port == 9012


def test_no_silent_localhost_video_fallback():
    with pytest.raises(ValueError, match='negociado'):
        SRTEncoder()._build_command()


def test_field_bundle_contains_canonical_sources_and_no_secrets(tmp_path):
    import tarfile
    from pathlib import Path
    from scripts.build_field_bundle import build
    root = Path(__file__).resolve().parents[1]
    target = tmp_path / 'field.tar.gz'
    build(target)
    with tarfile.open(target) as archive:
        code = archive.extractfile('ratonet-field/ratonet/field/main.py').read()
        assert code == (root / 'ratonet/field/main.py').read_bytes()
        assert not any(name.endswith('/.env') or '/dashboard/' in name for name in archive.getnames())


async def test_srtla_uses_source_ip_file_and_cleans_up(monkeypatch):
    import asyncio
    from pathlib import Path
    from ratonet.field import bonding
    monkeypatch.setattr(bonding, 'detect_interfaces', lambda: [
        {'interface': 'wwan0', 'ip': '192.0.2.1'}, {'interface': 'eth0', 'ip': '192.0.2.2'}])
    sender = SRTLASender(5000, 'vps.example', 9001, interfaces=['wwan0'])
    monkeypatch.setattr(sender, '_resolve_binary', lambda: '/test/srtla_send')
    process = AsyncMock()
    process.returncode = None
    process.terminate = lambda: setattr(process, 'returncode', 0)
    process.kill = process.terminate
    stopped = asyncio.Event()
    async def wait():
        await stopped.wait()
        return 0
    process.wait = wait
    original_terminate = process.terminate
    def terminate():
        original_terminate()
        stopped.set()
    process.terminate = terminate
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr(bonding.asyncio, 'create_subprocess_exec', spawn)
    assert await sender.start()
    args = spawn.call_args.args
    ip_file = Path(args[-1])
    assert len(args) == 5
    assert ip_file.read_text() == '192.0.2.1\n'
    await sender.stop()
    assert not ip_file.exists()


async def test_agent_authenticates_in_first_message_and_stops_on_4001(monkeypatch):
    import json
    import websockets
    from websockets.frames import Close
    from ratonet.field import main as field_main
    sent, urls = [], []

    class FakeWS:
        async def send(self, data):
            sent.append(data)

        async def recv(self):
            raise websockets.ConnectionClosed(Close(4001, 'API key inválida'), None)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    def connect(url):
        urls.append(url)
        return FakeWS()

    async def no_retry(_):
        raise AssertionError('não deveria reconectar depois de 4001')

    monkeypatch.setattr(field_main.websockets, 'connect', connect)
    monkeypatch.setattr(field_main.asyncio, 'sleep', no_retry)
    agent = FieldAgent('id', 'wss://vps.example/ws/field', api_key='rn_secret')
    monkeypatch.setattr(agent.telemetry, 'start', AsyncMock())
    await agent.start()
    assert len(urls) == 1 and 'rn_secret' not in urls[0]
    assert json.loads(sent[0]) == {'type': 'auth', 'key': 'rn_secret'}
    assert not agent._running


@pytest.mark.parametrize('code,delay', [(4008, 3), (4029, 60)])
async def test_agent_reconnects_after_auth_timeout_or_rate_limit(monkeypatch, code, delay):
    import websockets
    from websockets.frames import Close
    from ratonet.field import main as field_main
    agent = FieldAgent('id', 'wss://vps.example/ws/field', api_key='rn_secret')
    slept = []

    class FakeWS:
        async def send(self, data):
            pass

        async def recv(self):
            raise websockets.ConnectionClosed(Close(code, 'Sessão encerrada'), None)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    async def sleep(seconds):
        slept.append(seconds)
        agent._running = False

    monkeypatch.setattr(field_main.websockets, 'connect', lambda url: FakeWS())
    monkeypatch.setattr(field_main.asyncio, 'sleep', sleep)
    monkeypatch.setattr(agent.telemetry, 'start', AsyncMock())
    await agent.start()
    assert slept == [delay]


async def test_agent_keeps_telemetry_when_server_denies_video(monkeypatch):
    import json
    import websockets
    from websockets.frames import Close
    from ratonet.field import main as field_main
    agent = FieldAgent('id', 'wss://vps.example/ws/field', api_key='rn_secret', enable_video=True)
    replies = iter([json.dumps({'type': 'session_ready', 'data': {'video': None}})])

    class FakeWS:
        async def send(self, data):
            pass

        async def recv(self):
            # Conta auto-aprovada: sem vídeo; depois o teste encerra a sessão com 4001.
            for reply in replies:
                return reply
            raise websockets.ConnectionClosed(Close(4001, 'fim do teste'), None)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(field_main.websockets, 'connect', lambda url: FakeWS())
    monkeypatch.setattr(agent.telemetry, 'start', AsyncMock())
    monkeypatch.setattr(agent, '_telemetry_loop', AsyncMock())
    monkeypatch.setattr(agent, '_network_loop', AsyncMock())
    monkeypatch.setattr(agent, '_start_video', AsyncMock())
    await agent.start()
    agent._telemetry_loop.assert_awaited_once()
    agent._start_video.assert_not_awaited()


@pytest.mark.parametrize('server,allowed', [
    ('ws://vps.example/ws/field', False),
    ('ws://localhost:8000/ws/field', True),
    ('ws://[::1]:8000/ws/field', True),
    ('wss://vps.example/ws/field', True),
])
def test_agent_refuses_plain_ws_outside_loopback(monkeypatch, server, allowed):
    import sys
    from ratonet.field import main as field_main

    def started():
        raise SystemExit(0)  # passou das checagens e chegou a iniciar o loop

    monkeypatch.setattr(field_main.settings.field, 'api_key', 'rn_x')
    monkeypatch.setattr(field_main, 'FieldAgent', lambda **kw: None)
    monkeypatch.setattr(field_main.asyncio, 'new_event_loop', started)
    for extra, ok in [([], allowed), (['--allow-insecure'], True)]:
        monkeypatch.setattr(sys, 'argv', ['ratonet-field', '--id', 'x', '--server', server, *extra])
        with pytest.raises(SystemExit) as exit_info:
            field_main.main()
        assert (exit_info.value.code == 0) == ok


def test_wizard_validates_credentials():
    from ratonet.field.setup import _check_credentials
    key = 'rn_' + 'a' * 43
    sid = '0f8fad5b-d9cb-469f-a165-70867728950e'
    assert _check_credentials(sid.upper(), key) == sid
    for bad_id, bad_key in [(sid + '\nFIELD_VIDEO_DEVICE=/etc/passwd', key), ('1', key),
                            (sid, key + '\nSRTLA_ENABLED=true'), (sid, 'pk_' + 'a' * 43), (sid, 'rn_short')]:
        with pytest.raises(ValueError):
            _check_credentials(bad_id, bad_key)


def test_wizard_writes_env_private_even_if_it_exists(tmp_path):
    from ratonet.field.setup import _write_private
    env = tmp_path / '.env'
    env.write_text('old')
    env.chmod(0o644)
    _write_private(env, 'FIELD_API_KEY=rn_x\n')
    assert env.read_text() == 'FIELD_API_KEY=rn_x\n'
    assert env.stat().st_mode & 0o777 == 0o600


async def test_gps_sends_only_real_fixes():
    import socket
    from types import SimpleNamespace
    from ratonet.common.protocol import MessageType
    from ratonet.field.telemetry import GPSCollector, TelemetryAggregator
    gps = GPSCollector()
    await gps.start()
    assert gps._client.timeout  # gpsd sem receptor não pode prender a thread para sempre
    tpv = {'class': 'TPV', 'mode': 1}
    gps._client = SimpleNamespace(dict_stream=lambda **kw: iter([{'class': 'VERSION'}, tpv]))
    assert await gps.collect() is None
    tpv.update(mode=3, lat=-23.5, lon=-46.6, speed=10)
    fix = await gps.collect()
    assert (fix['lat'], fix['lng'], fix['fix'], fix['speed_kmh']) == (-23.5, -46.6, '3d', 36)

    def timeout(**kw):
        raise socket.timeout
    gps._client = SimpleNamespace(dict_stream=timeout)
    assert await gps.collect() is None
    aggregator = TelemetryAggregator('id')
    aggregator.gps = gps
    types = [m.type for m in await aggregator.collect_all()]
    assert MessageType.GPS not in types and MessageType.HARDWARE in types


@pytest.mark.parametrize('device,audio,expected', [
    ('/dev/video0', '', ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000']),
    ('/dev/video0', 'hw:1,0', ['-f', 'alsa', '-i', 'hw:1,0']),
    ('avfoundation:0:0', '', ['-f', 'avfoundation', '-framerate', '30', '-i', '0:0']),
])
def test_encoder_inputs_carry_audio(device, audio, expected):
    cmd = SRTEncoder(device=device, audio_device=audio, srt_url='srt://vps.example:9000')._build_command()
    assert any(cmd[i:i + len(expected)] == expected for i in range(len(cmd)))
    # Câmera v4l2 com áudio à parte: se a câmera cair, o FFmpeg precisa sair para o monitor relançar.
    assert ('-shortest' in cmd) == device.startswith('/dev/video')


async def test_encoder_backoff_resets_after_stable_run(monkeypatch):
    import time
    from types import SimpleNamespace
    from ratonet.field import encoder as encoder_module
    for launched_ago, expected in [(31, 2), (5, 15)]:
        encoder = SRTEncoder(srt_url='srt://vps.example:9000')
        encoder._running, encoder._restart_count = True, 7
        encoder._process = SimpleNamespace(returncode=1)
        encoder._launched_at = time.monotonic() - launched_ago
        delays = []

        async def sleep(delay):
            delays.append(delay)

        async def launch():
            encoder._running = False

        monkeypatch.setattr(encoder_module.asyncio, 'sleep', sleep)
        monkeypatch.setattr(encoder, '_launch', launch)
        await encoder._health_monitor()
        assert delays == [2, expected]


@pytest.mark.parametrize('sources,active,audio_format,ok', [
    ([{'id': 'dji', 'device': '/dev/video0', 'model': 'Action4'}], '', 'alsa', False),
    ([{'id': 'dji', 'device': '/dev/video0', 'model': 'action1', 'transport': 'uvc'}], '', 'alsa', False),
    ([{'id': 'dji', 'device': '/dev/video0', 'extra': 1}], '', 'alsa', False),
    ([{'id': 'dji', 'device': '/dev/video0'}], 'outra', 'alsa', False),
    ([{'id': 'dji', 'device': '/dev/video0'}], '', 'alsa2', False),
    ([{'id': 'dji', 'device': '/dev/video0', 'model': 'action4'}], 'dji', 'alsa', True),
])
def test_video_config_fails_at_boot_not_after_session(monkeypatch, sources, active, audio_format, ok):
    """Erro de configuração de vídeo depois do session_ready vira reconexão em loop no servidor."""
    import sys
    from ratonet.field import main as field_main

    def started():
        raise SystemExit(0)  # passou das checagens e chegou a iniciar o loop

    monkeypatch.setattr(field_main.settings.field, 'api_key', 'rn_x')
    monkeypatch.setattr(field_main.settings.field, 'camera_sources', sources)
    monkeypatch.setattr(field_main.settings.field, 'active_camera', active)
    monkeypatch.setattr(field_main.settings.field, 'audio_device', 'hw:1,0')
    monkeypatch.setattr(field_main.settings.field, 'audio_format', audio_format)
    monkeypatch.setattr(field_main, 'FieldAgent', lambda **kw: None)
    monkeypatch.setattr(field_main.asyncio, 'new_event_loop', started)
    monkeypatch.setattr(sys, 'argv', ['ratonet-field', '--id', 'x', '--server', 'wss://vps.example/ws/field', '--video'])
    with pytest.raises(SystemExit) as exit_info:
        field_main.main()
    assert (exit_info.value.code == 0) == ok


async def test_camera_cut_survives_ws_reconnect(monkeypatch):
    import time
    from ratonet.field import main as field_main
    monkeypatch.setattr(field_main.settings.field, 'camera_sources',
                        [{'id': 'frente', 'device': '/dev/video0'}, {'id': 'lateral', 'device': '/dev/video2'}])
    monkeypatch.setattr(field_main.settings.field, 'active_camera', '')
    monkeypatch.setattr(SRTEncoder, 'start', AsyncMock())
    monkeypatch.setattr(SRTEncoder, 'stop', AsyncMock())
    agent = FieldAgent('s', 'wss://vps.example/ws/field', enable_video=True)
    config = {'transport': 'srt', 'port': 9000, 'passphrase': 'p' * 32, 'latency_ms': 500}
    await agent._start_video(config)
    mixer = agent._encoder.mixer
    mixer.frames['lateral'] = (mixer.black, time.monotonic())
    mixer.select('lateral')
    await agent._stop_video()  # queda do WebSocket (finally de _connect_and_run)
    await agent._start_video(config)
    assert agent._encoder.mixer.active == 'lateral'
