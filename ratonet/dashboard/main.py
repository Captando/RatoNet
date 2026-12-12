"""FastAPI application principal do RatoNet Dashboard."""

from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlsplit

from anyio import CancelScope

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from ratonet import __version__
from ratonet.common.logger import get_logger
from ratonet.config import settings
from ratonet.dashboard import db, ratelimit
from ratonet.dashboard.admin import MIN_ADMIN_TOKEN_LENGTH, admin_router, admin_token_configured
from ratonet.dashboard.routes import router
from ratonet.dashboard.ws_handler import close_quietly, manager

log = get_logger("dashboard")

STATIC_DIR = Path(settings.dashboard.static_dir).resolve()

_SECRET_PARAM = re.compile(r"((?:api_|pull_)?key=)[^&\s\"']+")


class _RedactKeys(logging.Filter):
    """Mascara key=, api_key= e pull_key= (o uvicorn loga a URL do handshake WebSocket)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _SECRET_PARAM.sub(r"\1***", record.msg)
        # Mascara argumento por argumento: o AccessFormatter do uvicorn desempacota record.args.
        if isinstance(record.args, tuple):
            record.args = tuple(_SECRET_PARAM.sub(r"\1***", a) if isinstance(a, str) else a
                                for a in record.args)
        return True


_redact_keys = _RedactKeys()


def install_log_filter() -> None:
    for name in ("uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).addFilter(_redact_keys)  # idempotente


install_log_filter()


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup e shutdown da aplicação."""
    install_log_filter()  # de novo, caso a config de logging tenha sido trocada depois do import
    # Inicializa banco de dados
    await db.init_db(settings.database.path)

    if not admin_token_configured():
        log.warning(
            "⚠ ADMIN_TOKEN ausente ou com menos de %d caracteres: endpoints admin retornarão 503. "
            "Gere um com: python -c \"import secrets; print(secrets.token_urlsafe(32))\"",
            MIN_ADMIN_TOKEN_LENGTH,
        )

    ws_url = settings.field.server_ws_url
    if ws_url.startswith("ws://") and not _is_loopback(urlsplit(ws_url).hostname or ""):
        log.warning("⚠ FIELD_SERVER_WS_URL usa ws:// sem TLS (%s): API key e senha SRT "
                    "trafegam em claro. Use wss:// atrás do proxy HTTPS.", ws_url)

    log.info(
        "Banco de dados: %d streamers registrados, %d aprovados",
        await db.count_streamers(db_path=settings.database.path),
        await db.count_streamers(approved_only=True, db_path=settings.database.path),
    )

    await manager.start()
    try:
        yield
    finally:
        await manager.stop()


app = FastAPI(
    title="RatoNet Dashboard",
    description="Plataforma open-source para streaming IRL de alta estabilidade",
    version=__version__,
    lifespan=lifespan,
)

# CORS — restrito em produção se DASHBOARD_CORS_ORIGINS definido, senão permite tudo
_cors_env = settings.dashboard.cors_origins
_cors_origins = [o.strip() for o in _cors_env.split(",") if o.strip()] if _cors_env else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

_NO_FRAME_PATHS = ("/admin", "/panel", "/pwa", "/static/admin", "/static/panel", "/static/pwa")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Overlays ficam de fora: o OBS os carrega direto.
    if request.url.path.startswith(_NO_FRAME_PATHS):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    # API key, .env e stream keys em claro não podem ficar no cache de disco do navegador.
    if request.url.path.startswith(("/api/me", "/api/admin")):
        response.headers["Cache-Control"] = "no-store"
    elif not request.url.path.startswith("/api"):
        # Sem nomes versionados: revalida pelo ETag (304) e não junta HTML novo com CSS/JS velhos.
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


class _GZipForaDaApi(GZipMiddleware):
    """Comprime HTML e estáticos; /api fica de fora porque /api/me leva keys (BREACH)."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api"):
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


app.add_middleware(_GZipForaDaApi, minimum_size=1024)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError) -> Response:
    # O 422 padrão ecoa o corpo; um surrogate solto ("\ud800") não codifica em UTF-8 e virava 500.
    body = json.dumps({"detail": jsonable_encoder(exc.errors())}, ensure_ascii=True)
    return Response(body, status_code=422, media_type="application/json")


# Rotas
app.include_router(router)
app.include_router(admin_router)


# --- WebSocket endpoints ---

AUTH_TIMEOUT_S = 10


async def _receive_text(ws: WebSocket) -> Optional[str]:
    """Próxima mensagem de texto; frame binário fecha com 1003 e devolve None."""
    message = await ws.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    if message.get("text") is None:
        # quietly: o servidor pode já ter fechado este socket (sessão substituída, cliente lento)
        await close_quietly(ws, 1003, "Somente mensagens de texto")
        return None
    return message["text"]


async def _receive_auth_key(ws: WebSocket) -> str:
    """Lê {"type": "auth", "key": ...} da primeira mensagem; "" se for inválida.

    Levanta TimeoutError se nada chegar em AUTH_TIMEOUT_S.
    """
    message = await asyncio.wait_for(ws.receive(), AUTH_TIMEOUT_S)
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    try:
        data = json.loads(message.get("text") or "")
        key = data.get("key") if data.get("type") == "auth" else ""
    except (ValueError, AttributeError):
        return ""
    return key if isinstance(key, str) else ""


@app.websocket("/ws/dashboard")
async def ws_dashboard(ws: WebSocket):
    """WebSocket para browsers (recebe atualizações de telemetria)."""
    try:
        if not await manager.connect_dashboard(ws):
            return
        while await _receive_text(ws) is not None:
            pass
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect_dashboard(ws)


@app.websocket("/ws/field/{streamer_id}")
async def ws_field(ws: WebSocket, streamer_id: str, key: str = Query(default=""),
                   source: Literal["field", "gps"] = "field", video: bool = False,
                   transport: Literal["srt", "srtla"] = "srt"):
    """WebSocket para field agents.

    A API key chega na primeira mensagem ({"type": "auth", "key": ...}), fora da URL;
    ?key= continua aceito como legado.
    """
    await ws.accept()  # precisa aceitar para ler a auth ou fechar com código
    try:
        key = key or await _receive_auth_key(ws)
    except WebSocketDisconnect:
        return
    except asyncio.TimeoutError:
        # Não é 4001: em 4G lento a auth atrasa, e agente e PWA tratam 4001 como definitivo.
        await ws.close(code=4008, reason="Tempo esgotado esperando a autenticação")
        return

    streamer_data = await db.get_streamer_by_api_key(key, db_path=settings.database.path) if key else None
    if not streamer_data:
        # Como no REST: só a falha é bloqueada, a key válida passa mesmo de IP compartilhado.
        ip = ratelimit.client_key(ws)
        if ratelimit.api_key_failures.blocked(ip):
            await ws.close(code=4029, reason="Muitas tentativas. Aguarde alguns minutos.")
            return
        ratelimit.api_key_failures.hit(ip)
        await ws.close(code=4001, reason="API key inválida ou ausente")
        return

    if streamer_data["id"] != streamer_id:
        await ws.close(code=4001, reason="API key não corresponde ao streamer_id")
        return

    if not streamer_data["approved"]:
        await ws.close(code=4003, reason="Streamer não aprovado. Aguarde aprovação do admin.")
        return
    # Conta aprovada automaticamente (DB_AUTO_APPROVE) tem telemetria, mas não reserva slot de
    # vídeo nem sobe FFmpeg: senão cadastros anônimos esgotariam as entradas da VPS.
    if video and not streamer_data["approved_by_admin"]:
        log.info("Vídeo negado a %s: conta ainda não confirmada pelo admin", streamer_id)
        video = False

    # Conecta
    try:
        await manager.connect_field(ws, streamer_id, streamer_data, source, video, transport)
        while (data := await _receive_text(ws)) is not None:
            await manager.handle_field_message(streamer_id, data, ws, source)
    except WebSocketDisconnect:
        pass
    finally:
        with CancelScope(shield=True):
            await manager.disconnect_field(streamer_id, ws, source)


# --- Serve frontend estático ---

@app.get("/")
async def serve_index(request: Request):
    """Serve o mapa público. WhatsApp, Facebook, X e LinkedIn só mostram a prévia com URL absoluta."""
    base = html.escape(str(request.base_url))  # vem do Host, que o cliente escolhe
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    page = page.replace('content="/static/brand/og-image.png"', f'content="{base}static/brand/og-image.png"')
    page = page.replace("</head>", f'<meta property="og:url" content="{base}">\n'
                                   f'<link rel="canonical" href="{base}">\n</head>', 1)
    return HTMLResponse(page)


@app.get("/panel")
@app.get("/panel/")
async def serve_panel():
    """Serve o painel do streamer."""
    panel_index = STATIC_DIR / "static" / "panel" / "index.html"
    if panel_index.exists():
        return FileResponse(panel_index)
    return {"error": "Panel not found"}


@app.get("/admin")
@app.get("/admin/")
async def serve_admin_panel():
    """Serve o painel de administração."""
    admin_index = STATIC_DIR / "static" / "admin" / "index.html"
    if admin_index.exists():
        return FileResponse(admin_index)
    return {"error": "Admin panel not found"}


@app.get("/pwa")
@app.get("/pwa/")
async def serve_pwa_index():
    """Serve a PWA GPS Tracker."""
    pwa_index = STATIC_DIR / "static" / "pwa" / "index.html"
    if pwa_index.exists():
        return FileResponse(pwa_index)
    return {"error": "PWA not found"}


if (STATIC_DIR / "static" / "pwa").exists():
    app.mount("/pwa", StaticFiles(directory=STATIC_DIR / "static" / "pwa", html=True), name="pwa")


if (STATIC_DIR / "static").exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR / "static"), name="static")


def main():
    """Entry point para rodar via `python -m ratonet.dashboard.main`."""
    import uvicorn

    log.info("Iniciando RatoNet Dashboard em %s:%d", settings.dashboard.host, settings.dashboard.port)
    uvicorn.run(
        "ratonet.dashboard.main:app",
        host=settings.dashboard.host,
        port=settings.dashboard.port,
        access_log=False,  # Query strings include legacy API/pull keys.
        ws_max_size=65536,  # telemetria cabe folgada; o padrão de 16 MiB vira amplificação
    )


if __name__ == "__main__":
    main()
