"""Voice provider seam."""

from __future__ import annotations

import abc
from pathlib import Path

from nova.core.errors import UnsupportedCapability


class STTProvider(abc.ABC):
    name = "none"

    @abc.abstractmethod
    async def transcribe(self, audio_path: Path, *, language: str = "en") -> str:
        ...


class TTSProvider(abc.ABC):
    name = "none"

    @abc.abstractmethod
    async def synthesize(self, text: str, destination: Path) -> Path:
        ...


class UnavailableSTT(STTProvider):
    name = "none"

    async def transcribe(self, audio_path: Path, *, language: str = "en") -> str:
        raise UnsupportedCapability(
            "Speech-to-text is not configured. Choose an STT provider in Settings → Voice."
        )


class UnavailableTTS(TTSProvider):
    name = "none"

    async def synthesize(self, text: str, destination: Path) -> Path:
        raise UnsupportedCapability(
            "Text-to-speech is not configured. Choose a TTS provider in Settings → Voice."
        )
