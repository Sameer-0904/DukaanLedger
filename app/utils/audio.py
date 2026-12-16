"""Audio inspection and format helper placeholders."""

SUPPORTED_AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/ogg",
        "audio/opus",
        "audio/wav",
        "audio/mpeg",
        "audio/mp4",
    }
)


def is_supported_audio_mime_type(mime_type: str) -> bool:
    """Return True if the provided audio MIME type is supported."""
    return mime_type.strip().lower() in SUPPORTED_AUDIO_MIME_TYPES
