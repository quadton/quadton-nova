"""Voice subsystem: off by default, pluggable providers, no hidden microphone."""

from __future__ import annotations

from pathlib import Path

from nova.core.config import Settings
from nova.core.errors import UnsupportedCapability
from nova.core.events import EventBus
from nova.voice.base import STTProvider, TTSProvider, UnavailableSTT, UnavailableTTS
from nova.voice.openai_voice import OpenAISTT, OpenAITTS


class VoiceService:
    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self.settings = settings
        self.bus = bus
        self.output_dir = settings.data_dir / "voice"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.stt: STTProvider = UnavailableSTT()
        self.tts: TTSProvider = UnavailableTTS()
        if settings.voice.enabled:
            self._configure()

    def _configure(self) -> None:
        config = self.settings.voice
        if config.stt_provider == "openai":
            try:
                self.stt = OpenAISTT()
            except Exception:  # noqa: BLE001 - missing key simply leaves STT unavailable
                self.stt = UnavailableSTT()
        if config.tts_provider == "openai":
            try:
                self.tts = OpenAITTS()
            except Exception:  # noqa: BLE001
                self.tts = UnavailableTTS()

    def status(self) -> dict:
        return {
            "enabled": self.settings.voice.enabled,
            "stt": self.stt.name,
            "tts": self.tts.name,
            "stt_available": not isinstance(self.stt, UnavailableSTT),
            "tts_available": not isinstance(self.tts, UnavailableTTS),
            "wake_word": self.settings.voice.wake_word,
        }

    async def transcribe(self, audio_path: Path, *, language: str | None = None) -> str:
        if not self.settings.voice.enabled:
            raise UnsupportedCapability("Voice is disabled. Turn it on in Settings → Voice.")
        text = await self.stt.transcribe(
            audio_path, language=language or self.settings.voice.language
        )
        await self.bus.emit("voice.transcribed", text=text[:500])
        return text

    async def speak(self, text: str) -> Path:
        if not self.settings.voice.enabled:
            raise UnsupportedCapability("Voice is disabled. Turn it on in Settings → Voice.")
        from datetime import UTC, datetime

        destination = self.output_dir / f"speech-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.mp3"
        path = await self.tts.synthesize(text, destination)
        await self.bus.emit("voice.synthesized", path=str(path))
        return path

    async def close(self) -> None:
        return None
