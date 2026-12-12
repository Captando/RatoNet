"""Reverse geocoding via Nominatim (OpenStreetMap) com cache em memória."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Dict, Optional, Tuple

from ratonet.common.logger import get_logger
from ratonet.config import settings
import httpx

log = get_logger("geocoder")

# Cache: streamer_id → (lat, lng, timestamp, location_name)
_cache: Dict[str, Tuple[float, float, float, str]] = {}
# Criados na primeira chamada, já dentro do loop: no Python 3.9 o Lock se prende ao loop do import.
_request_lock: Optional[asyncio.Lock] = None
_client: Optional[httpx.AsyncClient] = None
_last_request = 0.0
_blocked_until = 0.0  # depois de 403/429: insistir é o que a política do Nominatim pune

# Re-query se moveu mais de 150m ou mais de 5 minutos
_DISTANCE_THRESHOLD_M = 150.0
_TIME_THRESHOLD_S = 300.0


def _haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distância em metros entre dois pontos (fórmula de Haversine)."""
    R = 6371000  # raio da Terra em metros
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)

    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def _should_update(streamer_id: str, lat: float, lng: float) -> bool:
    """Verifica se deve re-consultar o geocoder."""
    if streamer_id not in _cache:
        return True

    cached_lat, cached_lng, cached_time, _ = _cache[streamer_id]
    elapsed = time.time() - cached_time
    distance = _haversine(cached_lat, cached_lng, lat, lng)

    return distance > _DISTANCE_THRESHOLD_M or elapsed > _TIME_THRESHOLD_S


async def reverse_geocode(streamer_id: str, lat: float, lng: float) -> Optional[str]:
    """Retorna nome do local (bairro/cidade) para coordenadas GPS.

    Usa Nominatim (OpenStreetMap) com cache inteligente.
    Retorna None se falhar (sem erro — silencioso).
    """
    if lat == 0.0 and lng == 0.0:
        return None

    global _last_request, _request_lock, _client, _blocked_until
    if not _should_update(streamer_id, lat, lng):
        return _cache[streamer_id][3]
    if time.monotonic() < _blocked_until:
        return get_cached_location(streamer_id)

    if _request_lock is None:
        _request_lock = asyncio.Lock()
    try:
        async with _request_lock:
            if not _should_update(streamer_id, lat, lng):
                return _cache[streamer_id][3]
            await asyncio.sleep(max(0, 1.1 - (time.monotonic() - _last_request)))
            _last_request = time.monotonic()
            if _client is None:
                _client = httpx.AsyncClient(
                    timeout=5, headers={"User-Agent": settings.dashboard.geocoder_user_agent})
            # 3 casas (~110 m) bastam para o zoom 14 (bairro): o terceiro não recebe a posição exata.
            response = await _client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"lat": round(lat, 3), "lon": round(lng, 3), "format": "json",
                        "zoom": 14, "addressdetails": 1},
            )
            if response.status_code in (403, 429):
                _blocked_until = time.monotonic() + 600
                log.warning("Nominatim respondeu %d: geocoding pausado por 10 min; "
                            "identifique a instalação em DASHBOARD_GEOCODER_USER_AGENT",
                            response.status_code)
            response.raise_for_status()
            data = response.json()

        address = data.get("address", {})
        parts = []
        # Tenta bairro → cidade → estado
        for key in ("suburb", "neighbourhood", "city_district"):
            if key in address:
                parts.append(address[key])
                break
        for key in ("city", "town", "village", "municipality"):
            if key in address:
                parts.append(address[key])
                break
        if "state" in address:
            parts.append(address["state"])

        location_name = ", ".join(parts) if parts else data.get("display_name", "")

        _cache[streamer_id] = (lat, lng, time.time(), location_name)
        log.debug("Geocode %s: %s", streamer_id[:8], location_name)
        return location_name

    except Exception as e:
        log.debug("Geocode falhou para %s: %s", streamer_id[:8], e)
        # Retorna cache antigo se existir
        if streamer_id in _cache:
            return _cache[streamer_id][3]
        return None


def get_cached_location(streamer_id: str) -> Optional[str]:
    """Retorna localização em cache sem fazer request."""
    if streamer_id in _cache:
        return _cache[streamer_id][3]
    return None


def clear_cached_location(streamer_id: str) -> None:
    """Esquece o local da sessão encerrada (não reaparece na próxima live)."""
    _cache.pop(streamer_id, None)


async def close() -> None:
    """Fecha o cliente HTTP no desligamento; o próximo uso recria cliente e lock no loop atual."""
    global _client, _request_lock
    if _client is not None:
        await _client.aclose()
    _client = _request_lock = None
