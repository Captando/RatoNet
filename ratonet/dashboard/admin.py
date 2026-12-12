"""Endpoints de administração — gerenciar streamers, aprovações."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Header, Request

from ratonet.common.logger import get_logger
from ratonet.config import settings
from ratonet.dashboard import db, ratelimit
from ratonet.dashboard.routes import delete_account
from ratonet.dashboard.ws_handler import manager

log = get_logger("admin")
admin_router = APIRouter(prefix="/api/admin")

MIN_ADMIN_TOKEN_LENGTH = 24
# O painel admin só usa estes campos; config (stream keys, LivePix) e pull_key ficam fora.
_ADMIN_FIELDS = ("id", "name", "email", "avatar_url", "color", "is_crown", "approved",
                 "approved_by_admin", "created_at")


def admin_token_configured() -> bool:
    return len(settings.admin.token) >= MIN_ADMIN_TOKEN_LENGTH


def _origin(request: Request) -> str:
    """IP de quem usou o token, para a trilha de auditoria."""
    return request.client.host if request.client else "?"


async def _verify_admin_token(request: Request, authorization: str = Header(default="")):
    """Verifica token de admin no header Authorization."""
    if not admin_token_configured():
        raise HTTPException(
            status_code=503,
            detail=f"Admin não configurado. Defina ADMIN_TOKEN no .env com pelo menos "
                   f"{MIN_ADMIN_TOKEN_LENGTH} caracteres",
        )
    # Aceita "Bearer <token>" ou token direto
    # Bloqueio antes de comparar: o token é escolhido pelo operador e, se o certo passasse,
    # o 200 entre os 429 revelaria o acerto sem limite de tentativas.
    ip = ratelimit.client_key(request)
    if ratelimit.admin_failures.blocked(ip):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde alguns minutos.")
    provided = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(provided.encode(), settings.admin.token.encode()):
        ratelimit.admin_failures.hit(ip)
        raise HTTPException(status_code=401, detail="Token de admin inválido")


@admin_router.get("/streamers")
async def list_all_streamers(admin: None = Depends(_verify_admin_token)):
    """Lista todos os streamers (incluindo pendentes)."""
    all_streamers = await db.list_streamers(approved_only=False, db_path=settings.database.path)

    result = []
    for s in all_streamers:
        entry = {k: s[k] for k in _ADMIN_FIELDS}
        live = manager.streamers.get(s["id"])
        entry["is_live"] = live is not None
        result.append(entry)

    return result


@admin_router.post("/streamers/{streamer_id}/approve")
async def approve_streamer(
    streamer_id: str,
    request: Request,
    admin: None = Depends(_verify_admin_token),
):
    """Aprova um streamer pendente, ou libera o vídeo de uma conta aprovada automaticamente."""
    streamer = await db.get_streamer_by_id(streamer_id, db_path=settings.database.path)
    if not streamer:
        raise HTTPException(status_code=404, detail="Streamer não encontrado")
    if streamer["approved_by_admin"]:
        return {"message": "Streamer já está aprovado", "id": streamer_id}

    await db.approve_streamer(streamer_id, db_path=settings.database.path)
    log.info("Admin aprovou %s (%s) de %s", streamer["name"], streamer_id, _origin(request))
    return {"message": "Streamer aprovado", "id": streamer_id, "name": streamer["name"]}


@admin_router.post("/streamers/{streamer_id}/crown")
async def toggle_crown(
    streamer_id: str,
    request: Request,
    admin: None = Depends(_verify_admin_token),
):
    """Marca/desmarca streamer como host (crown)."""
    streamer = await db.get_streamer_by_id(streamer_id, db_path=settings.database.path)
    if not streamer:
        raise HTTPException(status_code=404, detail="Streamer não encontrado")

    new_crown = not streamer["is_crown"]
    await db.update_streamer(streamer_id, db_path=settings.database.path, is_crown=new_crown)
    await manager.update_profile(streamer_id, is_crown=new_crown)
    log.info("Admin %s crown de %s (%s) de %s", "ativou" if new_crown else "desativou",
             streamer["name"], streamer_id, _origin(request))
    return {"message": f"Crown {'ativado' if new_crown else 'desativado'}", "is_crown": new_crown}


@admin_router.post("/streamers/{streamer_id}/rotate-key")
async def rotate_streamer_key(
    streamer_id: str,
    request: Request,
    admin: None = Depends(_verify_admin_token),
):
    """Gera nova API key para o dono recuperar a conta se a key vazou (e foi trocada por outro)."""
    streamer = await db.get_streamer_by_id(streamer_id, db_path=settings.database.path)
    if not streamer:
        raise HTTPException(status_code=404, detail="Streamer não encontrado")

    new_key = await db.rotate_key(streamer_id, "api_key", db_path=settings.database.path)
    await manager.remove_streamer(streamer_id, code=4001, reason="API key rotacionada")
    log.info("Admin rotacionou a API key de %s (%s) de %s", streamer["name"], streamer_id,
             _origin(request))
    return {"api_key": new_key}


@admin_router.delete("/streamers/{streamer_id}")
async def remove_streamer(
    streamer_id: str,
    request: Request,
    admin: None = Depends(_verify_admin_token),
):
    """Remove streamer da plataforma."""
    streamer = await db.get_streamer_by_id(streamer_id, db_path=settings.database.path)
    if not streamer:
        raise HTTPException(status_code=404, detail="Streamer não encontrado")

    await delete_account(streamer_id, code=1008, reason="Removido pelo admin")
    log.info("Admin removeu %s (%s) de %s", streamer["name"], streamer_id, _origin(request))
    return {"message": "Streamer removido", "name": streamer["name"]}


@admin_router.get("/stats")
async def get_admin_stats(admin: None = Depends(_verify_admin_token)):
    """Retorna estatísticas detalhadas do sistema."""
    all_streamers = await db.list_streamers(approved_only=False, db_path=settings.database.path)
    approved = [s for s in all_streamers if s["approved"]]

    online_list = []
    for sid, streamer in manager.streamers.items():
        online_list.append({
            "id": sid,
            "name": streamer.name,
            "health_score": streamer.health.score,
            "health_state": streamer.health.state.value,
        })

    return {
        "registered": len(all_streamers),
        "approved": len(approved),
        "online": len(manager.streamers),
        "dashboards": len(manager.dashboard_clients),
        "field_agents": len(manager.field_agents),
        "online_streamers": online_list,
    }
