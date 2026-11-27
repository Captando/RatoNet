"""REST endpoints do dashboard — registro, perfil, streamers, saúde."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from ratonet.common.logger import get_logger
from ratonet.config import settings
from ratonet.dashboard import db
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from ratonet.dashboard.geocoder import get_cached_location
from ratonet.dashboard.models import DashboardUpdate, GPSPosition, ProfileUpdate, RegisterRequest, RegisterResponse, StreamDestination, StreamerPublic
from ratonet.dashboard.ws_handler import manager

log = get_logger("routes")
router = APIRouter(prefix="/api")


# --- Registro ---

@router.post("/register", response_model=RegisterResponse)
async def register_streamer(req: RegisterRequest):
    """Cadastra novo streamer na plataforma."""
    existing = await db.get_streamer_by_email(req.email, db_path=settings.database.path)
    if existing:
        raise HTTPException(status_code=409, detail="Email já cadastrado")

    result = await db.create_streamer(
        name=req.name,
        email=req.email,
        avatar_url=req.avatar_url,
        color=req.color,
        socials=req.socials,
        auto_approve=settings.database.auto_approve,
        db_path=settings.database.path,
    )

    msg = "Cadastro realizado! Aguardando aprovação do admin."
    if settings.database.auto_approve:
        msg = "Cadastro aprovado automaticamente. Configure seu field agent."

    return RegisterResponse(
        id=result["id"],
        name=result["name"],
        api_key=result["api_key"],
        pull_key=result.get("pull_key", ""),
        approved=result["approved"],
        server_url=settings.field.server_ws_url,
        message=msg,
    )


# --- Perfil do Streamer (autenticado por api_key) ---

async def _get_current_streamer(api_key: str):
    """Autentica streamer pela API key."""
    if not api_key:
        raise HTTPException(status_code=401, detail="API key obrigatória")
    streamer = await db.get_streamer_by_api_key(api_key, db_path=settings.database.path)
    if not streamer:
        raise HTTPException(status_code=401, detail="API key inválida")
    return streamer


@router.get("/me")
async def get_my_profile(api_key: str = Query(..., description="Sua API key")):
    """Retorna dados do próprio streamer."""
    streamer = await _get_current_streamer(api_key)
    safe = {k: v for k, v in streamer.items() if k != "api_key"}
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
async def update_my_profile(
    update: ProfileUpdate,
    api_key: str = Query(..., description="Sua API key"),
):
    """Atualiza perfil do streamer."""
    streamer = await _get_current_streamer(api_key)
    updates = update.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Nenhum campo para atualizar")
    await db.update_streamer(streamer["id"], db_path=settings.database.path, **updates)
    return {"message": "Perfil atualizado", "updated": list(updates.keys())}


@router.get("/me/config")
async def get_my_field_config(api_key: str = Query(..., description="Sua API key")):
    """Retorna configuração pronta para o field agent."""
    streamer = await _get_current_streamer(api_key)
    return {
        "streamer_id": streamer["id"],
        "server_ws_url": settings.field.server_ws_url,
        "api_key": api_key,
        "env_content": (
            f"FIELD_SERVER_WS_URL={settings.field.server_ws_url}\n"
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
async def get_my_destinations(api_key: str = Query(..., description="Sua API key")):
    """Lista destinos de stream configurados."""
    streamer = await _get_current_streamer(api_key)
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
    destinations: List[StreamDestination],
    api_key: str = Query(..., description="Sua API key"),
):
    """Atualiza lista de destinos de stream (Twitch, YouTube, etc.)."""
    streamer = await _get_current_streamer(api_key)
    config = streamer.get("config", {})
    config["stream_destinations"] = [d.model_dump() for d in destinations]
    await db.update_streamer(streamer["id"], db_path=settings.database.path, config=config)
    log.info("Destinations atualizados para %s: %d destinos", streamer["name"], len(destinations))
    return {"message": "Destinos atualizados", "count": len(destinations)}


@router.get("/me/destinations/full")
async def get_my_destinations_full(api_key: str = Query(..., description="Sua API key")):
    """Lista destinos de stream SEM mascarar (para o painel do streamer editar)."""
    streamer = await _get_current_streamer(api_key)
    config = streamer.get("config", {})
    destinations = config.get("stream_destinations", [])
    return {"destinations": destinations}


# --- LivePix ---

class LivePixToken(BaseModel):
    token: str


@router.get("/me/livepix")
async def get_my_livepix(api_key: str = Query(..., description="Sua API key")):
    """Retorna token LivePix configurado."""
    streamer = await _get_current_streamer(api_key)
    config = streamer.get("config", {})
    return {"token": config.get("livepix_token", "")}


@router.put("/me/livepix")
async def update_my_livepix(
    data: LivePixToken,
    api_key: str = Query(..., description="Sua API key"),
):
    """Salva token LivePix no config."""
    streamer = await _get_current_streamer(api_key)
    config = streamer.get("config", {})
    config["livepix_token"] = data.token
    await db.update_streamer(streamer["id"], db_path=settings.database.path, config=config)
    return {"message": "Token LivePix salvo"}


# --- Streamers públicos ---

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
        }
        live = manager.streamers.get(s["id"])
        if live:
            entry["is_live"] = True
            entry["gps"] = live.gps.model_dump()
            entry["hardware"] = live.hardware.model_dump()
            entry["network_links"] = [nl.model_dump() for nl in live.network_links]
            entry["starlink"] = live.starlink.model_dump()
            entry["health"] = live.health.model_dump()
            entry["updated_at"] = live.updated_at.isoformat()
        else:
            entry["is_live"] = False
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
    live = manager.streamers.get(streamer_id)
    if live:
        result["is_live"] = True
        result["gps"] = live.gps.model_dump()
    else:
        result["is_live"] = False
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
    streamer_id: str = Query(...),
    api_key: str = Query(...),
):
    """Push GPS via REST (fallback para quando WebSocket não está disponível)."""
    streamer_db = await db.get_streamer_by_api_key(api_key, db_path=settings.database.path)
    if not streamer_db or streamer_db["id"] != streamer_id:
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
        await manager.broadcast_streamer(streamer_id)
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
    total_registered = len(await db.list_streamers(db_path=settings.database.path))
    total_approved = len(await db.list_streamers(approved_only=True, db_path=settings.database.path))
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
async def select_camera(selection: CameraSelection, api_key: str = Query(...)):
    """Request and confirm a cut on the authenticated streamer's field session."""
    streamer = await _get_current_streamer(api_key)
    if not streamer["approved"]:
        raise HTTPException(status_code=403, detail="Streamer não aprovado")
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
