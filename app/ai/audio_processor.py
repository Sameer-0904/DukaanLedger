"""Audio preprocessing interface for preparing voice messages for Gemini Live API."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ProcessedAudio:
    """Normalized audio container ready for model ingestion."""

    data: bytes
    mime_type: str
    sample_rate_hz: int | None = None
    duration_seconds: float | None = None


@runtime_checkable
class AudioProcessorProtocol(Protocol):
    """Protocol for audio transcoding and normalization prior to Gemini processing."""

    async def prepare_for_gemini(
        self,
        *,
        raw_bytes: bytes,
        source_mime_type: str,
    ) -> ProcessedAudio:
        """Convert or validate raw voice bytes into Gemini-compatible audio."""
        ...


class AudioProcessor:
    """Placeholder audio processor implementation."""

    async def prepare_for_gemini(
        self,
        *,
        raw_bytes: bytes,
        source_mime_type: str,
    ) -> ProcessedAudio:
        """Placeholder for voice note preprocessing."""
        raise NotImplementedError("Audio preprocessing for Gemini is not yet implemented.")
