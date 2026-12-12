"""Testes para o banco de dados."""

import os
import tempfile

import pytest

from ratonet.dashboard.db import (
    approve_streamer,
    create_streamer,
    delete_streamer,
    get_streamer_by_api_key,
    get_streamer_by_email,
    get_streamer_by_id,
    get_streamer_by_pull_key,
    init_db,
    list_streamers,
    update_streamer,
)


@pytest.fixture
async def db_path():
    """Cria banco temporário para testes."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    await init_db(path)
    yield path
    os.unlink(path)


@pytest.mark.asyncio
async def test_init_db(db_path):
    """Banco inicializa sem erro."""
    assert os.path.exists(db_path)


@pytest.mark.asyncio
async def test_create_and_get_streamer(db_path):
    """Cria streamer e busca por ID."""
    result = await create_streamer(
        name="Test", email="test@test.com", db_path=db_path,
    )
    assert result["name"] == "Test"
    assert result["api_key"].startswith("rn_")
    assert result["pull_key"].startswith("pk_")

    streamer = await get_streamer_by_id(result["id"], db_path=db_path)
    assert streamer is not None
    assert streamer["name"] == "Test"


@pytest.mark.asyncio
async def test_get_by_api_key(db_path):
    """Busca streamer por API key."""
    result = await create_streamer(
        name="KeyTest", email="key@test.com", db_path=db_path,
    )
    found = await get_streamer_by_api_key(result["api_key"], db_path=db_path)
    assert found is not None
    assert found["id"] == result["id"]


@pytest.mark.asyncio
async def test_get_by_pull_key(db_path):
    """Busca streamer por pull key."""
    result = await create_streamer(
        name="PullTest", email="pull@test.com", db_path=db_path,
    )
    found = await get_streamer_by_pull_key(result["pull_key"], db_path=db_path)
    assert found is not None
    assert found["id"] == result["id"]


@pytest.mark.asyncio
async def test_get_by_email(db_path):
    """Busca streamer por email."""
    await create_streamer(name="EmailTest", email="find@test.com", db_path=db_path)
    found = await get_streamer_by_email("find@test.com", db_path=db_path)
    assert found is not None
    assert found["name"] == "EmailTest"


@pytest.mark.asyncio
async def test_list_streamers(db_path):
    """Lista streamers com filtro de aprovação."""
    await create_streamer(name="A", email="a@test.com", db_path=db_path)
    await create_streamer(
        name="B", email="b@test.com", auto_approve=True, db_path=db_path,
    )

    all_streamers = await list_streamers(db_path=db_path)
    assert len(all_streamers) == 2

    approved = await list_streamers(approved_only=True, db_path=db_path)
    assert len(approved) == 1
    assert approved[0]["name"] == "B"


@pytest.mark.asyncio
async def test_update_streamer(db_path):
    """Atualiza campos do streamer."""
    result = await create_streamer(
        name="Update", email="update@test.com", db_path=db_path,
    )
    success = await update_streamer(
        result["id"], db_path=db_path, name="Updated Name", color="#00ff00",
    )
    assert success is True

    updated = await get_streamer_by_id(result["id"], db_path=db_path)
    assert updated["name"] == "Updated Name"
    assert updated["color"] == "#00ff00"


@pytest.mark.asyncio
async def test_approve_streamer(db_path):
    """Aprova streamer."""
    result = await create_streamer(
        name="Approve", email="approve@test.com", db_path=db_path,
    )
    assert result["approved"] is False

    await approve_streamer(result["id"], db_path=db_path)
    streamer = await get_streamer_by_id(result["id"], db_path=db_path)
    assert streamer["approved"] is True
    assert streamer["approved_by_admin"] is True  # aprovação manual libera o vídeo


@pytest.mark.asyncio
async def test_delete_streamer(db_path):
    """Remove streamer."""
    result = await create_streamer(
        name="Delete", email="delete@test.com", db_path=db_path,
    )
    deleted = await delete_streamer(result["id"], db_path=db_path)
    assert deleted is True

    found = await get_streamer_by_id(result["id"], db_path=db_path)
    assert found is None


@pytest.mark.asyncio
async def test_db_file_is_private(db_path):
    """O arquivo guarda chaves em claro: só o dono lê."""
    assert os.stat(db_path).st_mode & 0o777 == 0o600


@pytest.mark.asyncio
async def test_email_lookup_ignores_case(db_path):
    await create_streamer(name="Old", email="Legacy@Test.com", db_path=db_path)
    assert await get_streamer_by_email("legacy@test.com", db_path=db_path) is not None


@pytest.mark.asyncio
async def test_old_database_gets_missing_columns(tmp_path):
    """Banco da primeira versão: colunas novas entram no fim e a leitura é por nome."""
    import aiosqlite
    path = str(tmp_path / "old.db")
    async with aiosqlite.connect(path) as conn:
        await conn.execute("""CREATE TABLE streamers (id TEXT PRIMARY KEY, name TEXT NOT NULL,
            email TEXT UNIQUE, avatar_url TEXT DEFAULT '', color TEXT DEFAULT '#ff6600',
            is_crown INTEGER DEFAULT 0, socials TEXT DEFAULT '[]', api_key TEXT UNIQUE NOT NULL,
            config TEXT DEFAULT '{}', approved INTEGER DEFAULT 0, created_at TEXT NOT NULL)""")
        await conn.execute("INSERT INTO streamers (id, name, email, api_key, config, approved, created_at) "
                           "VALUES ('old', 'Antigo', 'old@test.com', 'rn_old', '{\"a\": 1}', 1, 'ontem')")
        await conn.commit()
    await init_db(path)
    await init_db(path)  # idempotente
    old = await get_streamer_by_api_key("rn_old", db_path=path)
    assert old["config"] == {"a": 1} and old["created_at"] == "ontem"
    assert old["approved"] is True and old["approved_by_admin"] is True  # já transmitia: mantém o vídeo
    assert old["pull_key"].startswith("pk_")
    new = await create_streamer(name="Novo", email="novo@test.com", auto_approve=True, db_path=path)
    assert (await get_streamer_by_id(new["id"], db_path=path))["approved_by_admin"] is False
    async with aiosqlite.connect(path) as conn:
        assert (await (await conn.execute("PRAGMA journal_mode")).fetchone())[0] == "wal"


@pytest.mark.asyncio
async def test_name_taken_ignores_case_and_self(db_path):
    from ratonet.dashboard.db import name_taken
    s = await create_streamer(name="Conceição", email="c@test.com", db_path=db_path)
    assert await name_taken(" CONCEIÇÃO ", db_path=db_path)
    assert not await name_taken("conceição", exclude_id=s["id"], db_path=db_path)
    assert not await name_taken("Outro", db_path=db_path)


@pytest.mark.asyncio
async def test_count_and_rotate(db_path):
    from ratonet.dashboard.db import count_streamers, rotate_key
    s = await create_streamer(name="Rot", email="rot@test.com", auto_approve=True, db_path=db_path)
    await create_streamer(name="Pend", email="pend@test.com", db_path=db_path)
    assert await count_streamers(db_path=db_path) == 2
    assert await count_streamers(approved_only=True, db_path=db_path) == 1
    new_key = await rotate_key(s["id"], "api_key", db_path=db_path)
    assert await get_streamer_by_api_key(s["api_key"], db_path=db_path) is None
    assert (await get_streamer_by_api_key(new_key, db_path=db_path))["id"] == s["id"]
