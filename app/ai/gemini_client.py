"""Gemini API and Live API client orchestrating structured extraction and audio replies."""

import asyncio
import json
import re
from datetime import date
from typing import Any, Literal, Protocol, runtime_checkable

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.ai.live_session import GeminiLiveSessionManager, build_extraction_schema
from app.ai.prompts import build_audio_extraction_prompt, build_extraction_prompt
from app.core.exceptions import GeminiIntegrationError
from app.core.logging import get_logger

logger = get_logger(__name__)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def extract_json_payload(raw_text: str) -> dict[str, Any] | None:
    """Safely parse raw text or fenced JSON output into a dictionary."""
    stripped = raw_text.strip()
    if not stripped:
        return None
    if fenced := _JSON_FENCE_RE.search(stripped):
        stripped = fenced.group(1).strip()
    elif "{" in stripped and "}" in stripped:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if end > start:
            stripped = stripped[start : end + 1]
    try:
        parsed = json.loads(stripped)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


@runtime_checkable
class GeminiClientProtocol(Protocol):
    """Protocol abstracting Gemini Live API and structured extraction calls."""

    @property
    def is_configured(self) -> bool:
        """Return True when a Gemini API key has been provided."""
        ...

    async def extract_from_pcm_audio(
        self,
        *,
        pcm_bytes: bytes,
        mime_type: str,
        reference_date: date,
    ) -> dict[str, Any]:
        """Extract raw structured dictionary from 16kHz PCM audio."""
        ...

    async def extract_from_text(
        self,
        *,
        text: str,
        reference_date: date,
    ) -> dict[str, Any]:
        """Extract raw structured dictionary from text input."""
        ...

    async def synthesize_reply_audio(
        self,
        *,
        text: str,
        language: str = "mixed",
    ) -> bytes | None:
        """Optionally synthesize 24kHz PCM voice feedback (returns None on fallback)."""
        ...


class GenAIGeminiClient:
    """Production Gemini client built on the official `google-genai` SDK."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        live_model: str | None = None,
        audio_extraction_mode: Literal["auto", "standard", "live"] = "auto",
        timeout_seconds: int = 30,
    ) -> None:
        self._api_key = api_key
        self._model = model.strip() if model and model.strip() else None
        self._live_model = live_model.strip() if live_model and live_model.strip() else None
        self._audio_extraction_mode = audio_extraction_mode
        self._timeout_seconds = timeout_seconds

    @property
    def is_configured(self) -> bool:
        """Return True when a non-empty Gemini API key is configured."""
        return bool(self._api_key and self._api_key.strip())

    @property
    def prefers_direct_audio(self) -> bool:
        """Return True when recorded audio should go directly to unary `generate_content`.

        For pre-recorded Telegram voice messages (OGG/Opus), unary multimodal
        `generate_content` with native Pydantic `response_schema` is lower-latency
        and avoids Live WebSocket VAD timeout issues.
        """
        if self._audio_extraction_mode == "standard":
            return True
        if self._audio_extraction_mode == "live":
            return False
        return self._model is not None

    def _ensure_configured(self) -> str:
        if not self.is_configured or self._api_key is None:
            raise GeminiIntegrationError("Gemini API key is not configured.")
        return self._api_key

    def _ensure_live_model(self) -> str:
        if not self._live_model:
            raise GeminiIntegrationError(
                "GEMINI_LIVE_MODEL is not configured. Set it in your environment."
            )
        return self._live_model

    def _ensure_standard_model(self) -> str:
        if not self._model:
            raise GeminiIntegrationError(
                "GEMINI_MODEL is not configured for standard audio/text extraction."
            )
        return self._model

    async def _structured_generate(
        self,
        *,
        contents: Any,
        model_name: str,
        fallback_transcript: str | None = None,
    ) -> dict[str, Any]:
        api_key = self._ensure_configured()
        client = genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=build_extraction_schema(),
            temperature=0.0,
        )
        try:
            async with asyncio.timeout(self._timeout_seconds):
                response = await client.aio.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
        except TimeoutError as exc:
            raise GeminiIntegrationError(
                f"Gemini extraction timed out after {self._timeout_seconds}s."
            ) from exc
        except (genai_errors.APIError, ValueError, TypeError) as exc:
            raise GeminiIntegrationError(f"Gemini API error during extraction: {exc}") from exc

        raw_text = getattr(response, "text", None) or ""
        parsed_dict = extract_json_payload(raw_text)
        if parsed_dict is not None:
            if fallback_transcript and not parsed_dict.get("transcript"):
                parsed_dict["transcript"] = fallback_transcript
            return parsed_dict

        raise GeminiIntegrationError("Gemini returned invalid or empty JSON extraction output.")

    async def _structured_text_generate(
        self,
        *,
        text: str,
        reference_date: date,
        model_name: str,
    ) -> dict[str, Any]:
        prompt = build_extraction_prompt(
            text=text,
            reference_date_iso=reference_date.isoformat(),
        )
        return await self._structured_generate(
            contents=prompt,
            model_name=model_name,
            fallback_transcript=text,
        )

    async def extract_from_audio_bytes(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        reference_date: date,
    ) -> dict[str, Any]:
        """Extract structured ledger output directly from recorded audio via `generate_content`."""
        model_name = self._ensure_standard_model()
        clean_mime = mime_type.strip().lower().split(";")[0].strip()
        prompt = build_audio_extraction_prompt(reference_date_iso=reference_date.isoformat())
        audio_part = types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime)
        return await self._structured_generate(
            contents=[audio_part, prompt],
            model_name=model_name,
        )

    async def extract_from_pcm_audio(
        self,
        *,
        pcm_bytes: bytes,
        mime_type: str,
        reference_date: date,
    ) -> dict[str, Any]:
        """Process 16kHz PCM audio through Gemini Live API and extract structured fields."""
        api_key = self._ensure_configured()
        live_model = self._ensure_live_model()
        manager = GeminiLiveSessionManager(
            api_key=api_key,
            live_model=live_model,
            timeout_seconds=self._timeout_seconds,
        )
        turn = await manager.process_pcm_recording(
            pcm_bytes=pcm_bytes,
            mime_type=mime_type,
            reference_date_iso=reference_date.isoformat(),
        )

        transcript = turn.input_transcript or turn.text or None
        if turn.tool_args is not None:
            payload = dict(turn.tool_args)
            if transcript and not payload.get("transcript"):
                payload["transcript"] = transcript
            return payload

        for candidate_text in (turn.text, turn.output_transcript):
            if candidate_text:
                parsed_json = extract_json_payload(candidate_text)
                if parsed_json is not None:
                    if transcript and not parsed_json.get("transcript"):
                        parsed_json["transcript"] = transcript
                    return parsed_json

        # Fallback: if the Live API produced a transcript/text response without invoking
        # the extraction tool, normalize it via structured generation when GEMINI_MODEL is set.
        fallback_text = turn.input_transcript or turn.text or turn.output_transcript
        if fallback_text and self._model:
            return await self._structured_text_generate(
                text=fallback_text,
                reference_date=reference_date,
                model_name=self._model,
            )

        raise GeminiIntegrationError(
            "Gemini Live API did not produce a valid tool call or JSON extraction."
        )

    async def extract_from_text(
        self,
        *,
        text: str,
        reference_date: date,
    ) -> dict[str, Any]:
        """Extract structured ledger operation from text using configured Gemini model."""
        api_key = self._ensure_configured()
        if self._model:
            return await self._structured_text_generate(
                text=text,
                reference_date=reference_date,
                model_name=self._model,
            )

        live_model = self._ensure_live_model()
        manager = GeminiLiveSessionManager(
            api_key=api_key,
            live_model=live_model,
            timeout_seconds=self._timeout_seconds,
        )
        turn = await manager.process_text_turn(
            text=text,
            reference_date_iso=reference_date.isoformat(),
        )
        if turn.tool_args is not None:
            payload = dict(turn.tool_args)
            payload.setdefault("transcript", text)
            return payload
        parsed_json = extract_json_payload(turn.text)
        if parsed_json is not None:
            parsed_json.setdefault("transcript", text)
            return parsed_json
        raise GeminiIntegrationError("Gemini failed to produce valid JSON extraction for text.")

    async def synthesize_reply_audio(
        self,
        *,
        text: str,
        language: str = "mixed",
    ) -> bytes | None:
        """Attempt spoken response synthesis via Gemini Live API, returning None on failure."""
        if not self.is_configured or not self._live_model or self._api_key is None:
            return None
        manager = GeminiLiveSessionManager(
            api_key=self._api_key,
            live_model=self._live_model,
            timeout_seconds=self._timeout_seconds,
        )
        return await manager.synthesize_audio_reply(text=text, language=language)
