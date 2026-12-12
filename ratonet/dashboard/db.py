"""Banco de dados SQLite async para persistência de streamers e expedições."""

from __future__ import annotations

import json
import os
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional

import aiosqlite

from ratonet.common.logger import get_logger

log = get_logger("db")

DB_PATH = "ratonet.db"

# Colunas que surgiram depois da primeira versão: init_db as cria em bancos antigos.
_ADDED_COLUMNS = {
    "pull_key": "TEXT",
    "approved_by_admin": "INTEGER DEFAULT 0",  # só aprovação manual libera vídeo
}


@asynccontextmanager
async def _connect(db_path: str) -> AsyncIterator[aiosqlite.Connection]:
    """Linhas lidas por nome de coluna; timeout vira o busy_timeout (5 s) do SQLite."""
    async with aiosqlite.connect(db_path, timeout=5) as db:
        db.row_factory = aiosqlite.Row
        yield db


async def init_db(db_path: str = DB_PATH) -> None:
    """Cria tabelas se não existirem e completa colunas de bancos antigos."""
    async with _connect(db_path) as db:
        # WAL fica gravado no arquivo: leituras não esperam escrita, em todas as conexões.
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS streamers (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                email       TEXT UNIQUE,
                avatar_url  TEXT DEFAULT '',
                color       TEXT DEFAULT '#ff6600',
                is_crown    INTEGER DEFAULT 0,
                socials     TEXT DEFAULT '[]',
                api_key     TEXT UNIQUE NOT NULL,
                pull_key    TEXT UNIQUE,
                config      TEXT DEFAULT '{}',
                approved    INTEGER DEFAULT 0,
                created_at  TEXT NOT NULL,
                approved_by_admin INTEGER DEFAULT 0
            );
        """)
        cursor = await db.execute("PRAGMA table_info(streamers)")
        existing = {row["name"] for row in await cursor.fetchall()}
        for column, ddl in _ADDED_COLUMNS.items():
            if column not in existing:
                await db.execute(f"ALTER TABLE streamers ADD COLUMN {column} {ddl}")
        if "approved_by_admin" not in existing:
            # Banco anterior a esta coluna: não dá para saber quem foi aprovado automaticamente,
            # e tirar o vídeo de quem já transmite quebraria a atualização.
            await db.execute("UPDATE streamers SET approved_by_admin = approved")

        # Migration: gera pull_key para streamers existentes que não têm
        await db.execute("""
            UPDATE streamers SET pull_key = 'pk_' || lower(hex(randomblob(16)))
            WHERE pull_key IS NULL
        """)
        await db.commit()
    # O arquivo guarda api_keys, pull_keys e stream keys em claro: só o dono do processo lê.
    # O -wal e o -shm herdam o modo do banco, mas podem já existir de antes.
    if db_path != ":memory:":
        for path in (db_path, db_path + "-wal", db_path + "-shm"):
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    log.info("Banco de dados inicializado: %s", db_path)


def _generate_api_key() -> str:
    """Gera uma API key segura."""
    return f"rn_{secrets.token_urlsafe(32)}"


def _generate_pull_key() -> str:
    """Gera uma pull key (read-only, para overlays)."""
    return f"pk_{secrets.token_urlsafe(24)}"


def _row_to_dict(row: aiosqlite.Row) -> Dict[str, Any]:
    """Converte row do SQLite para dict (por nome: ordem das colunas não importa)."""
    d = dict(row)
    # Converte campos JSON
    if "socials" in d and isinstance(d["socials"], str):
        try:
            d["socials"] = json.loads(d["socials"])
        except (json.JSONDecodeError, TypeError):
            d["socials"] = []
    if "config" in d and isinstance(d["config"], str):
        try:
            d["config"] = json.loads(d["config"])
        except (json.JSONDecodeError, TypeError):
            d["config"] = {}
    # Converte booleans
    for key in ("is_crown", "approved", "approved_by_admin"):
        if key in d:
            d[key] = bool(d[key])
    return d


# --- Streamers CRUD ---

async def create_streamer(
    name: str,
    email: str,
    avatar_url: str = "",
    color: str = "#ff6600",
    socials: Optional[List[str]] = None,
    auto_approve: bool = False,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    """Registra novo streamer. Retorna dados incluindo api_key."""
    streamer_id = str(uuid.uuid4())
    api_key = _generate_api_key()
    pull_key = _generate_pull_key()
    now = datetime.now(timezone.utc).isoformat()

    async with _connect(db_path) as db:
        await db.execute(
            """INSERT INTO streamers (id, name, email, avatar_url, color, socials, api_key, pull_key, approved, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                streamer_id, name, email, avatar_url, color,
                json.dumps(socials or []), api_key, pull_key,
                1 if auto_approve else 0, now,
            ),
        )
        await db.commit()

    log.info("Streamer criado: %s (%s) — approved=%s", name, streamer_id, auto_approve)
    return {
        "id": streamer_id,
        "name": name,
        "email": email,
        "avatar_url": avatar_url,
        "color": color,
        "socials": socials or [],
        "api_key": api_key,
        "pull_key": pull_key,
        "approved": auto_approve,
        "approved_by_admin": False,
        "created_at": now,
    }


async def get_streamer_by_id(
    streamer_id: str, db_path: str = DB_PATH
) -> Optional[Dict[str, Any]]:
    """Busca streamer por ID."""
    async with _connect(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM streamers WHERE id = ?", (streamer_id,)
        )
        row = await cursor.fetchone()
        if row:
            return _row_to_dict(row)
    return None


async def get_streamer_by_api_key(
    api_key: str, db_path: str = DB_PATH
) -> Optional[Dict[str, Any]]:
    """Busca streamer por API key."""
    async with _connect(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM streamers WHERE api_key = ?", (api_key,)
        )
        row = await cursor.fetchone()
        if row:
            return _row_to_dict(row)
    return None


async def get_streamer_by_pull_key(
    pull_key: str, db_path: str = DB_PATH
) -> Optional[Dict[str, Any]]:
    """Busca streamer por pull key (read-only, para overlays)."""
    async with _connect(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM streamers WHERE pull_key = ?", (pull_key,)
        )
        row = await cursor.fetchone()
        if row:
            return _row_to_dict(row)
    return None


async def get_streamer_by_email(
    email: str, db_path: str = DB_PATH
) -> Optional[Dict[str, Any]]:
    """Busca streamer por email."""
    async with _connect(db_path) as db:
        cursor = await db.execute(
            "SELECT * FROM streamers WHERE lower(email) = lower(?)", (email,)
        )
        row = await cursor.fetchone()
        if row:
            return _row_to_dict(row)
    return None


async def list_streamers(
    approved_only: bool = False, db_path: str = DB_PATH
) -> List[Dict[str, Any]]:
    """Lista streamers. Se approved_only=True, retorna apenas aprovados."""
    async with _connect(db_path) as db:
        if approved_only:
            cursor = await db.execute(
                "SELECT * FROM streamers WHERE approved = 1 ORDER BY created_at"
            )
        else:
            cursor = await db.execute("SELECT * FROM streamers ORDER BY created_at")
        rows = await cursor.fetchall()
        return [_row_to_dict(row) for row in rows]


async def count_streamers(approved_only: bool = False, db_path: str = DB_PATH) -> int:
    """Conta streamers sem carregar as linhas."""
    query = "SELECT COUNT(*) FROM streamers" + (" WHERE approved = 1" if approved_only else "")
    async with _connect(db_path) as db:
        cursor = await db.execute(query)
        return (await cursor.fetchone())[0]


async def rotate_key(streamer_id: str, column: str, db_path: str = DB_PATH) -> str:
    """Gera nova api_key ou pull_key; a anterior deixa de valer na hora."""
    new_key = {"api_key": _generate_api_key, "pull_key": _generate_pull_key}[column]()
    async with _connect(db_path) as db:
        await db.execute(f"UPDATE streamers SET {column} = ? WHERE id = ?", (new_key, streamer_id))
        await db.commit()
    return new_key


async def update_streamer(
    streamer_id: str,
    db_path: str = DB_PATH,
    **kwargs: Any,
) -> bool:
    """Atualiza campos do streamer."""
    allowed = {"name", "avatar_url", "color", "socials", "is_crown", "config", "approved",
               "approved_by_admin", "email"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}

    if not updates:
        return False

    # Serializa campos JSON
    if "socials" in updates and isinstance(updates["socials"], list):
        updates["socials"] = json.dumps(updates["socials"])
    if "config" in updates and isinstance(updates["config"], dict):
        updates["config"] = json.dumps(updates["config"])
    for key in ("is_crown", "approved", "approved_by_admin"):
        if key in updates:
            updates[key] = 1 if updates[key] else 0

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [streamer_id]

    async with _connect(db_path) as db:
        await db.execute(
            f"UPDATE streamers SET {set_clause} WHERE id = ?", values
        )
        await db.commit()

    return True


async def delete_streamer(
    streamer_id: str, db_path: str = DB_PATH
) -> bool:
    """Remove streamer."""
    async with _connect(db_path) as db:
        cursor = await db.execute(
            "DELETE FROM streamers WHERE id = ?", (streamer_id,)
        )
        await db.commit()
        return cursor.rowcount > 0


async def approve_streamer(
    streamer_id: str, db_path: str = DB_PATH
) -> bool:
    """Aprovação manual do admin: libera também o vídeo."""
    return await update_streamer(streamer_id, db_path=db_path, approved=True, approved_by_admin=True)


async def name_taken(name: str, exclude_id: str = "", db_path: str = DB_PATH) -> bool:
    """Nome já usado por outro streamer, sem diferenciar maiúsculas (acentuadas também)."""
    # shortcut: varre os nomes em Python (lower() do SQLite só cobre ASCII); serve para
    # centenas de streamers, trocar por coluna normalizada com UNIQUE se crescer muito.
    wanted = name.strip().casefold()
    async with _connect(db_path) as db:
        cursor = await db.execute("SELECT name FROM streamers WHERE id != ?", (exclude_id,))
        return any(row["name"].strip().casefold() == wanted for row in await cursor.fetchall())
