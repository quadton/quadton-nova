from __future__ import annotations

from pathlib import Path

from httpx import ASGITransport, AsyncClient

from nova.providers.base import Delta
from tests.helpers import install_fake_provider


async def test_health_and_catalogue(client) -> None:
    health = await client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["tools"] > 20
    assert payload["agents"] == 10

    tools = await client.get("/api/tools")
    assert any(tool["name"] == "fs_write" for tool in tools.json())
    agents = await client.get("/api/agents")
    assert {a["name"] for a in agents.json()} >= {"assistant", "coding", "reviewer"}


async def test_chat_endpoint(client, services) -> None:
    install_fake_provider(services, [[Delta(text="API answer")]])
    response = await client.post("/api/chat", json={"message": "Hello"})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["status"] == "completed"
    assert "API answer" in task["content"]
    listed = await client.get("/api/tasks")
    assert listed.json()


async def test_chat_stream_endpoint(client, services) -> None:
    install_fake_provider(services, [[Delta(text="streamed "), Delta(text="answer")]])
    async with client.stream("POST", "/api/chat/stream", json={"message": "Hi"}) as response:
        assert response.status_code == 200
        body = ""
        async for chunk in response.aiter_text():
            body += chunk
    assert "assistant.delta" in body
    assert "task.finished" in body
    assert "streamed" in body


async def test_conversation_crud(client) -> None:
    created = await client.post("/api/conversations", json={"title": "Notes"})
    conversation_id = created.json()["id"]
    fetched = await client.get(f"/api/conversations/{conversation_id}")
    assert fetched.status_code == 200
    renamed = await client.patch(f"/api/conversations/{conversation_id}", json={"title": "Renamed"})
    assert renamed.json()["title"] == "Renamed"
    deleted = await client.delete(f"/api/conversations/{conversation_id}")
    assert deleted.json()["deleted"] == conversation_id
    missing = await client.get(f"/api/conversations/{conversation_id}")
    assert missing.status_code == 404


async def test_memory_endpoints(client) -> None:
    saved = await client.post("/api/memory", json={"content": "User likes tea", "kind": "preference"})
    assert saved.status_code == 200
    memory_id = saved.json()["id"]
    listed = await client.get("/api/memory")
    assert any(row["id"] == memory_id for row in listed.json())
    search = await client.get("/api/memory/search", params={"q": "tea"})
    assert search.status_code == 200
    deleted = await client.delete(f"/api/memory/{memory_id}")
    assert deleted.status_code == 200


async def test_files_endpoints(client, tmp_path: Path) -> None:
    folder = tmp_path / "inbox"
    folder.mkdir()
    (folder / "a.txt").write_text("hello")
    listing = await client.get("/api/files", params={"path": str(folder)})
    assert listing.status_code == 200
    assert listing.json()["entries"][0]["name"] == "a.txt"
    preview = await client.post("/api/files/organize/preview", json={"directory": str(folder)})
    assert preview.json()["plan"]
    outside = await client.get("/api/files", params={"path": "/etc"})
    assert outside.status_code == 403


async def test_workflow_endpoints(client) -> None:
    created = await client.post(
        "/api/workflows",
        json={
            "name": "Notify",
            "definition": {
                "nodes": [
                    {"id": "s", "type": "trigger.manual"},
                    {"id": "n", "type": "action.notify", "config": {"message": "hello"}},
                ],
                "edges": [{"source": "s", "target": "n"}],
            },
        },
    )
    assert created.status_code == 200, created.text
    workflow = created.json()
    run = await client.post(f"/api/workflows/{workflow['id']}/run")
    assert run.status_code == 200
    assert run.json()["status"] == "succeeded"
    runs = await client.get(f"/api/workflows/{workflow['id']}/runs")
    assert runs.json()
    catalogue = await client.get("/api/workflows/catalogue")
    assert catalogue.status_code == 200
    exported = await client.get(f"/api/workflows/{workflow['id']}/export")
    assert exported.status_code == 200
    assert "Notify" in exported.text
    deleted = await client.delete(f"/api/workflows/{workflow['id']}")
    assert deleted.status_code == 200


async def test_invalid_workflow_returns_error(client) -> None:
    response = await client.post("/api/workflows", json={"name": "Bad", "definition": {"nodes": [], "edges": []}})
    assert response.status_code in (400, 422)
    body = response.json()
    assert "error" in body or "detail" in body


async def test_settings_and_system_endpoints(client) -> None:
    settings = await client.get("/api/settings")
    assert settings.status_code == 200
    assert settings.json()["permission_mode"] in ("strict", "balanced", "trusted")
    updated = await client.put(
        "/api/settings", json={"permission_mode": "strict", "ui": {"theme": "nova"}}
    )
    assert updated.json()["permission_mode"] == "strict"
    assert updated.json()["ui"]["theme"] == "nova"
    system = await client.get("/api/system")
    assert "cpu" in system.json()
    processes = await client.get("/api/system/processes", params={"limit": 3})
    assert len(processes.json()) <= 3
    capabilities = await client.get("/api/system/capabilities")
    assert "automation" in capabilities.json()


async def test_approval_endpoints(client, services) -> None:
    pending: list[str] = []

    async def on_request(event) -> None:
        pending.append(event.data["approval"]["id"])

    services.bus.subscribe("approval.requested", on_request)
    request, future = await services.approvals.request("fs_write", {"path": "/tmp/x"}, "test")
    listed = await client.get("/api/approvals")
    assert any(item["id"] == request.id for item in listed.json())
    resolved = await client.post(f"/api/approvals/{request.id}", json={"approved": True})
    assert resolved.status_code == 200
    assert await future is True


async def test_emergency_stop(client, services) -> None:
    response = await client.post("/api/emergency-stop")
    assert response.status_code == 200
    assert "tasks_stopped" in response.json()


async def test_provider_endpoints(client, services) -> None:
    options = await client.get("/api/providers")
    assert options.status_code == 200
    assert "providers" in options.json()
    health = await client.post("/api/providers/health")
    assert health.status_code == 200


async def test_remote_requires_token(services) -> None:
    from nova.api.app import create_app

    services.settings.remote_enabled = True
    services.settings.remote_token = "s3cret-token"
    app = create_app(services=services)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://remote") as remote:
        denied = await remote.get("/api/tasks")
        assert denied.status_code == 401
        allowed = await remote.get(
            "/api/tasks", headers={"Authorization": "Bearer s3cret-token"}
        )
        assert allowed.status_code == 200
        wrong = await remote.get("/api/tasks", headers={"Authorization": "Bearer nope"})
        assert wrong.status_code == 401


async def test_stream_rejects_empty_message(client) -> None:
    response = await client.post("/api/chat", json={"message": ""})
    assert response.status_code == 422
