import asyncio
import logging
import time

import httpx

from ratonet.dashboard import geocoder


def mock_client(monkeypatch, handler):
    """Troca o cliente compartilhado do geocoder por um que responde com handler."""
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(geocoder, '_client', client)
    monkeypatch.setattr(geocoder, '_request_lock', None)
    monkeypatch.setattr(geocoder, '_last_request', 0)
    monkeypatch.setattr(geocoder, '_blocked_until', 0)
    return client


async def test_slow_geocoder_does_not_block_other_tasks(monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()

    async def handler(request):
        entered.set()
        await release.wait()
        return httpx.Response(200, json={'address': {'city': 'Test City'}})

    mock_client(monkeypatch, handler)
    task = asyncio.create_task(geocoder.reverse_geocode('async-test', 1, 2))
    await asyncio.wait_for(entered.wait(), 1)
    # The HTTP response is still waiting, while the caller can keep making progress.
    assert not task.done()
    release.set()
    assert await asyncio.wait_for(task, 1) == 'Test City'
    geocoder._cache.pop('async-test', None)


async def test_requests_are_globally_spaced(monkeypatch):
    times = []

    async def handler(request):
        times.append(time.monotonic())
        return httpx.Response(200, json={'address': {'city': 'Test'}})

    mock_client(monkeypatch, handler)
    await asyncio.gather(geocoder.reverse_geocode('rate-a', 1, 2), geocoder.reverse_geocode('rate-b', 3, 4))
    assert times[1] - times[0] >= 1
    geocoder._cache.pop('rate-a', None)
    geocoder._cache.pop('rate-b', None)


async def test_sends_rounded_position_reuses_client_and_warns_on_block(monkeypatch, caplog):
    seen = []

    async def handler(request):
        seen.append(dict(request.url.params))
        return httpx.Response(429 if len(seen) == 2 else 200, json={'address': {'city': 'Test'}})

    client = mock_client(monkeypatch, handler)
    assert await geocoder.reverse_geocode('round', -23.5505199, -46.6333094) == 'Test'
    geocoder._last_request = 0  # pula o espaçamento de 1,1 s entre consultas
    with caplog.at_level(logging.WARNING, logger='ratonet.geocoder'):
        await geocoder.reverse_geocode('round', -22.9068467, -43.1728965)  # longe: consulta de novo
    assert seen[0]['lat'] == '-23.551' and seen[0]['lon'] == '-46.633'
    assert geocoder._client is client  # um cliente só, reaproveitado
    assert '429' in caplog.text
    geocoder._last_request = 0
    assert await geocoder.reverse_geocode('round', -21.0, -44.0) == 'Test'  # bloqueado: cache, sem consulta
    assert len(seen) == 2
    geocoder._cache.pop('round', None)
