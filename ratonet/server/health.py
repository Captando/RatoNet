"""Estados de saúde da stream usados pela automação do OBS.

A saúde em si vem dos frames recebidos pelo relay (RTMPRelay.health).
"""

from __future__ import annotations

from enum import Enum


class StreamState(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    DOWN = "down"
