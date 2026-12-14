"""OpenAI speech adapters (Whisper transcription, TTS synthesis)."""

from __future__ import annotations

import os
from pathlib import Path

import httpx

from nova.core.errors import ToolError
from nova.voice.base import STTProvider, TTSProvider


class OpenAISTT(STTProvider):
    name = "openai"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise ToolError("OpenAI speech-to-text needs OPENAI_API_KEY")

    async def transcribe(self, audio_path: Path, *, language: str = "en") -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            with audio_path.open("rb") as handle:
                response = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    files={"file": (audio_path.name, handle, "application/octet-stream")},
                    data={"model": "whisper-1", "language": language},
                )
        if response.status_code >= 400:
            raise ToolError(f"Transcription failed: HTTP {response.status_code}")
        return str(response.json().get("text", "")).strip()


class OpenAITTS(TTSProvider):
    name = "openai"

    def __init__(self, api_key: str | None = None, voice: str = "alloy") -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.voice = voice
        if not self.api_key:
            raise ToolError("OpenAI text-to-speech needs OPENAI_API_KEY")

    async def synthesize(self, text: str, destination: Path) -> Path:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": "tts-1", "voice": self.voice, "input": text[:4000]},
            )
        if response.status_code >= 400:
            raise ToolError(f"Speech synthesis failed: HTTP {response.status_code}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(response.content)
        return destination
