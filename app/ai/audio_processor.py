"""Audio preprocessing pipeline converting Telegram voice notes for Gemini Live API."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.core.exceptions import AudioProcessingError
from app.utils.audio import (
    LIVE_API_INPUT_MIME_TYPE,
    LIVE_API_INPUT_SAMPLE_RATE_HZ,
    estimate_pcm_duration_seconds,
    is_supported_audio_mime_type,
    transcode_pcm_to_ogg_opus,
    transcode_to_pcm16k,
    validate_audio_limits,
)

_MIME_TO_FFMPEG_FORMAT: dict[str, str] = {
    "audio/ogg": "ogg",
    "audio/opus": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp4": "mp4",
}


@dataclass(frozen=True, slots=True)
class ProcessedAudio:
    """Normalized 16kHz mono PCM audio ready for Gemini Live API."""

    data: bytes
    mime_type: str
    sample_rate_hz: int
    duration_seconds: float


@runtime_checkable
class AudioProcessorProtocol(Protocol):
    """Protocol for audio validation and transcoding prior to Gemini processing."""

    def validate_raw_audio(
        self,
        *,
        raw_bytes: bytes,
        source_mime_type: str,
        duration_seconds: int | float | None = None,
    ) -> str:
        """Validate MIME type, size, and duration and return normalized base MIME type."""
        ...

    async def prepare_for_gemini(
        self,
        *,
        raw_bytes: bytes,
        source_mime_type: str,
        duration_seconds: int | float | None = None,
    ) -> ProcessedAudio:
        """Validate and transcode incoming voice bytes to 16kHz PCM."""
        ...

    async def encode_voice_reply(self, *, pcm_bytes: bytes, sample_rate_hz: int = 24000) -> bytes:
        """Encode model PCM audio into Telegram-compatible OGG/Opus voice bytes."""
        ...


class AudioProcessor:
    """In-memory FFmpeg audio processor enforcing size and duration guardrails."""

    def __init__(
        self,
        *,
        ffmpeg_binary: str = "ffmpeg",
        max_file_size_bytes: int = 5_242_880,
        max_duration_seconds: int = 60,
    ) -> None:
        self._ffmpeg_binary = ffmpeg_binary
        self._max_file_size_bytes = max_file_size_bytes
        self._max_duration_seconds = max_duration_seconds

    def validate_raw_audio(
        self,
        *,
        raw_bytes: bytes,
        source_mime_type: str,
        duration_seconds: int | float | None = None,
    ) -> str:
        """Validate MIME type, file size, and duration without transcoding."""
        if not is_supported_audio_mime_type(source_mime_type):
            raise AudioProcessingError(f"Unsupported audio MIME type: {source_mime_type}")

        validate_audio_limits(
            audio_bytes=raw_bytes,
            max_file_size_bytes=self._max_file_size_bytes,
            duration_seconds=duration_seconds,
            max_duration_seconds=self._max_duration_seconds,
        )
        return source_mime_type.strip().lower().split(";")[0].strip()

    async def prepare_for_gemini(
        self,
        *,
        raw_bytes: bytes,
        source_mime_type: str,
        duration_seconds: int | float | None = None,
    ) -> ProcessedAudio:
        """Validate size/duration limits and convert incoming audio to 16kHz PCM."""
        base_mime = self.validate_raw_audio(
            raw_bytes=raw_bytes,
            source_mime_type=source_mime_type,
            duration_seconds=duration_seconds,
        )
        if base_mime == "audio/pcm":
            pcm_bytes = raw_bytes
        else:
            source_format = _MIME_TO_FFMPEG_FORMAT.get(base_mime)
            pcm_bytes = await transcode_to_pcm16k(
                audio_bytes=raw_bytes,
                source_format=source_format,
                ffmpeg_binary=self._ffmpeg_binary,
            )

        computed_duration = estimate_pcm_duration_seconds(pcm_bytes)
        if computed_duration > self._max_duration_seconds:
            raise AudioProcessingError(
                f"Audio duration ({computed_duration:.1f}s) exceeds "
                f"limit of {self._max_duration_seconds}s."
            )

        return ProcessedAudio(
            data=pcm_bytes,
            mime_type=LIVE_API_INPUT_MIME_TYPE,
            sample_rate_hz=LIVE_API_INPUT_SAMPLE_RATE_HZ,
            duration_seconds=computed_duration,
        )

    async def encode_voice_reply(self, *, pcm_bytes: bytes, sample_rate_hz: int = 24000) -> bytes:
        """Convert 24kHz PCM bytes returned by Gemini Live into OGG/Opus."""
        return await transcode_pcm_to_ogg_opus(
            pcm_bytes=pcm_bytes,
            sample_rate_hz=sample_rate_hz,
            ffmpeg_binary=self._ffmpeg_binary,
        )
