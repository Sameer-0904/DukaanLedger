"""Gemini / Gemini Live API client interface using Google's official GenAI SDK."""

from typing import Any, Protocol, runtime_checkable

from app.core.exceptions import GeminiIntegrationError


@runtime_checkable
class GeminiClientProtocol(Protocol):
    """Protocol abstracting Google GenAI / Gemini Live API interactions."""

    @property
    def is_configured(self) -> bool:
        """Return True when a Gemini API key has been provided."""
        ...

    async def process_audio_stream(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        system_instruction: str | None = None,
    ) -> dict[str, Any]:
        """Send audio payload through Gemini Live API and return structured raw output."""
        ...

    async def generate_structured(
        self,
        *,
        prompt: str,
        response_schema: type[Any],
    ) -> Any:
        """Generate structured output validated against a Pydantic schema."""
        ...


class GenAIGeminiClient:
    """Placeholder Gemini client skeleton around the official `google-genai` SDK.

    No live network or API requests are executed in this foundation layer.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        live_model: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._live_model = live_model

    @property
    def is_configured(self) -> bool:
        """Return True when a non-empty Gemini API key is configured."""
        return bool(self._api_key and self._api_key.strip())

    def _ensure_configured(self) -> None:
        if not self.is_configured:
            raise GeminiIntegrationError("Gemini API key is not configured.")

    async def process_audio_stream(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        system_instruction: str | None = None,
    ) -> dict[str, Any]:
        """Placeholder for Gemini Live API audio streaming integration."""
        self._ensure_configured()
        raise NotImplementedError("Gemini Live API audio processing is not yet implemented.")

    async def generate_structured(
        self,
        *,
        prompt: str,
        response_schema: type[Any],
    ) -> Any:
        """Placeholder for structured generation using `google-genai`."""
        self._ensure_configured()
        raise NotImplementedError("Gemini structured generation is not yet implemented.")
