"""Telemetry sessions, media negotiation and dashboard broadcasts."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Dict, List

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from ratonet.common.logger import get_logger
from ratonet.common.protocol import MessageType, ProtocolMessage
from ratonet.config import settings
from ratonet.dashboard import geocoder, ratelimit
from ratonet.dashboard.geocoder import clear_cached_location, reverse_geocode
from ratonet.dashboard.models import (
    DashboardUpdate, GPSPosition, HardwareMetrics, HealthStatus,
    NetworkLink, StarlinkMetrics, Streamer, HealthState,
)
from ratonet.server.relay import StreamerRelayManager
from ratonet.server.srt_receiver import PortAllocator, SRTLAReceiver

log = get_logger("ws")
CAMERA_COMMAND_TIMEOUT = 5
MAX_CAMERAS = 16

MAX_DASHBOARD_CLIENTS = 1000
MAX_DASHBOARD_PER_IP = 20  # sem isso, uma máquina só ocupa o teto global e tira o mapa do ar
MAX_NETWORK_LINKS = 16
BROADCAST_INTERVAL_S = 0.2
CLOSE_TIMEOUT_S = 1.0
PWA_LIVE_S = 60  # sem ponto da PWA há mais que isso, o agente sozinho não mantém a posição pública


async def close_quietly(ws: WebSocket, code: int, reason: str) -> None:
    """Fecha sem deixar um cliente que não responde ao close travar quem chamou."""
    try:
        await asyncio.wait_for(ws.close(code=code, reason=reason), CLOSE_TIMEOUT_S)
    except Exception:
        pass


class ConnectionManager:
    def __init__(self) -> None:
        self.dashboard_clients: List[WebSocket] = []
        self._dashboards_per_ip: Counter = Counter()
        self.field_agents: Dict[str, WebSocket] = {}
        self.gps_agents: Dict[str, WebSocket] = {}
        self._camera_requests = {}
        self._cameras = {}  # sessão de campo -> {"ids", "active"}
        self.streamers: Dict[str, Streamer] = {}
        self.streamer_relay = StreamerRelayManager()
        self.port_allocator = PortAllocator(settings.srt.base_port, settings.srt.max_links,
                                            settings.srt.max_streamers)
        self.srtla_receivers: Dict[str, SRTLAReceiver] = {}
        # Lock por streamer: I/O lento de um (FFmpeg, close) não atrasa os outros.
        self._locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last_broadcast: Dict[str, float] = {}
        self._pending_broadcasts: Dict[str, asyncio.Task] = {}
        self._geocoding: Dict[str, asyncio.Task] = {}
        self._gps_times: Dict[str, datetime] = {}
        self._gps_sources: Dict[str, str] = {}
        self._clock_warned: set = set()
        self._maintenance_task = None
        self._obs = None

    async def start(self) -> None:
        if settings.obs.streamer_id:
            from ratonet.server.obs_controller import OBSController
            self._obs = OBSController.from_config()
            await self._obs.connect()
        self._maintenance_task = asyncio.create_task(self._maintenance())

    async def stop(self) -> None:
        tasks = list(self._geocoding.values()) + list(self._pending_broadcasts.values())
        if self._maintenance_task:
            tasks.append(self._maintenance_task)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.streamer_relay.stop_all()
        await asyncio.gather(*(r.stop() for r in self.srtla_receivers.values()))
        self.srtla_receivers.clear()
        if self._obs:
            self._obs.disconnect()
        for ws in self.field_agents.values():
            self._cancel_camera_requests(ws)
        self.field_agents.clear()
        self.gps_agents.clear()
        self.dashboard_clients.clear()
        self._dashboards_per_ip.clear()
        self.streamers.clear()
        self.port_allocator.allocations.clear()
        self._gps_times.clear()
        self._gps_sources.clear()
        self._clock_warned.clear()
        self._geocoding.clear()
        self._pending_broadcasts.clear()
        self._last_broadcast.clear()
        await geocoder.close()

    def publicly_live(self, streamer: Streamer) -> bool:
        """Ao vivo para o público: vídeo chegando ou PWA compartilhando a posição.

        O agente sozinho não conta: ele sobe no boot e mostraria onde o equipamento está fora da live.
        Sem vídeo, só um ponto vindo da PWA é público; via REST ela não tem sessão, então conta
        só enquanto o último ponto é recente.
        """
        if streamer.health.state in (HealthState.HEALTHY, HealthState.DEGRADED):
            return True
        if self._gps_sources.get(streamer.id) != "gps":
            return False
        last_gps = self._gps_times.get(streamer.id)
        return streamer.id in self.gps_agents or (
            last_gps is not None and (datetime.now(timezone.utc) - last_gps).total_seconds() < PWA_LIVE_S)

    def public_view(self, streamer: Streamer) -> dict:
        """Streamer como sai para o público: sem posição se ele a escondeu ou não está ao vivo."""
        data = streamer.model_dump(mode="json")
        data["is_live"] = self.publicly_live(streamer)
        if not (streamer.location_public and data["is_live"]):
            data["gps"] = data["location_name"] = None
        return data

    async def connect_dashboard(self, ws: WebSocket) -> bool:
        await ws.accept()
        ip = ratelimit.client_key(ws)
        if (len(self.dashboard_clients) >= MAX_DASHBOARD_CLIENTS
                or self._dashboards_per_ip[ip] >= MAX_DASHBOARD_PER_IP):
            await ws.close(code=1013, reason="Dashboard lotado, tente mais tarde")
            return False
        self.dashboard_clients.append(ws)
        self._dashboards_per_ip[ip] += 1
        update = DashboardUpdate(type="full_sync", data={
            "streamers": [self.public_view(s) for s in self.streamers.values()]})
        await ws.send_text(update.model_dump_json())
        return True

    def disconnect_dashboard(self, ws: WebSocket) -> None:
        if ws in self.dashboard_clients:
            self.dashboard_clients.remove(ws)
            ip = ratelimit.client_key(ws)
            self._dashboards_per_ip[ip] -= 1
            if self._dashboards_per_ip[ip] <= 0:
                del self._dashboards_per_ip[ip]

    async def broadcast_to_dashboards(self, update: DashboardUpdate) -> None:
        data = update.model_dump_json()

        async def send(client):
            try:
                await asyncio.wait_for(client.send_text(data), timeout=2)
            except Exception:
                self.disconnect_dashboard(client)
                await close_quietly(client, 1013, "Cliente lento")  # o navegador reconecta no onclose

        await asyncio.gather(*(send(c) for c in list(self.dashboard_clients)))

    def ensure_streamer(self, data: dict) -> Streamer:
        sid = data["id"]
        if sid not in self.streamers:
            fields = {k: v for k, v in data.items() if k in (
                "id", "name", "avatar_url", "color", "is_crown", "socials")}
            fields["location_public"] = data.get("config", {}).get("public_location", True)
            self.streamers[sid] = Streamer.model_validate(fields)
            self.streamers[sid].is_live = True
        return self.streamers[sid]

    async def connect_field(self, ws: WebSocket, streamer_id: str, streamer_data: dict,
                            source: str = "field", video: bool = False,
                            transport: str = "srt") -> None:
        """Registra a sessão; o WebSocket já deve estar aceito e autenticado."""
        async with self._locks[streamer_id]:
            sessions = self.gps_agents if source == "gps" else self.field_agents
            previous = sessions.get(streamer_id)
            sessions[streamer_id] = ws
            if previous and previous is not ws:
                if source == "field":
                    self._cancel_camera_requests(previous)
                await close_quietly(previous, 4000, "Sessão substituída")
            streamer = self.ensure_streamer(streamer_data)
            if source == "field":
                await self._stop_video(streamer_id)
                streamer.health = HealthStatus()
                self._clock_warned.discard(streamer_id)  # o aviso de relógio é por sessão
            config = None
            try:
                if source == "field" and video:
                    port = self.port_allocator.allocate(streamer_id)
                    passphrase = secrets.token_urlsafe(24)
                    use_srtla = False
                    if transport == "srtla" and settings.srtla.enabled:
                        receiver = SRTLAReceiver(port + 1, port, settings.srtla.binary_path)
                        use_srtla = await receiver.start()
                        if use_srtla:
                            self.srtla_receivers[streamer_id] = receiver
                    destinations = streamer_data.get("config", {}).get("stream_destinations", [])
                    await self.streamer_relay.start_for_streamer(
                        streamer_id, destinations, port, passphrase, localhost=use_srtla)
                    config = {"transport": "srtla" if use_srtla else "srt",
                              "port": port + 1 if use_srtla else port,
                              "passphrase": passphrase, "latency_ms": settings.srt.latency_ms}
                await ws.send_json({"type": "session_ready", "data": {"video": config}})
            except Exception:
                if source == "field":
                    await self._stop_video(streamer_id)
                sessions.pop(streamer_id, None)
                if streamer_id not in self.field_agents and streamer_id not in self.gps_agents:
                    self.streamers.pop(streamer_id, None)
                await ws.close(code=1013, reason="Não foi possível iniciar a sessão")
                raise
        await self.broadcast_streamer(streamer_id)

    async def _stop_video(self, streamer_id: str) -> None:
        await self.streamer_relay.stop_for_streamer(streamer_id)
        receiver = self.srtla_receivers.get(streamer_id)
        if receiver:
            await receiver.stop()
            self.srtla_receivers.pop(streamer_id, None)
        self.port_allocator.release(streamer_id)

    async def disconnect_field(self, streamer_id: str, ws: WebSocket, source: str = "field") -> None:
        sessions = self.gps_agents if source == "gps" else self.field_agents
        if sessions.get(streamer_id) is not ws:
            return  # já substituída ou removida (ex.: conta excluída): não recria o lock
        async with self._locks[streamer_id]:
            if sessions.get(streamer_id) is not ws:
                return  # A late disconnect must not remove the replacement session.
            sessions.pop(streamer_id, None)
            if source == "field":
                self._cancel_camera_requests(ws)
                await self._stop_video(streamer_id)
                if streamer_id in self.streamers:
                    previous = self.streamers[streamer_id].health.state
                    self.streamers[streamer_id].health = HealthStatus(state=HealthState.DOWN, message="Agente desconectado")
                    await self._notify_obs(streamer_id, previous)
            if streamer_id not in self.field_agents and streamer_id not in self.gps_agents:
                await self._remove_live(streamer_id)
                return
        await self.broadcast_streamer(streamer_id)

    async def remove_streamer(self, streamer_id: str, code: int = 1008,
                              reason: str = "Removido pelo admin") -> None:
        async with self._locks[streamer_id]:
            for sessions in (self.field_agents, self.gps_agents):
                ws = sessions.pop(streamer_id, None)
                if ws:
                    self._cancel_camera_requests(ws)
                    await close_quietly(ws, code, reason)
            await self._stop_video(streamer_id)
            await self._remove_live(streamer_id)
        lock = self._locks.get(streamer_id)
        # locked() já é False com alguém na fila; quem espera precisa continuar no mesmo lock.
        if lock and not lock.locked() and not getattr(lock, "_waiters", None):
            self._locks.pop(streamer_id, None)

    async def _remove_live(self, streamer_id: str) -> None:
        self.streamers.pop(streamer_id, None)
        self._gps_times.pop(streamer_id, None)
        self._gps_sources.pop(streamer_id, None)
        self._last_broadcast.pop(streamer_id, None)
        self._clock_warned.discard(streamer_id)
        for tasks in (self._geocoding, self._pending_broadcasts):
            task = tasks.pop(streamer_id, None)
            if task:
                task.cancel()
        clear_cached_location(streamer_id)
        await self.broadcast_to_dashboards(DashboardUpdate(
            type="streamer_offline", data={"streamer_id": streamer_id}))

    async def broadcast_streamer(self, streamer_id: str) -> None:
        streamer = self.streamers.get(streamer_id)
        if streamer:
            await self.broadcast_to_dashboards(DashboardUpdate(type="streamer_update", data={
                "streamer_id": streamer_id, "streamer": self.public_view(streamer)}))

    def schedule_broadcast(self, streamer_id: str) -> None:
        """Broadcast de telemetria: no máximo um por streamer a cada BROADCAST_INTERVAL_S.

        O estado já foi atualizado; só o envio espera, e o último estado sempre sai.
        """
        if streamer_id not in self._pending_broadcasts:
            self._pending_broadcasts[streamer_id] = asyncio.create_task(
                self._throttled_broadcast(streamer_id))

    async def _throttled_broadcast(self, streamer_id: str) -> None:
        last = self._last_broadcast.get(streamer_id, 0.0)
        await asyncio.sleep(max(0.0, last + BROADCAST_INTERVAL_S - time.monotonic()))
        # Sai da fila antes de enviar: o que chegar durante o envio agenda o próximo.
        self._pending_broadcasts.pop(streamer_id, None)
        self._last_broadcast[streamer_id] = time.monotonic()
        await self.broadcast_streamer(streamer_id)

    async def update_profile(self, streamer_id: str, **fields) -> None:
        """Aplica na hora mudanças de perfil (nome, avatar, cor, crown, privacidade) durante a live."""
        streamer = self.streamers.get(streamer_id)
        if streamer and fields:
            for key, value in fields.items():
                setattr(streamer, key, value)
            await self.broadcast_streamer(streamer_id)

    async def update_gps(self, streamer_id: str, gps: GPSPosition,
                         recorded_at: datetime, source: str = "gps") -> bool:
        # (0,0) é GPS sem fix; o agente sem fix não pode tirar a vez da PWA.
        if (gps.lat == 0 and gps.lng == 0) or (source == "field" and gps.fix == "none"):
            return False
        now = datetime.now(timezone.utc)
        if recorded_at.tzinfo is None:
            recorded_at = recorded_at.replace(tzinfo=timezone.utc)
        age = (now - recorded_at).total_seconds()
        if age > 60 or age < -30 or recorded_at <= self._gps_times.get(streamer_id, datetime.min.replace(tzinfo=timezone.utc)):
            return False
        streamer = self.streamers.get(streamer_id)
        if not streamer:
            return False
        if source == "field":
            # Sem vídeo, a PWA aberta manda na posição: o ponto do agente (talvez em casa) não pode vazar.
            no_video = streamer.health.state not in (HealthState.HEALTHY, HealthState.DEGRADED)
            last_gps = self._gps_times.get(streamer_id)
            pwa_fresh = (self._gps_sources.get(streamer_id) == "gps" and last_gps
                         and (now - last_gps).total_seconds() < 15)
            if (no_video and streamer_id in self.gps_agents) or pwa_fresh:
                return False
        self._gps_times[streamer_id] = recorded_at
        self._gps_sources[streamer_id] = source
        streamer.gps = gps
        streamer.updated_at = now
        task = self._geocoding.get(streamer_id)
        if task is None or task.done():
            self._geocoding[streamer_id] = asyncio.create_task(self._update_location(streamer_id, gps))
        return True

    def cameras(self, streamer_id: str):
        """Câmeras informadas pela sessão de campo atual do streamer, ou None."""
        return self._cameras.get(self.field_agents.get(streamer_id))

    def _cancel_camera_requests(self, ws: WebSocket) -> None:
        self._cameras.pop(ws, None)  # a sessão acabou: a lista dela não vale para a próxima
        for owner, result in self._camera_requests.values():
            if owner is ws and not result.done():
                result.set_result(("disconnected", None))

    async def select_camera(self, streamer_id: str, camera_id: str):
        async def send_and_wait():
            if streamer_id not in self.field_agents:
                return "disconnected", None  # sem sessão: não recria o lock (ver disconnect_field)
            # connect_field segura este lock até mandar session_ready; o corte não pode chegar antes.
            async with self._locks[streamer_id]:
                ws = self.field_agents.get(streamer_id)
            if ws is None:
                return "disconnected", None
            request_id = secrets.token_hex(16)
            result = asyncio.get_running_loop().create_future()
            self._camera_requests[request_id] = (ws, result)
            try:
                await ws.send_json({"type": "select_camera", "data": {
                    "camera_id": camera_id, "request_id": request_id}})
                return await result
            except (WebSocketDisconnect, RuntimeError, OSError):
                return "disconnected", None
            finally:
                self._camera_requests.pop(request_id, None)

        try:
            return await asyncio.wait_for(send_and_wait(), CAMERA_COMMAND_TIMEOUT)
        except asyncio.TimeoutError:
            return "timeout", None

    async def handle_field_message(self, streamer_id: str, raw: str,
                                   ws: WebSocket = None, source: str = "field") -> None:
        sessions = self.gps_agents if source == "gps" else self.field_agents
        if ws is not None and sessions.get(streamer_id) is not ws:
            return
        streamer = self.streamers.get(streamer_id)
        if not streamer:
            return
        try:
            msg = ProtocolMessage.model_validate_json(raw)
            if msg.streamer_id != streamer_id:
                return
            if msg.type == MessageType.CAMERA_RESULT:
                request_id = msg.data.get("request_id")
                status = msg.data.get("status")
                active = msg.data.get("active_camera")
                if source == "field" and ws is not None and isinstance(request_id, str):
                    pending = self._camera_requests.get(request_id)
                    if (pending and pending[0] is ws and not pending[1].done()
                            and (active is None or isinstance(active, str) and 1 <= len(active) <= 128)
                            and status in ("selected", "unknown", "unavailable", "inactive")):
                        pending[1].set_result((status, active))
                return
            if msg.type == MessageType.CAMERAS:
                # Fica fora do Streamer: os nomes das câmeras não vão para o mapa público.
                ids, active = msg.data.get("ids"), msg.data.get("active")
                if source == "field" and ws is not None and isinstance(ids, list):
                    if not ids:
                        self._cameras.pop(ws, None)
                    elif (len(ids) <= MAX_CAMERAS and active in ids
                          and all(isinstance(i, str) and 1 <= len(i) <= 128 for i in ids)):
                        self._cameras[ws] = {"ids": ids, "active": active}
                return
            if msg.type == MessageType.GPS:
                recorded_at = msg.data.get("recorded_at")
                if recorded_at:
                    recorded_at = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
                recorded_at = recorded_at or msg.timestamp
                if source == "field":
                    recorded_at = self._field_clock(streamer_id, recorded_at)
                if not await self.update_gps(streamer_id, GPSPosition(**msg.data), recorded_at, source):
                    return
            elif source == "field" and msg.type == MessageType.HARDWARE:
                streamer.hardware = HardwareMetrics(**msg.data)
            elif source == "field" and msg.type == MessageType.NETWORK:
                streamer.network_links = [
                    NetworkLink(**link) for link in msg.data.get("links", [])[:MAX_NETWORK_LINKS]]
            elif source == "field" and msg.type == MessageType.STARLINK:
                streamer.starlink = StarlinkMetrics(**msg.data)
            else:
                return  # Health comes from received video, never from client claims.
        except (ValidationError, ValueError, TypeError, AttributeError):
            log.warning("Telemetria inválida de %s", streamer_id)
            return
        streamer.updated_at = datetime.now(timezone.utc)
        self.schedule_broadcast(streamer_id)

    def _field_clock(self, streamer_id: str, recorded_at: datetime) -> datetime:
        """Hora do ponto do agente; relógio fora da janela aceita (Pi sem RTC antes do NTP) usa a do servidor.

        O agente manda ao vivo, sem fila: a hora do servidor é tão boa quanto a dele.
        """
        now = datetime.now(timezone.utc)
        if recorded_at.tzinfo is None:
            recorded_at = recorded_at.replace(tzinfo=timezone.utc)
        skew = (recorded_at - now).total_seconds()
        if -60 <= skew <= 30:  # mesma janela de update_gps
            return recorded_at
        if streamer_id not in self._clock_warned:
            self._clock_warned.add(streamer_id)
            log.warning("Relógio do field agent de %s está %.0f s fora; usando a hora do servidor",
                        streamer_id, skew)
        return now

    async def _update_location(self, streamer_id: str, gps: GPSPosition) -> None:
        location = await reverse_geocode(streamer_id, gps.lat, gps.lng)
        streamer = self.streamers.get(streamer_id)
        if streamer and location:
            streamer.location_name = location

    async def _maintenance(self) -> None:
        while True:
            await asyncio.sleep(settings.health.check_interval_s)
            for sid, streamer in list(self.streamers.items()):
                try:
                    relay = self.streamer_relay.relays.get(sid)
                    if relay:
                        previous = streamer.health.state
                        streamer.health = relay.health()
                        await self._notify_obs(sid, previous)
                        await self.broadcast_streamer(sid)
                    elif sid not in self.field_agents and sid not in self.gps_agents:
                        if (datetime.now(timezone.utc) - streamer.updated_at).total_seconds() > 30:
                            await self._remove_live(sid)
                except Exception:
                    # Sem isto, uma falha (OBS, relay) mataria a saúde e a expiração de todos.
                    log.exception("Falha na manutenção de %s; segue no próximo ciclo", sid)

    async def _notify_obs(self, sid: str, previous: HealthState) -> None:
        streamer = self.streamers.get(sid)
        if not self._obs or sid != settings.obs.streamer_id or not streamer:
            return
        from ratonet.server.health import StreamState
        if previous != streamer.health.state and streamer.health.state != HealthState.UNKNOWN:
            old = StreamState(previous.value) if previous != HealthState.UNKNOWN else StreamState.DOWN
            await self._obs.on_state_change(sid, old, StreamState(streamer.health.state.value), streamer.health.score)


manager = ConnectionManager()
