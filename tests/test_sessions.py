import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from ratonet.dashboard.models import HealthState
from ratonet.dashboard.ws_handler import ConnectionManager


@pytest.fixture
async def manager(monkeypatch):
    manager = ConnectionManager()
    monkeypatch.setattr(manager, '_update_location', AsyncMock())
    yield manager
    await manager.stop()


def profile():
    return {'id': 'streamer', 'name': 'Streamer', 'config': {}}


async def test_late_disconnect_cannot_remove_new_connection(manager):
    old, new = AsyncMock(), AsyncMock()
    await manager.connect_field(old, 'streamer', profile())
    await manager.connect_field(new, 'streamer', profile())
    await manager.disconnect_field('streamer', old)
    assert manager.field_agents['streamer'] is new
    assert 'streamer' in manager.streamers
    old.close.assert_awaited_once()


async def test_gps_session_does_not_restart_or_stop_video(manager):
    manager.streamer_relay.start_for_streamer = AsyncMock()
    manager.streamer_relay.stop_for_streamer = AsyncMock()
    field, gps = AsyncMock(), AsyncMock()
    await manager.connect_field(field, 'streamer', profile(), video=True)
    port = manager.port_allocator.get_port('streamer')
    await manager.connect_field(gps, 'streamer', profile(), source='gps')
    await manager.disconnect_field('streamer', gps, source='gps')
    manager.streamer_relay.start_for_streamer.assert_awaited_once()
    assert manager.streamer_relay.stop_for_streamer.await_count == 1  # field startup only
    assert manager.port_allocator.get_port('streamer') == port
    assert manager.field_agents['streamer'] is field


async def test_session_negotiates_private_port_and_secret(manager):
    manager.streamer_relay.start_for_streamer = AsyncMock()
    first, second = AsyncMock(), AsyncMock()
    await manager.connect_field(first, 'streamer', profile(), video=True)
    data = first.send_json.call_args.args[0]['data']['video']
    other = {'id': 'second', 'name': 'Other', 'config': {}}
    await manager.connect_field(second, 'second', other, video=True)
    other_data = second.send_json.call_args.args[0]['data']['video']
    assert data['port'] != other_data['port']
    assert data['passphrase'] != other_data['passphrase']
    assert 10 <= len(data['passphrase']) <= 79
    assert manager.streamers['streamer'].health.state == HealthState.UNKNOWN


async def test_invalid_payload_does_not_kill_session_or_spoof_health(manager):
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    for kind, data in [('gps', {'lat': 'bad'}), ('network', {'links': [None]}),
                       ('health', {'score': 100, 'state': 'healthy'})]:
        await manager.handle_field_message('streamer', json.dumps({
            'type': kind, 'streamer_id': 'streamer', 'data': data}), ws)
    assert manager.field_agents['streamer'] is ws
    assert manager.streamers['streamer'].health.state == HealthState.UNKNOWN


async def test_late_messages_from_replaced_session_are_ignored(manager):
    old, new = AsyncMock(), AsyncMock()
    await manager.connect_field(old, 'streamer', profile())
    await manager.connect_field(new, 'streamer', profile())
    await manager.handle_field_message('streamer', json.dumps({
        'type': 'hardware', 'streamer_id': 'streamer', 'data': {'cpu_percent': 99}}), old)
    assert manager.streamers['streamer'].hardware.cpu_percent == 0


async def test_video_failure_releases_capacity(manager):
    manager.streamer_relay.start_for_streamer = AsyncMock(side_effect=RuntimeError('failed'))
    ws = AsyncMock()
    with pytest.raises(RuntimeError):
        await manager.connect_field(ws, 'streamer', profile(), video=True)
    assert manager.port_allocator.get_port('streamer') is None
    assert 'streamer' not in manager.field_agents


async def test_gps_only_presence_expires(manager):
    from datetime import datetime, timezone, timedelta
    from ratonet.config import settings
    manager.ensure_streamer(profile()).updated_at = datetime.now(timezone.utc) - timedelta(seconds=31)
    old = settings.health.check_interval_s
    settings.health.check_interval_s = 0.01
    try:
        task = asyncio.create_task(manager._maintenance())
        await asyncio.sleep(0.03)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert not manager.streamers
    finally:
        settings.health.check_interval_s = old


async def test_telemetry_broadcast_is_throttled_but_last_state_is_sent(manager):
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    manager.broadcast_streamer = AsyncMock()
    for cpu in range(1, 6):
        await manager.handle_field_message('streamer', json.dumps({
            'type': 'hardware', 'streamer_id': 'streamer', 'data': {'cpu_percent': cpu}}), ws)
    assert manager.streamers['streamer'].hardware.cpu_percent == 5  # estado sempre atualizado
    await asyncio.sleep(0.01)
    assert manager.broadcast_streamer.await_count == 1
    await manager.handle_field_message('streamer', json.dumps({
        'type': 'hardware', 'streamer_id': 'streamer', 'data': {'cpu_percent': 6}}), ws)
    await asyncio.sleep(0.05)
    assert manager.broadcast_streamer.await_count == 1  # ainda dentro da janela
    await asyncio.sleep(0.25)
    assert manager.broadcast_streamer.await_count == 2


async def test_network_links_are_capped(manager):
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    links = [{'interface': f'eth{i}'} for i in range(100)]
    await manager.handle_field_message('streamer', json.dumps({
        'type': 'network', 'streamer_id': 'streamer', 'data': {'links': links}}), ws)
    assert len(manager.streamers['streamer'].network_links) == 16


async def test_unresponsive_previous_session_does_not_block(manager, monkeypatch):
    from ratonet.dashboard import ws_handler
    monkeypatch.setattr(ws_handler, 'CLOSE_TIMEOUT_S', 0.5)

    async def never_answers_close(**kwargs):
        await asyncio.sleep(10)

    hung = AsyncMock()
    hung.close.side_effect = never_answers_close
    await manager.connect_field(hung, 'streamer', profile())
    other = {'id': 'other', 'name': 'Other', 'config': {}}
    replacement = asyncio.create_task(manager.connect_field(AsyncMock(), 'streamer', profile()))
    await asyncio.sleep(0.01)
    assert not replacement.done()  # está esperando o close travado
    # Outro streamer não espera o close travado (lock por streamer)
    await asyncio.wait_for(manager.connect_field(AsyncMock(), 'other', other), 0.1)
    await asyncio.wait_for(replacement, 2)  # o timeout curto libera a substituição
    assert manager.field_agents['streamer'] is not hung


async def test_slow_dashboard_client_is_dropped_and_closed(manager):
    slow, ok = AsyncMock(), AsyncMock()
    slow.send_text.side_effect = RuntimeError('broken pipe')
    manager.dashboard_clients.extend([slow, ok])
    manager.ensure_streamer(profile())
    await manager.broadcast_streamer('streamer')
    assert manager.dashboard_clients == [ok]
    slow.close.assert_awaited_once()


def gps_msg(lat, lng, fix='3d', **extra):
    return json.dumps({'type': 'gps', 'streamer_id': 'streamer',
                       'data': {'lat': lat, 'lng': lng, 'fix': fix}, **extra})


async def test_gps_without_fix_is_ignored(manager):
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    await manager.handle_field_message('streamer', gps_msg(-23.5, -46.6), ws)
    await manager.handle_field_message('streamer', gps_msg(-22.9, -43.2, fix='none'), ws)
    await manager.handle_field_message('streamer', gps_msg(0, 0), ws)
    assert manager.streamers['streamer'].gps.lat == -23.5
    from datetime import datetime, timezone
    from ratonet.dashboard.models import GPSPosition
    assert not await manager.update_gps('streamer', GPSPosition(), datetime.now(timezone.utc), 'gps')


async def test_agent_alone_is_not_public_until_video_or_pwa(manager):
    from ratonet.dashboard.models import HealthStatus
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    await manager.handle_field_message('streamer', gps_msg(-23.5, -46.6), ws)
    streamer = manager.streamers['streamer']
    view = manager.public_view(streamer)
    assert view['is_live'] is False and view['gps'] is None  # agente do boot, sem vídeo
    streamer.health = HealthStatus(state=HealthState.DEGRADED)
    assert manager.public_view(streamer)['gps']['lat'] == -23.5  # vídeo chegando
    streamer.health = HealthStatus(state=HealthState.CRITICAL)
    assert manager.public_view(streamer)['is_live'] is False
    pwa = AsyncMock()
    await manager.connect_field(pwa, 'streamer', profile(), source='gps')
    view = manager.public_view(streamer)
    assert view['is_live'] is False and view['gps'] is None  # PWA aberta sem ponto: a casa não aparece
    await manager.handle_field_message('streamer', gps_msg(-22.9, -43.2), pwa, source='gps')
    assert manager.public_view(streamer)['is_live'] is True  # ponto da PWA: compartilhamento explícito
    await manager.handle_field_message('streamer', gps_msg(-23.5, -46.6), ws)
    assert streamer.gps.lat == -22.9  # PWA aberta e sem vídeo: o agente não toma a vez
    await manager.disconnect_field('streamer', pwa, source='gps')
    assert manager.public_view(streamer)['gps']['lat'] == -22.9  # último ponto ainda recente
    from datetime import timedelta
    manager._gps_times['streamer'] -= timedelta(seconds=61)
    view = manager.public_view(streamer)
    assert view['is_live'] is False and view['gps'] is None  # PWA parou; o agente sem fix não mantém


async def test_remove_streamer_keeps_lock_with_queued_waiter(manager):
    lock = manager._locks['streamer']
    await lock.acquire()
    removal = asyncio.create_task(manager.remove_streamer('streamer'))
    await asyncio.sleep(0)
    waiter = asyncio.create_task(lock.acquire())  # ex.: um connect_field na fila
    await asyncio.sleep(0)
    lock.release()
    await removal
    assert manager._locks['streamer'] is lock  # quem espera e quem vier depois usam o mesmo lock
    await waiter
    lock.release()


async def test_skewed_agent_clock_uses_server_time_and_warns_once(manager, caplog):
    from datetime import datetime, timedelta, timezone
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    for lat in (-23.5, -23.6):
        stale = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        await manager.handle_field_message('streamer', gps_msg(lat, -46.6, timestamp=stale), ws)
    assert manager.streamers['streamer'].gps.lat == -23.6
    assert abs((datetime.now(timezone.utc) - manager._gps_times['streamer']).total_seconds()) < 5
    assert caplog.text.count('Relógio do field agent') == 1


async def test_maintenance_survives_a_failing_streamer(manager, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from ratonet.config import settings
    monkeypatch.setattr(settings.health, 'check_interval_s', 0.01)
    broken = SimpleNamespace(health=Mock(side_effect=RuntimeError('boom')))
    manager.streamer_relay.relays['streamer'] = broken
    manager.ensure_streamer(profile())
    task = asyncio.create_task(manager._maintenance())
    await asyncio.sleep(0.05)
    assert not task.done() and broken.health.call_count >= 2
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    manager.streamer_relay.relays.clear()


async def test_session_end_forgets_cached_location(manager):
    from ratonet.dashboard import geocoder
    ws = AsyncMock()
    await manager.connect_field(ws, 'streamer', profile())
    geocoder._cache['streamer'] = (1.0, 2.0, 0.0, 'Bairro antigo')
    await manager.disconnect_field('streamer', ws)
    assert geocoder.get_cached_location('streamer') is None
