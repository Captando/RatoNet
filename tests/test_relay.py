"""Testes para relay multi-streamer e alocação de portas."""

from ratonet.server.srt_receiver import PortAllocator
from ratonet.server.relay import StreamerRelayManager
import pytest


def test_port_allocator_sequential():
    """Aloca portas sequenciais para streamers diferentes."""
    alloc = PortAllocator(base_port=9000, ports_per_streamer=4)
    p1 = alloc.allocate("streamer-1")
    p2 = alloc.allocate("streamer-2")
    assert p1 == 9000
    assert p2 == 9004


def test_port_allocator_idempotent():
    """Mesma porta para mesmo streamer."""
    alloc = PortAllocator(base_port=9000, ports_per_streamer=4)
    p1 = alloc.allocate("streamer-1")
    p2 = alloc.allocate("streamer-1")
    assert p1 == p2 == 9000


def test_port_allocator_release():
    """Release remove alocação."""
    alloc = PortAllocator(base_port=9000, ports_per_streamer=4)
    alloc.allocate("streamer-1")
    alloc.release("streamer-1")
    assert alloc.get_port("streamer-1") is None


def test_port_allocator_get_port():
    """get_port retorna None se não alocado."""
    alloc = PortAllocator()
    assert alloc.get_port("nonexistent") is None
    alloc.allocate("test")
    assert alloc.get_port("test") is not None


def test_streamer_relay_manager_init():
    """StreamerRelayManager inicia vazio."""
    mgr = StreamerRelayManager()
    assert mgr.relays == {}
    status = mgr.get_status()
    assert status["total_streamers"] == 0


def test_mask_rtmp_url():
    """Testa mascaramento de URLs RTMP."""
    from ratonet.dashboard.routes import _mask_rtmp_url
    assert "***" in _mask_rtmp_url("rtmp://live.twitch.tv/app/live_123456789")
    assert _mask_rtmp_url("rtmp://live.twitch.tv/app/live_123456789").startswith("rtmp://live.twitch.tv/app/live")
    # URL curta não mascara
    assert _mask_rtmp_url("rtmp://x/ab") == "rtmp://x/ab"


def test_ports_are_reused_and_capacity_is_bounded():
    allocator = PortAllocator(max_streamers=2)
    for _ in range(100):
        assert allocator.allocate('reconnecting') == 9000
        allocator.release('reconnecting')
    allocator.allocate('a')
    allocator.allocate('b')
    with pytest.raises(RuntimeError, match='Capacidade'):
        allocator.allocate('c')
    allocator.release('a')
    assert allocator.allocate('c') == 9000


def test_multistream_uses_one_input():
    from ratonet.server.relay import RTMPRelay
    relay = RTMPRelay('test', ['rtmp://one/live/key', 'rtmp://two/live/key'], 'srt://0.0.0.0:9000')
    cmd = relay._build_command()
    assert cmd.count('-i') == 1
    assert 'rtmp://one/live/key' in cmd[-1]
    assert 'rtmp://two/live/key' in cmd[-1]


def test_health_requires_recent_real_frames():
    import time
    from types import SimpleNamespace
    from ratonet.server.relay import RTMPRelay
    from ratonet.dashboard.models import HealthState
    relay = RTMPRelay('test', [], 'srt://localhost:9000')
    relay._process = SimpleNamespace(returncode=None)
    relay.started_at = time.monotonic()
    assert relay.health().state == HealthState.UNKNOWN
    relay.last_frame_at = time.monotonic()
    assert relay.health().state == HealthState.HEALTHY
    relay.last_frame_at -= 6
    assert relay.health().state == HealthState.DOWN


async def test_relay_caps_destinations_and_skips_invalid(monkeypatch):
    from unittest.mock import AsyncMock
    from ratonet.dashboard.models import MAX_STREAM_DESTINATIONS
    from ratonet.server.relay import RTMPRelay
    monkeypatch.setattr(RTMPRelay, 'start', AsyncMock())
    destinations = [{'platform': 'custom', 'rtmp_url': 'rtmp://ingest.example/live/bad|key'},
                    {'platform': 'custom', 'rtmp_url': 'rtmp://127.0.0.1/live/key'},
                    {'platform': 'twitch', 'rtmp_url': 'rtmp://live.twitch.tv/app/off', 'enabled': False}]
    destinations += [{'platform': 'custom', 'rtmp_url': f'rtmp://ingest.example/live/{i}'} for i in range(10)]
    mgr = StreamerRelayManager()
    await mgr.start_for_streamer('s1', destinations, 9000, 'passphrase-123')
    urls = mgr.relays['s1'].destinations
    # Só os 5 primeiros contam: 2 inválidos e 1 desligado sobram 2 válidos.
    assert urls == ['rtmp://ingest.example/live/0', 'rtmp://ingest.example/live/1']
    assert MAX_STREAM_DESTINATIONS == 5


async def test_relay_restart_backoff_resets_after_stable_run(monkeypatch):
    import asyncio
    import time
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from ratonet.server import relay as relay_module
    relay = relay_module.RTMPRelay('test', [], 'srt://localhost:9000')
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)
        relay._running = False

    # Ficou de pé 60 s ou recebeu frames: a próxima queda espera só 1 s.
    for launched_ago, got_frames, expected in [(61, False, 1), (5, False, 15), (5, True, 1)]:
        stdout = asyncio.StreamReader()
        stdout.feed_eof()
        relay._process = SimpleNamespace(stdout=stdout, wait=AsyncMock(return_value=1))
        relay._restart_count, relay._running = 4, True
        relay._launched_at = time.monotonic() - launched_ago
        # Relativo ao launch: no macOS/3.9 o monotonic começa perto de 0 e "0.0" cairia depois dele.
        relay.last_frame_at = time.monotonic() if got_frames else relay._launched_at - 1
        monkeypatch.setattr(relay_module.asyncio, 'sleep', fake_sleep)
        await relay._supervise()
        monkeypatch.undo()
        assert delays[-1] == expected


async def test_obs_reconnects_after_failure():
    from unittest.mock import AsyncMock, MagicMock
    from ratonet.server.health import StreamState
    from ratonet.server.obs_controller import OBSController
    obs = OBSController()
    obs._client = MagicMock()
    obs._client.set_current_program_scene.side_effect = ConnectionError('OBS caiu')
    obs._connected = True
    assert obs._switch_scene('BRB') is False
    assert not obs.is_connected
    obs.connect = AsyncMock(return_value=False)
    await obs.on_state_change('s1', StreamState.HEALTHY, StreamState.DOWN, 0)
    obs.connect.assert_not_awaited()  # quem chamou (manutenção, com lock) não espera o OBS
    assert obs._fallback_timer is not None
    obs._fallback_timer.cancel()

    # OBS reiniciou com a VPS no ar: a troca reconecta e repete em vez de perder o fallback.
    fresh = MagicMock()

    async def reconnect():
        obs._client, obs._connected = fresh, True
        return True
    obs.connect = reconnect
    assert await obs._switch('BRB')
    fresh.set_current_program_scene.assert_called_once_with('BRB')


async def test_relay_supervisor_survives_progress_error(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from ratonet.server import relay as relay_module
    relay = relay_module.RTMPRelay('test', [], 'srt://localhost:9000')
    killed, launched = [], []

    async def wait():
        return -9

    async def broken_progress(process):
        raise ValueError('linha inesperada')

    async def relaunch():
        launched.append(True)
        relay._running = False

    relay._process = SimpleNamespace(returncode=None, kill=lambda: killed.append(True), wait=wait)
    relay._running = True
    monkeypatch.setattr(relay, '_read_progress', broken_progress)
    monkeypatch.setattr(relay, '_launch', relaunch)
    monkeypatch.setattr(relay_module.asyncio, 'sleep', AsyncMock())
    await relay._supervise()
    assert killed == [True] and launched == [True]


@pytest.mark.parametrize('module_name', ['ratonet.server.srt_receiver', 'ratonet.field.bonding'])
async def test_srtla_restart_backs_off_and_resets_after_stable_run(monkeypatch, module_name):
    import asyncio
    import importlib
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    module = importlib.import_module(module_name)
    runner = (module.SRTLAReceiver(5001, 9000) if hasattr(module, 'SRTLAReceiver')
               else module.SRTLASender(5000, 'vps.example', 9001))
    now, delays = [0.0], []
    uptimes = iter([1, 1, 1, 1, 1, 40, 1])

    async def wait():
        now[0] += next(uptimes)
        return 1

    async def sleep(delay):
        delays.append(delay)
        if len(delays) == 7:
            raise asyncio.CancelledError

    runner._process = SimpleNamespace(wait=wait)
    runner._launch = AsyncMock()
    monkeypatch.setattr(module, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(module.asyncio, 'sleep', sleep)
    with pytest.raises(asyncio.CancelledError):
        await runner._monitor()
    assert delays == [6, 12, 24, 48, 60, 3, 6]
