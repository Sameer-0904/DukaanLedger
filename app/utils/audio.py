"""Audio format validation and FFmpeg transcoding helpers for voice messages."""

import asyncio
import shutil

from app.core.exceptions import AudioProcessingError

SUPPORTED_AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/ogg",
        "audio/opus",
        "audio/ogg; codecs=opus",
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp4",
        "audio/pcm",
        "audio/pcm;rate=16000",
    }
)

LIVE_API_INPUT_SAMPLE_RATE_HZ = 16000
LIVE_API_INPUT_CHANNELS = 1
LIVE_API_INPUT_BITS_PER_SAMPLE = 16
LIVE_API_INPUT_MIME_TYPE = "audio/pcm;rate=16000"
LIVE_API_OUTPUT_SAMPLE_RATE_HZ = 24000


def is_supported_audio_mime_type(mime_type: str) -> bool:
    """Return True if the provided audio MIME type is supported."""
    normalized = mime_type.strip().lower()
    base = normalized.split(";")[0].strip()
    return normalized in SUPPORTED_AUDIO_MIME_TYPES or base in SUPPORTED_AUDIO_MIME_TYPES


def resolve_ffmpeg_binary(configured_binary: str = "ffmpeg") -> str:
    """Resolve the FFmpeg executable path or raise AudioProcessingError."""
    resolved = shutil.which(configured_binary)
    if resolved:
        return resolved
    raise AudioProcessingError(f"FFmpeg executable '{configured_binary}' was not found on PATH.")


def validate_audio_limits(
    *,
    audio_bytes: bytes,
    max_file_size_bytes: int,
    duration_seconds: int | float | None = None,
    max_duration_seconds: int = 60,
) -> None:
    """Validate audio payload size and duration before processing."""
    if not audio_bytes:
        raise AudioProcessingError("Audio payload is empty.")
    if len(audio_bytes) > max_file_size_bytes:
        raise AudioProcessingError(
            f"Audio file exceeds maximum size limit of {max_file_size_bytes} bytes."
        )
    if duration_seconds is not None and duration_seconds > max_duration_seconds:
        raise AudioProcessingError(
            f"Audio duration ({duration_seconds}s) exceeds limit of {max_duration_seconds}s."
        )


def estimate_pcm_duration_seconds(
    pcm_bytes: bytes,
    *,
    sample_rate_hz: int = LIVE_API_INPUT_SAMPLE_RATE_HZ,
    channels: int = LIVE_API_INPUT_CHANNELS,
    bytes_per_sample: int = 2,
) -> float:
    """Compute exact duration in seconds for raw linear PCM audio."""
    bytes_per_second = sample_rate_hz * channels * bytes_per_sample
    if bytes_per_second <= 0:
        return 0.0
    return len(pcm_bytes) / bytes_per_second


async def transcode_to_pcm16k(
    *,
    audio_bytes: bytes,
    source_format: str | None = None,
    ffmpeg_binary: str = "ffmpeg",
    timeout_seconds: int = 20,
) -> bytes:
    """Convert incoming Telegram voice audio (e.g. OGG/Opus) to 16kHz 16-bit mono PCM via FFmpeg.

    Processes bytes exclusively via stdin/stdout pipes so raw recordings are never
    stored on disk.
    """
    exe = resolve_ffmpeg_binary(ffmpeg_binary)
    cmd = [exe, "-hide_banner", "-loglevel", "error"]
    if source_format:
        cmd.extend(["-f", source_format])
    cmd.extend(
        [
            "-i",
            "pipe:0",
            "-ac",
            str(LIVE_API_INPUT_CHANNELS),
            "-ar",
            str(LIVE_API_INPUT_SAMPLE_RATE_HZ),
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "pipe:1",
        ]
    )

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(input=audio_bytes),
            timeout=timeout_seconds,
        )
    except TimeoutError as exc:
        raise AudioProcessingError("FFmpeg audio conversion timed out.") from exc
    except OSError as exc:
        raise AudioProcessingError(f"Failed to invoke FFmpeg: {exc}") from exc

    if proc.returncode != 0 or not stdout:
        err_detail = stderr.decode("utf-8", errors="replace").strip()
        raise AudioProcessingError(f"FFmpeg conversion to PCM failed: {err_detail or 'no output'}")
    return stdout


async def transcode_pcm_to_ogg_opus(
    *,
    pcm_bytes: bytes,
    sample_rate_hz: int = LIVE_API_OUTPUT_SAMPLE_RATE_HZ,
    ffmpeg_binary: str = "ffmpeg",
    timeout_seconds: int = 20,
) -> bytes:
    """Convert raw 16-bit mono PCM output from Gemini Live into OGG/Opus for Telegram voice."""
    if not pcm_bytes:
        raise AudioProcessingError("Cannot convert empty PCM audio to OGG/Opus.")

    exe = resolve_ffmpeg_binary(ffmpeg_binary)
    cmd = [
        exe,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "s16le",
        "-ar",
        str(sample_rate_hz),
        "-ac",
        "1",
        "-i",
        "pipe:0",
        "-c:a",
        "libopus",
        "-b:a",
        "32k",
        "-f",
        "ogg",
        "pipe:1",
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(input=pcm_bytes),
            timeout=timeout_seconds,
        )
    except TimeoutError as exc:
        raise AudioProcessingError("FFmpeg OGG/Opus conversion timed out.") from exc
    except OSError as exc:
        raise AudioProcessingError(f"Failed to invoke FFmpeg: {exc}") from exc

    if proc.returncode != 0 or not stdout:
        err_detail = stderr.decode("utf-8", errors="replace").strip()
        raise AudioProcessingError(f"FFmpeg conversion to OGG/Opus failed: {err_detail}")
    return stdout
