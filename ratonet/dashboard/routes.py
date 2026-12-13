"""REST endpoints do dashboard — registro, perfil, streamers, saúde."""

from __future__ import annotations

import asyncio
import sqlite3
from collections import defaultdict
from typing import Annotated, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request

from ratonet.common.logger import get_logger
from ratonet.config import DEFAULT_SERVER_WS_URL, settings
from ratonet.dashboard import db, ratelimit
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from ratonet.dashboard.geocoder import get_cached_location
from ratonet.dashboard.models import (
    MAX_STREAM_DESTINATIONS, GPSPosition, ProfileUpdate, RegisterRequest,
    RegisterResponse, StreamDestination, StreamerPublic,
)
from ratonet.dashboard.ws_handler import manager

log = get_logger("routes")
router = APIRouter(prefix="/api")

# Read-modify-write do config: sem o lock, dois PUTs simultâneos perdem um dos dois.
# shortcut: lock em memória e por processo; trocar por transação no banco se rodar mais de um worker
_config_locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _server_ws_url(request: Request) -> str:
    """URL do /ws/field: a configurada, ou derivada da própria requisição."""
    if settings.field.server_ws_url != DEFAULT_SERVER_WS_URL:
        return settings.field.server_ws_url
    scheme = "wss" if request.url.scheme == "https" else "ws"
    return f"{scheme}://{request.url.netloc}/ws/field"


async def _update_config(streamer_id: str, **changes) -> None:
    async with _config_locks[streamer_id]:
        current = await db.get_streamer_by_id(streamer_id, db_path=settings.database.path)
        config = current.get("config", {}) if current else {}
        config.update(changes)
        await db.update_streamer(streamer_id, db_path=settings.database.path, config=config)


def _location_public(streamer: dict) -> bool:
    return streamer.get("config", {}).get("public_location", True)


async def _check_name_free(name: str, streamer_id: str = "") -> None:
    # Dois marcadores com o mesmo nome no mapa público permitiriam se passar por outro streamer.
    # shortcut: compara só casefold (homógrafos, "Rato." e espaços internos passam) e nome/avatar
    # mudam sem nova moderação; zerar a aprovação na troca se aparecer abuso
    if await db.name_taken(name, exclude_id=streamer_id, db_path=settings.database.path):
        raise HTTPException(status_code=409, detail="Nome já usado por outro streamer")


async def delete_account(streamer_id: str, code: int, reason: str) -> None:
    """Apaga o streamer do banco e todo o estado dele em memória (sessões, vídeo, posição)."""
    await db.delete_streamer(streamer_id, db_path=settings.database.path)
    await manager.remove_streamer(streamer_id, code=code, reason=reason)
    _config_locks.pop(streamer_id, None)


# --- Registro ---

@router.post("/register", response_model=RegisterResponse)
async def register_streamer(req: RegisterRequest, request: Request):
    """Cadastra novo streamer na plataforma."""
    ip = ratelimit.client_key(request)
    if ratelimit.register_limit.blocked(ip):
        raise HTTPException(status_code=429, detail="Muitos cadastros deste IP. Tente mais tarde.")
    ratelimit.register_limit.hit(ip)

    existing = await db.get_streamer_by_email(req.email, db_path=settings.database.path)
    if existing:
        raise HTTPException(status_code=409, detail="Email já cadastrado")
    await _check_name_free(req.name)

    try:
        result = await db.create_streamer(
            name=req.name,
            email=req.email,
            avatar_url=req.avatar_url,
            color=req.color,
            socials=req.socials,
            auto_approve=settings.database.auto_approve,
            db_path=settings.database.path,
        )
    except sqlite3.IntegrityError:  # cadastro concorrente com o mesmo email
        raise HTTPException(status_code=409, detail="Email já cadastrado")

    msg = "Cadastro realizado! Aguardando aprovação do admin."
    if settings.database.auto_approve:
        msg = ("Cadastro aprovado automaticamente: telemetria e mapa já funcionam. "
               "O vídeo é liberado depois que o admin confirmar a conta.")

    return RegisterResponse(
        id=result["id"],
        name=result["name"],
        api_key=result["api_key"],
        pull_key=result.get("pull_key", ""),
        approved=result["approved"],
        server_url=_server_ws_url(request),
        message=msg,
    )


# --- Perfil do Streamer (autenticado por api_key) ---

async def _get_current_streamer(
    request: Request,
    authorization: str = Header(default=""),
    api_key: str = Query(default="", description="Legado: prefira Authorization: Bearer <api_key>"),
):
    """Autentica streamer pela API key (header Bearer; query api_key como legado)."""
    scheme, _, value = authorization.partition(" ")
    key = value.strip() if scheme.lower() == "bearer" else api_key
    if not key:
        raise HTTPException(status_code=401, detail="API key obrigatória")
    streamer = await db.get_streamer_by_api_key(key, db_path=settings.database.path)
    if not streamer:
        # Bloqueia só a falha: a key válida passa mesmo de um IP compartilhado (CGNAT do 4G).
        ip = ratelimit.client_key(request)
        if ratelimit.api_key_failures.blocked(ip):
            raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde alguns minutos.")
        ratelimit.api_key_failures.hit(ip)
        raise HTTPException(status_code=401, detail="API key inválida")
    return streamer


CurrentStreamer = Annotated[dict, Depends(_get_current_streamer)]


@router.get("/me")
async def get_my_profile(streamer: CurrentStreamer):
    """Retorna dados do próprio streamer."""
    safe = {k: v for k, v in streamer.items() if k != "api_key"}
    safe["public_location"] = _location_public(streamer)
    safe["cameras"] = manager.cameras(streamer["id"])  # multicâmera: o painel mostra os botões de troca
    live = manager.streamers.get(streamer["id"])
    if live:
        safe["is_live"] = True
        safe["gps"] = live.gps.model_dump()
        safe["hardware"] = live.hardware.model_dump()
        safe["health"] = live.health.model_dump()
    else:
        safe["is_live"] = False
    return safe


@router.put("/me")
async def update_my_profile(update: ProfileUpdate, streamer: CurrentStreamer):
    """Atualiza perfil do streamer."""
    updates = update.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar")
    updated = list(updates.keys())
    # O painel sempre manda o nome: só checa se mudou, senão duplicatas antigas travam qualquer edição.
    if "name" in updates and updates["name"].strip().casefold() != streamer["name"].strip().casefold():
        await _check_name_free(updates["name"], streamer["id"])
    public_location = updates.pop("public_location", None)
    if public_location is not None:
        await _update_config(streamer["id"], public_location=public_location)
    if updates:
        await db.update_streamer(streamer["id"], db_path=settings.database.path, **updates)
    if public_location is not None:
        updates["location_public"] = public_location
    await manager.update_profile(streamer["id"], **updates)  # chega na hora à live em curso
    return {"message": "Perfil atualizado", "updated": updated}


@router.delete("/me")
async def delete_my_account(streamer: CurrentStreamer, request: Request):
    """Exclui a própria conta (LGPD, art. 18, VI): dados, keys, destinos e sessões ao vivo."""
    await delete_account(streamer["id"], code=4001, reason="Conta excluída pelo titular")
    log.info("Conta excluída pelo titular: %s (%s) de %s", streamer["name"], streamer["id"],
             request.client.host if request.client else "?")
    return {"message": "Conta excluída"}


@router.post("/me/rotate-key")
async def rotate_api_key(streamer: CurrentStreamer):
    """Gera nova API key; a atual deixa de valer e as sessões ao vivo caem."""
    new_key = await db.rotate_key(streamer["id"], "api_key", db_path=settings.database.path)
    await manager.remove_streamer(streamer["id"], code=4001, reason="API key rotacionada")
    log.info("API key rotacionada: %s (%s)", streamer["name"], streamer["id"])
    return {"api_key": new_key}


@router.post("/me/rotate-pull-key")
async def rotate_pull_key(streamer: CurrentStreamer):
    """Gera nova pull key; as URLs de overlay antigas param de funcionar."""
    new_key = await db.rotate_key(streamer["id"], "pull_key", db_path=settings.database.path)
    log.info("Pull key rotacionada: %s (%s)", streamer["name"], streamer["id"])
    return {"pull_key": new_key}


@router.get("/me/config")
async def get_my_field_config(streamer: CurrentStreamer, request: Request):
    """Retorna configuração pronta para o field agent."""
    api_key = streamer["api_key"]
    server_ws_url = _server_ws_url(request)
    return {
        "streamer_id": streamer["id"],
        "server_ws_url": server_ws_url,
        "api_key": api_key,
        "env_content": (
            f"FIELD_SERVER_WS_URL={server_ws_url}\n"
            f"FIELD_STREAMER_ID={streamer['id']}\n"
            f"FIELD_API_KEY={api_key}\n"
            f"FIELD_TELEMETRY_INTERVAL_S=1.0\n"
            f"FIELD_GPS_DEVICE=localhost:2947\n"
            f"FIELD_STARLINK_ADDR=192.168.100.1:9200\n"
        ),
    }


# --- Stream Destinations ---

def _mask_rtmp_url(url: str) -> str:
    """Mascara a stream key na URL RTMP."""
    parts = url.rsplit("/", 1)
    if len(parts) == 2 and len(parts[1]) > 4:
        return parts[0] + "/" + parts[1][:4] + "***"
    return url


@router.get("/me/destinations")
async def get_my_destinations(streamer: CurrentStreamer):
    """Lista destinos de stream configurados."""
    config = streamer.get("config", {})
    destinations = config.get("stream_destinations", [])
    # Mascara as URLs RTMP
    masked = []
    for dest in destinations:
        masked.append({
            "platform": dest.get("platform", "custom"),
            "rtmp_url": _mask_rtmp_url(dest.get("rtmp_url", "")),
            "enabled": dest.get("enabled", True),
        })
    return {"destinations": masked}


@router.put("/me/destinations")
async def update_my_destinations(
    destinations: Annotated[List[StreamDestination], Body(max_length=MAX_STREAM_DESTINATIONS)],
    streamer: CurrentStreamer,
):
    """Atualiza lista de destinos de stream (Twitch, YouTube, etc.)."""
    await _update_config(streamer["id"], stream_destinations=[d.model_dump() for d in destinations])
    log.info("Destinations atualizados para %s: %d destinos", streamer["name"], len(destinations))
    return {"message": "Destinos atualizados", "count": len(destinations)}


@router.get("/me/destinations/full")
async def get_my_destinations_full(streamer: CurrentStreamer):
    """Lista destinos de stream SEM mascarar (para o painel do streamer editar)."""
    config = streamer.get("config", {})
    destinations = config.get("stream_destinations", [])
    return {"destinations": destinations}


# --- LivePix ---

class LivePixToken(BaseModel):
    token: str = Field(max_length=512)


@router.get("/me/livepix")
async def get_my_livepix(streamer: CurrentStreamer):
    """Retorna token LivePix configurado."""
    config = streamer.get("config", {})
    return {"token": config.get("livepix_token", "")}


@router.put("/me/livepix")
async def update_my_livepix(data: LivePixToken, streamer: CurrentStreamer):
    """Salva token LivePix no config."""
    await _update_config(streamer["id"], livepix_token=data.token)
    return {"message": "Token LivePix salvo"}


# --- Streamers públicos ---

@router.get("/map")
async def get_map_config():
    """Tiles e atribuição do mapa público (DASHBOARD_MAP_TILE_URL / DASHBOARD_MAP_ATTRIBUTION)."""
    return {"tile_url": settings.dashboard.map_tile_url,
            "attribution": settings.dashboard.map_attribution}


@router.get("/streamers")
async def get_streamers():
    """Retorna streamers aprovados com dados de telemetria ao vivo."""
    db_streamers = await db.list_streamers(approved_only=True, db_path=settings.database.path)

    result = []
    for s in db_streamers:
        entry = {
            "id": s["id"],
            "name": s["name"],
            "avatar_url": s["avatar_url"],
            "color": s["color"],
            "is_crown": s["is_crown"],
            "socials": s["socials"],
            "location_public": _location_public(s),
        }
        live = manager.streamers.get(s["id"])
        if live and manager.publicly_live(live):
            entry["is_live"] = True
            entry["gps"] = live.gps.model_dump()
            entry["hardware"] = live.hardware.model_dump()
            entry["network_links"] = [nl.model_dump() for nl in live.network_links]
            entry["starlink"] = live.starlink.model_dump()
            entry["health"] = live.health.model_dump()
            entry["updated_at"] = live.updated_at.isoformat()
        else:
            entry["is_live"] = False
        if not entry["location_public"]:
            entry["gps"] = entry["location_name"] = None
        result.append(entry)

    return result


@router.get("/streamers/{streamer_id}", response_model=StreamerPublic)
async def get_streamer(streamer_id: str):
    """Retorna dados de um streamer específico."""
    s = await db.get_streamer_by_id(streamer_id, db_path=settings.database.path)
    if not s:
        raise HTTPException(status_code=404, detail="Streamer não encontrado")
    if not s["approved"]:
        raise HTTPException(status_code=403, detail="Streamer não aprovado")

    result = StreamerPublic.model_validate(s).model_dump(mode="json")
    result["location_public"] = _location_public(s)
    live = manager.streamers.get(streamer_id)
    if live and manager.publicly_live(live):
        result["is_live"] = True
        result["gps"] = live.gps.model_dump()
    else:
        result["is_live"] = False
    if not result["location_public"]:
        result["gps"] = result["location_name"] = None
    return result


# --- Overlay data (autenticado por pull_key) ---

@router.get("/overlay/data/{streamer_id}")
async def get_overlay_data(
    streamer_id: str,
    pull_key: str = Query(..., description="Pull key (read-only) do streamer"),
):
    """Retorna dados para overlays OBS (GPS, health, rede, localização)."""
    streamer_db = await db.get_streamer_by_pull_key(pull_key, db_path=settings.database.path)
    if not streamer_db or streamer_db["id"] != streamer_id:
        raise HTTPException(status_code=401, detail="Pull key inválida")

    config = streamer_db.get("config", {})
    livepix_token = config.get("livepix_token", "")

    live = manager.streamers.get(streamer_id)
    if not live:
        return {
            "is_live": False,
            "streamer_id": streamer_id,
            "name": streamer_db["name"],
            "livepix_token": livepix_token,
        }

    return {
        "is_live": True,
        "streamer_id": streamer_id,
        "name": streamer_db["name"],
        "gps": live.gps.model_dump(),
        "hardware": live.hardware.model_dump(),
        "network_links": [nl.model_dump() for nl in live.network_links],
        "starlink": live.starlink.model_dump(),
        "health": live.health.model_dump(),
        "location_name": get_cached_location(streamer_id) or "",
        "livepix_token": livepix_token,
        "updated_at": live.updated_at.isoformat(),
    }


# --- Location push (REST fallback para PWA) ---

class LocationPush(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    speed_kmh: float = 0.0
    altitude_m: float = 0.0
    heading: float = 0.0
    accuracy_m: float = 0.0
    recorded_at: Optional[datetime] = None


@router.post("/location")
async def push_location(
    location: LocationPush,
    streamer_db: CurrentStreamer,
    streamer_id: str = Query(...),
):
    """Push GPS via REST (fallback para quando WebSocket não está disponível)."""
    if streamer_db["id"] != streamer_id:
        raise HTTPException(status_code=401, detail="Credenciais inválidas")
    if not streamer_db["approved"]:
        raise HTTPException(status_code=403, detail="Streamer não aprovado")

    now = datetime.now(timezone.utc)
    recorded_at = location.recorded_at or now
    if recorded_at.tzinfo is None:
        recorded_at = recorded_at.replace(tzinfo=timezone.utc)
    age = (now - recorded_at).total_seconds()
    if age > 60 or age < -30:
        return {"accepted": False, "message": "Ponto fora da janela ao vivo"}
    manager.ensure_streamer(streamer_db)
    accepted = await manager.update_gps(
        streamer_id, GPSPosition(**location.model_dump()), recorded_at)
    if accepted:
        manager.schedule_broadcast(streamer_id)
    return {"accepted": accepted, "message": "Localização processada"}


@router.get("/health")
async def get_health():
    """Retorna health status de streamers ao vivo."""
    return {
        sid: {"name": s.name, "health": s.health.model_dump(mode="json")}
        for sid, s in manager.streamers.items()
    }


@router.get("/status")
async def get_status():
    """Status geral do sistema."""
    total_registered = await db.count_streamers(db_path=settings.database.path)
    total_approved = await db.count_streamers(approved_only=True, db_path=settings.database.path)
    return {
        "streamers_registered": total_registered,
        "streamers_approved": total_approved,
        "streamers_online": len(manager.streamers),
        "dashboard_clients": len(manager.dashboard_clients),
        "field_agents": len(manager.field_agents),
    }


class CameraSelection(BaseModel):
    model_config = {"extra": "forbid"}
    camera_id: str = Field(min_length=1, max_length=128)


@router.post("/me/camera")
async def select_camera(selection: CameraSelection, streamer: CurrentStreamer):
    """Pede o corte ao field agent do próprio streamer e espera a confirmação."""
    if not streamer["approved"]:
        raise HTTPException(status_code=403, detail="Streamer não aprovado")
    # Mesma regra do /ws/field: conta aprovada automaticamente não tem vídeo até o admin confirmar.
    if not streamer["approved_by_admin"]:
        raise HTTPException(status_code=403, detail="Vídeo liberado só depois que o admin confirmar a conta")
    result, active = await manager.select_camera(streamer["id"], selection.camera_id)
    if result == "selected":
        return {"status": result, "camera_id": selection.camera_id}
    code, detail = {
        "disconnected": (409, "Field agent desconectado"),
        "inactive": (409, "Troca de câmeras indisponível nesta sessão"),
        "unavailable": (409, "Câmera sem vídeo recente. A seleção atual foi preservada."),
        "unknown": (404, "Câmera desconhecida"),
        "timeout": (504, "Field agent não confirmou a troca"),
    }[result]
    raise HTTPException(status_code=code, detail={
        "status": result, "message": detail, "active_camera": active,
    })
