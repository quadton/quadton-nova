"""Shared fixtures. Tests never call a live AI provider or the real desktop."""

from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from nova.core.config import Settings
from nova.core.services import Services, build_services
from tests.helpers import FakeBackend, install_fake_provider


@pytest_asyncio.fixture
async def services(tmp_path: Path) -> Services:
    settings = Settings(
        data_dir=tmp_path / "data",
        db_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        allowed_roots=str(tmp_path),
        permission_mode="trusted",
        approval_timeout=3.0,
        default_model="fake/model",
        env="test",
    )
    settings.config_file = tmp_path / "missing.json"
    backend = FakeBackend()
    built = await build_services(settings, automation_backend=backend)
    install_fake_provider(built)
    built.fake_backend = backend  # type: ignore[attr-defined]
    yield built
    await built.close()


@pytest_asyncio.fixture
async def balanced_services(services: Services) -> Services:
    services.policy.mode = "balanced"
    services.settings.permission_mode = "balanced"
    return services


@pytest_asyncio.fixture
async def client(services: Services) -> AsyncClient:
    from nova.api.app import create_app

    app = create_app(services=services)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
