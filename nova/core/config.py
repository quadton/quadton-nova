"""Configuration: environment first, JSON file second, safe defaults last."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentConfig(BaseModel):
    model: str | None = None
    max_steps: int = 8
    enabled: bool = True
    system_prompt: str | None = None


class ProviderSettings(BaseModel):
    id: str
    kind: str
    base_url: str | None = None
    api_key_env: str | None = None
    models: list[str] = Field(default_factory=list)
    enabled: bool = True


class VoiceConfig(BaseModel):
    enabled: bool = False
    stt_provider: str = "none"
    tts_provider: str = "none"
    wake_word: str = ""
    language: str = "en"


class NotificationConfig(BaseModel):
    desktop: bool = True
    sound: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NOVA_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    env: str = "development"
    data_dir: Path = Path("./data")
    db_url: str | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    log_level: str = "INFO"

    config_file: Path = Path("config/nova.example.json")

    allowed_roots: str = ""
    permission_mode: str = "balanced"
    approval_timeout: float = 600.0
    tool_timeout: float = 120.0
    max_tool_output: int = 20_000

    remote_enabled: bool = False
    remote_token: str | None = None
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    default_model: str = "openai/gpt-4o-mini"
    request_timeout: float = 120.0
    max_agent_steps: int = 12

    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    notifications: NotificationConfig = Field(default_factory=NotificationConfig)
    agents: dict[str, AgentConfig] = Field(default_factory=dict)
    providers: list[ProviderSettings] = Field(default_factory=list)

    # ---- derived helpers -------------------------------------------------
    @property
    def database_url(self) -> str:
        if self.db_url:
            return self.db_url
        return f"sqlite+aiosqlite:///{(self.data_dir / 'nova.db').as_posix()}"

    @property
    def root_paths(self) -> list[Path]:
        raw = [p for p in self.allowed_roots.replace(";", os.pathsep).split(os.pathsep) if p.strip()]
        if not raw:
            return [Path.home().resolve()]
        return [Path(p).expanduser().resolve() for p in raw]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def provider_configs(self) -> list[ProviderSettings]:
        if self.providers:
            return self.providers
        raw = _load_config_file(self.config_file).get("providers", [])
        configs: list[ProviderSettings] = []
        for item in raw if isinstance(raw, list) else []:
            try:
                configs.append(ProviderSettings(**item))
            except (TypeError, ValueError):
                continue
        return configs

    def agent_config(self, name: str) -> AgentConfig:
        if name in self.agents:
            return self.agents[name]
        raw = _load_config_file(self.config_file).get("agents", {}).get(name, {})
        return AgentConfig(**raw) if isinstance(raw, dict) else AgentConfig()

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "files").mkdir(exist_ok=True)
        (self.data_dir / "logs").mkdir(exist_ok=True)
        (self.data_dir / "screenshots").mkdir(exist_ok=True)


_FILE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _load_config_file(path: Path) -> dict[str, Any]:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    cached = _FILE_CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    _FILE_CACHE[str(path)] = (mtime, data)
    return data


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
