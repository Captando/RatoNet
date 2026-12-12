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
    target = tmp_path / 'field.tar.gz'
    build(target)
    with tarfile.open(target) as archive:
        code = archive.extractfile('ratonet-field/ratonet/field/main.py').read()
        assert code == Path('ratonet/field/main.py').read_bytes()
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


async def test_agent_reconnects_after_auth_timeout_4008(monkeypatch):
    import websockets
    from websockets.frames import Close
    from ratonet.field import main as field_main
    agent = FieldAgent('id', 'wss://vps.example/ws/field', api_key='rn_secret')
    slept = []

    class FakeWS:
        async def send(self, data):
            pass

        async def recv(self):
            raise websockets.ConnectionClosed(Close(4008, 'Tempo esgotado'), None)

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
    assert slept == [3]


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
