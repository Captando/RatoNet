import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from ratonet.common.protocol import MessageType, ProtocolMessage
from ratonet.config import settings
from ratonet.dashboard import db, ws_handler
from ratonet.dashboard.main import app
from ratonet.dashboard.ws_handler import manager
from ratonet.field.capture import CameraMixer
from ratonet.field.main import FieldAgent


def test_real_websocket_gps_and_hardware_coexist(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.database, 'path', str(tmp_path / 'ws.db'))
    monkeypatch.setattr(manager, '_update_location', AsyncMock())
    with TestClient(app) as client:
        response = client.post('/api/register', json={'name': 'Socket', 'email': 'socket@example.com'})
        s = response.json()
        asyncio.run(db.approve_streamer(s['id'], db_path=settings.database.path))
        url = f"/ws/field/{s['id']}"
        with client.websocket_connect('/ws/dashboard') as dashboard:
            assert dashboard.receive_json()['type'] == 'full_sync'
            with client.websocket_connect(url) as field:
                field.send_json({'type': 'auth', 'key': s['api_key']})
                assert field.receive_json()['type'] == 'session_ready'
                dashboard.receive_json()
                # ?key= continua aceito como legado (agentes antigos)
                with client.websocket_connect(f"{url}?key={s['api_key']}&source=gps") as gps:
                    assert gps.receive_json()['data']['video'] is None
                    dashboard.receive_json()
                    field.send_json({'type': 'hardware', 'streamer_id': s['id'], 'data': {'cpu_percent': 42}})
                    update = dashboard.receive_json()['data']['streamer']
                    assert update['hardware']['cpu_percent'] == 42
                    assert update['health']['state'] == 'unknown'
                    gps.close()
                    dashboard.receive_json()
                field.send_json({'type': 'hardware', 'streamer_id': s['id'], 'data': {'cpu_percent': 43}})
                assert dashboard.receive_json()['data']['streamer']['hardware']['cpu_percent'] == 43
                field.close()
                assert dashboard.receive_json()['type'] == 'streamer_offline'


def test_camera_cut_acknowledged_by_own_field_session(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.database, "path", str(tmp_path / "camera.db"))
    monkeypatch.setattr(settings.database, "auto_approve", True)
    mixer = CameraMixer([{"id": "front", "device": "/dev/video0"},
                         {"id": "side", "device": "/dev/video1"}], "16x16", 10)
    agent = FieldAgent("test", "ws://localhost/ws/field", enable_video=True)
    agent._encoder = SimpleNamespace(mixer=mixer, is_running=True)

    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
        streamers = [client.post("/api/register", json={
            "name": name, "email": f"{name}@example.com"}).json() for name in ("alice", "bob")]
        alice, bob = streamers

        def cut(streamer, camera_id):
            return client.post("/api/me/camera", headers={"Authorization": f"Bearer {streamer['api_key']}"},
                               json={"camera_id": camera_id})

        def connect(streamer, query=""):
            return client.websocket_connect(f"/ws/field/{streamer['id']}{query}")

        def reply(ws, streamer, command, status, active=None):
            ws.send_json(ProtocolMessage.create(MessageType.CAMERA_RESULT, streamer["id"], {
                "request_id": command["data"]["request_id"], "status": status,
                "active_camera": active}).model_dump(mode="json"))

        assert client.post("/api/me/camera", json={"camera_id": "side"}).status_code == 401
        assert cut({"api_key": "invalid"}, "side").status_code == 401
        assert cut({"api_key": alice["pull_key"]}, "side").status_code == 401
        # Aprovada automaticamente: sem vídeo, e sem corte, até o admin confirmar.
        assert cut(alice, "side").status_code == 403
        for streamer in streamers:
            asyncio.run(db.approve_streamer(streamer["id"], db_path=settings.database.path))
        assert cut(alice, "side").status_code == 409
        forbidden_target = client.post("/api/me/camera", headers={"Authorization": f"Bearer {alice['api_key']}"},
                                       json={"camera_id": "side", "streamer_id": bob["id"]})
        assert forbidden_target.status_code == 422
        with connect(alice, "?source=gps") as gps, connect(alice) as field, connect(bob) as other, \
                client.websocket_connect("/ws/dashboard") as dashboard:
            for ws, owner in ((gps, alice), (field, alice), (other, bob)):
                ws.send_json({"type": "auth", "key": owner["api_key"]})
                assert ws.receive_json()["type"] == "session_ready"

            request = pool.submit(cut, alice, "side")
            command = field.receive_json()
            assert command["type"] == "select_camera"
            assert command["data"]["camera_id"] == "side"
            reply(other, bob, command, "selected")
            reply(gps, alice, command, "selected")
            reply(dashboard, alice, command, "selected")  # o dashboard público ignora o que recebe
            # A command to Bob proves it is routed independently while Alice waits.
            other_request = pool.submit(cut, bob, "side")
            other_command = other.receive_json()
            assert other_command["data"]["request_id"] != command["data"]["request_id"]
            reply(other, bob, other_command, "inactive")
            assert other_request.result(timeout=6).status_code == 409
            assert not request.done()
            reply(field, alice, command, *agent._select_camera("side"))
            rejected = request.result(timeout=6)
            assert rejected.status_code == 409
            assert rejected.json()["detail"]["status"] == "unavailable"
            assert rejected.json()["detail"]["active_camera"] == "front"
            assert mixer.active == "front"

            request = pool.submit(cut, alice, "missing")
            command = field.receive_json()
            reply(field, alice, command, *agent._select_camera("missing"))
            unknown = request.result(timeout=6)
            assert unknown.status_code == 404
            assert unknown.json()["detail"]["active_camera"] == "front"
            assert mixer.active == "front"

            mixer.frames["side"] = (mixer.black, time.monotonic())
            request = pool.submit(cut, alice, "side")
            command = field.receive_json()
            reply(field, alice, command, *agent._select_camera("side"))
            selected = request.result(timeout=6)
            assert selected.status_code == 200
            assert selected.json() == {"status": "selected", "camera_id": "side"}
            assert mixer.active == "side"

            request = pool.submit(cut, alice, "front")
            assert field.receive_json()["data"]["camera_id"] == "front"
            field.close()
            assert request.result(timeout=3).status_code == 409

            monkeypatch.setattr(ws_handler, "CAMERA_COMMAND_TIMEOUT", .2)
            assert cut(bob, "side").status_code == 504
            assert not manager._camera_requests


async def test_field_agent_receives_cut_and_reports_active_camera():
    agent = FieldAgent("streamer", "ws://localhost/ws/field", enable_video=True)
    mixer = CameraMixer([{"id": "front", "device": "/dev/video0"}], "16x16", 10)
    agent._encoder = SimpleNamespace(mixer=mixer, is_running=True)
    agent._running = True
    ws = AsyncMock()
    ws.recv.return_value = '{"type":"select_camera","data":{"camera_id":"missing","request_id":"check"}}'
    agent._ws = ws

    async def finish(_):
        agent._running = False

    ws.send.side_effect = finish
    await asyncio.wait_for(agent._receive_loop(), 1)
    cameras, response = [ProtocolMessage.model_validate_json(c.args[0]) for c in ws.send.call_args_list]
    # A lista chega antes da confirmação: quando o POST volta, o servidor já sabe a câmera no ar.
    assert (cameras.type, cameras.data) == (MessageType.CAMERAS, {"ids": ["front"], "active": "front"})
    assert response.type == MessageType.CAMERA_RESULT
    assert response.streamer_id == "streamer"
    assert response.data == {"request_id": "check", "status": "unknown", "active_camera": "front"}
    for invalid in (["front"], "", "x" * 129, None):
        assert agent._select_camera(invalid) == ("unknown", "front")


async def test_field_agent_reports_cameras_only_on_change():
    agent = FieldAgent("streamer", "ws://localhost/ws/field", enable_video=True)
    agent._ws = ws = AsyncMock()
    await agent._send_cameras()  # sem mixer: nada a contar (e servidor antigo não recebe tipo novo)
    assert not ws.send.called
    mixer = CameraMixer([{"id": "front", "device": "/dev/video0"},
                         {"id": "side", "device": "/dev/video1"}], "16x16", 10)
    agent._encoder = SimpleNamespace(mixer=mixer, is_running=True)
    await agent._send_cameras()
    await agent._send_cameras()
    mixer.active = "side"  # corte automático para a reserva
    await agent._send_cameras()
    agent._encoder = None
    await agent._send_cameras()
    assert [ProtocolMessage.model_validate_json(c.args[0]).data for c in ws.send.call_args_list] == [
        {"ids": ["front", "side"], "active": "front"}, {"ids": ["front", "side"], "active": "side"},
        {"ids": [], "active": ""}]


def test_reported_cameras_reach_only_the_owner(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.database, "path", str(tmp_path / "cameras.db"))
    monkeypatch.setattr(manager, "_update_location", AsyncMock())
    with TestClient(app) as client:
        s = client.post("/api/register", json={"name": "Cams", "email": "cams@example.com"}).json()
        asyncio.run(db.approve_streamer(s["id"], db_path=settings.database.path))

        def mine():
            return client.get("/api/me", headers={"Authorization": f"Bearer {s['api_key']}"}).json()["cameras"]

        assert mine() is None
        with client.websocket_connect("/ws/dashboard") as dashboard:
            assert dashboard.receive_json()["type"] == "full_sync"
            with client.websocket_connect(f"/ws/field/{s['id']}") as field:
                field.send_json({"type": "auth", "key": s["api_key"]})
                assert field.receive_json()["type"] == "session_ready"
                dashboard.receive_json()

                def report(ids, active):
                    field.send_json({"type": "cameras", "streamer_id": s["id"], "data": {"ids": ids, "active": active}})
                    # a telemetria seguinte chega ao mapa público: prova que a lista já foi processada
                    field.send_json({"type": "hardware", "streamer_id": s["id"], "data": {"cpu_percent": 1}})
                    return dashboard.receive_json()

                public = report(["front", "side-secret"], "side-secret")
                assert "side-secret" not in str(public)
                state = {"ids": ["front", "side-secret"], "active": "side-secret"}
                assert mine() == state
                for ids, active in ((["a"], "b"), (["a"] * 17, "a"), ([1], 1), ("front", "f"), (["x" * 129], "x" * 129)):
                    report(ids, active)
                    assert mine() == state
                report([], "")
                assert mine() is None
                report(["front", "side"], "front")
                assert mine() == {"ids": ["front", "side"], "active": "front"}
            assert dashboard.receive_json()["type"] == "streamer_offline"
        assert mine() is None
        assert not manager._cameras
