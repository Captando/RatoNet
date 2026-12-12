"""Rate limit por janela deslizante, chaveado pelo IP do cliente."""

from __future__ import annotations

import ipaddress
import time
from collections import deque
from typing import Deque, Dict

from starlette.requests import HTTPConnection

# shortcut: em memória e por processo; trocar por Redis se rodar mais de um worker


def client_key(conn: HTTPConnection) -> str:
    """IP do cliente; IPv6 vira a rede /64, que um único cliente controla inteira."""
    host = conn.client.host if conn.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 6 and ip.ipv4_mapped:  # socket dual-stack: é um cliente IPv4
        return str(ip.ipv4_mapped)
    if ip.version == 6:
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return host


class RateLimiter:
    def __init__(self, limit: int, window_s: float, max_keys: int = 10_000) -> None:
        self.limit = limit
        self.window_s = window_s
        self.max_keys = max_keys
        self.hits: Dict[str, Deque[float]] = {}

    def _prune(self, key: str, now: float) -> None:
        hits = self.hits.get(key)
        while hits and now - hits[0] >= self.window_s:
            hits.popleft()
        if hits is not None and not hits:
            del self.hits[key]

    def blocked(self, key: str) -> bool:
        self._prune(key, time.monotonic())
        return len(self.hits.get(key, ())) >= self.limit

    def hit(self, key: str) -> None:
        now = time.monotonic()
        self._prune(key, now)
        if key not in self.hits and len(self.hits) >= self.max_keys:
            for old in list(self.hits):
                self._prune(old, now)
            if len(self.hits) >= self.max_keys:
                del self.hits[next(iter(self.hits))]  # descarta a chave mais antiga
        self.hits.setdefault(key, deque()).append(now)


register_limit = RateLimiter(5, 3600)
api_key_failures = RateLimiter(20, 300)
admin_failures = RateLimiter(10, 900)
