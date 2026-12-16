"""Gemini Live API session lifecycle manager built on `google-genai`."""

import asyncio
from dataclasses import dataclass, field
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from websockets.exceptions import ConnectionClosed

from app.ai.prompts import build_live_system_instruction
from app.core.exceptions import GeminiIntegrationError
from app.core.logging import get_logger
from app.schemas.extraction import ExtractionIntent

logger = get_logger(__name__)

_EXTRACTION_TOOL_NAME = "submit_ledger_extraction"
_PCM_CHUNK_BYTES = 16_384  # ~0.51s of 16kHz 16-bit mono PCM
_TRAILING_SILENCE_BYTES = b"\x00" * (16_000 * 2 * 6 // 10)  # 600ms silence to trigger VAD end


@dataclass(slots=True)
class LiveTurnResult:
    """Structured capture of a single Gemini Live API audio/text turn."""

    tool_args: dict[str, Any] | None = None
    text_chunks: list[str] = field(default_factory=list)
    input_transcript_chunks: list[str] = field(default_factory=list)
    output_transcript_chunks: list[str] = field(default_factory=list)
    audio_chunks: list[bytes] = field(default_factory=list)

    @property
    def text(self) -> str:
        """Combined text output emitted during the turn."""
        return "".join(self.text_chunks).strip()

    @property
    def input_transcript(self) -> str:
        """Combined transcription of user input audio if provided by the server."""
        return "".join(self.input_transcript_chunks).strip()

    @property
    def output_transcript(self) -> str:
        """Combined transcription of model audio output if provided."""
        return "".join(self.output_transcript_chunks).strip()

    @property
    def audio_bytes(self) -> bytes:
        """Concatenated 24kHz PCM audio output bytes."""
        return b"".join(self.audio_chunks)


def _item_schema() -> types.Schema:
    return types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(type=types.Type.STRING, description="Item name as spoken"),
            "quantity": types.Schema(type=types.Type.NUMBER, description="Numeric quantity"),
            "unit": types.Schema(
                type=types.Type.STRING, description="Unit such as kg, liter, packet"
            ),
            "amount": types.Schema(type=types.Type.NUMBER, description="Line item amount in INR"),
        },
        required=["name"],
    )


def build_extraction_schema() -> types.Schema:
    """Build a Gemini-native OpenAPI Schema matching `LedgerExtractionOutput`.

    Avoids raw Pydantic JSON schema features (`$defs`, `$ref`, `anyOf`,
    `exclusiveMinimum`) that `google-genai` `t_schema` and Live WebSockets reject.
    """
    return types.Schema(
        type=types.Type.OBJECT,
        properties={
            "intent": types.Schema(
                type=types.Type.STRING,
                enum=[member.value for member in ExtractionIntent],
                description="Classified shopkeeper ledger intent",
            ),
            "language": types.Schema(
                type=types.Type.STRING,
                description="Detected language (Gujarati, Hindi, English, or mixed)",
            ),
            "customer_name": types.Schema(
                type=types.Type.STRING,
                description="Customer name as spoken (preserve honorifics like bhai/ben)",
            ),
            "normalized_customer_name": types.Schema(
                type=types.Type.STRING,
                description="Customer base name without honorifics",
            ),
            "transaction_type": types.Schema(
                type=types.Type.STRING,
                enum=["credit_sale", "cash_sale", "payment", "settlement", "adjustment"],
            ),
            "amount": types.Schema(
                type=types.Type.NUMBER,
                description="Numeric INR amount if explicitly stated",
            ),
            "currency": types.Schema(type=types.Type.STRING, description="Always INR"),
            "items": types.Schema(
                type=types.Type.ARRAY,
                items=_item_schema(),
                description="Line items when goods/quantities are mentioned",
            ),
            "transaction_date": types.Schema(
                type=types.Type.STRING,
                description="ISO 8601 date YYYY-MM-DD if stated or relative date resolved",
            ),
            "confidence": types.Schema(type=types.Type.NUMBER),
            "missing_fields": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.STRING),
            ),
            "ambiguity_reason": types.Schema(type=types.Type.STRING),
            "requires_clarification": types.Schema(type=types.Type.BOOLEAN),
            "payment_scope": types.Schema(
                type=types.Type.STRING,
                enum=["partial", "full"],
            ),
            "batch_entries": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "customer_name": types.Schema(type=types.Type.STRING),
                        "spoken_customer_name": types.Schema(type=types.Type.STRING),
                        "transaction_type": types.Schema(
                            type=types.Type.STRING,
                            enum=["credit_sale", "cash_sale", "payment"],
                        ),
                        "amount": types.Schema(type=types.Type.NUMBER),
                        "currency": types.Schema(type=types.Type.STRING),
                        "items": types.Schema(type=types.Type.ARRAY, items=_item_schema()),
                        "payment_scope": types.Schema(
                            type=types.Type.STRING,
                            enum=["partial", "full"],
                        ),
                    },
                    required=["transaction_type"],
                ),
            ),
            "target_reference": types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "customer_name": types.Schema(type=types.Type.STRING),
                    "spoken_customer_name": types.Schema(type=types.Type.STRING),
                    "transaction_date": types.Schema(type=types.Type.STRING),
                    "item_name": types.Schema(type=types.Type.STRING),
                    "original_amount": types.Schema(type=types.Type.NUMBER),
                    "transaction_type": types.Schema(type=types.Type.STRING),
                },
            ),
            "corrected_amount": types.Schema(type=types.Type.NUMBER),
            "settled_amount": types.Schema(type=types.Type.NUMBER),
            "waived_amount": types.Schema(type=types.Type.NUMBER),
            "original_outstanding_amount": types.Schema(type=types.Type.NUMBER),
            "phone_number": types.Schema(type=types.Type.STRING),
            "summary_month": types.Schema(
                type=types.Type.STRING,
                description="ISO 8601 month YYYY-MM",
            ),
            "start_date": types.Schema(type=types.Type.STRING),
            "end_date": types.Schema(type=types.Type.STRING),
            "transcript": types.Schema(
                type=types.Type.STRING,
                description="Verbatim transcript of the user's utterance",
            ),
            "clarification_question": types.Schema(type=types.Type.STRING),
        },
        required=["intent", "language"],
    )


def build_extraction_tool() -> types.Tool:
    """Create a Gemini-native Schema FunctionDeclaration compatible with Live WebSockets."""
    declaration = types.FunctionDeclaration(
        name=_EXTRACTION_TOOL_NAME,
        description=(
            "Submit the structured DukaanLedger extraction result for the shopkeeper's "
            "spoken or written request without inventing missing details."
        ),
        parameters=build_extraction_schema(),
    )
    return types.Tool(function_declarations=[declaration])


class GeminiLiveSessionManager:
    """Manages ephemeral Gemini Live WebSocket sessions for voice processing."""

    def __init__(
        self,
        *,
        api_key: str,
        live_model: str,
        timeout_seconds: int = 30,
    ) -> None:
        self._api_key = api_key
        self._live_model = live_model
        self._timeout_seconds = timeout_seconds

    def _create_client(self) -> genai.Client:
        return genai.Client(
            api_key=self._api_key,
            http_options={"api_version": "v1beta"},
        )

    async def process_pcm_recording(
        self,
        *,
        pcm_bytes: bytes,
        mime_type: str,
        reference_date_iso: str,
    ) -> LiveTurnResult:
        """Stream a pre-recorded 16kHz PCM voice note through a Live API turn."""
        client = self._create_client()
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=build_live_system_instruction(reference_date_iso=reference_date_iso),
            tools=[build_extraction_tool()],
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

        result = LiveTurnResult()
        try:
            async with asyncio.timeout(self._timeout_seconds):
                async with client.aio.live.connect(
                    model=self._live_model,
                    config=config,
                ) as session:
                    for offset in range(0, len(pcm_bytes), _PCM_CHUNK_BYTES):
                        chunk = pcm_bytes[offset : offset + _PCM_CHUNK_BYTES]
                        await session.send_realtime_input(
                            audio=types.Blob(data=chunk, mime_type=mime_type)
                        )
                    await session.send_realtime_input(
                        audio=types.Blob(data=_TRAILING_SILENCE_BYTES, mime_type=mime_type)
                    )
                    await session.send_realtime_input(audio_stream_end=True)

                    await self._collect_turn(session=session, result=result, expect_tool=True)
        except TimeoutError as exc:
            raise GeminiIntegrationError(
                f"Gemini Live API timed out after {self._timeout_seconds}s."
            ) from exc
        except (genai_errors.APIError, ConnectionClosed) as exc:
            logger.warning("Gemini Live session error", extra={"error_type": type(exc).__name__})
            raise GeminiIntegrationError(f"Gemini Live API session failed: {exc}") from exc

        return result

    async def process_text_turn(
        self,
        *,
        text: str,
        reference_date_iso: str,
    ) -> LiveTurnResult:
        """Run a text turn via Live API when unary structured model is not configured."""
        client = self._create_client()
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=build_live_system_instruction(reference_date_iso=reference_date_iso),
            tools=[build_extraction_tool()],
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

        result = LiveTurnResult()
        try:
            async with asyncio.timeout(self._timeout_seconds):
                async with client.aio.live.connect(
                    model=self._live_model,
                    config=config,
                ) as session:
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=text)]),
                        turn_complete=True,
                    )
                    await self._collect_turn(session=session, result=result, expect_tool=True)
        except TimeoutError as exc:
            raise GeminiIntegrationError(
                f"Gemini Live text turn timed out after {self._timeout_seconds}s."
            ) from exc
        except (genai_errors.APIError, ConnectionClosed) as exc:
            raise GeminiIntegrationError(f"Gemini Live text session failed: {exc}") from exc

        return result

    async def synthesize_audio_reply(
        self,
        *,
        text: str,
        language: str = "mixed",
    ) -> bytes | None:
        """Synthesize concise spoken feedback via Gemini Live API audio modality."""
        client = self._create_client()
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=(
                f"Read the following shopkeeper ledger message naturally and concisely in "
                f"{language}. Do not add extra claims or change any numbers."
            ),
        )
        result = LiveTurnResult()
        try:
            async with asyncio.timeout(min(self._timeout_seconds, 15)):
                async with client.aio.live.connect(
                    model=self._live_model,
                    config=config,
                ) as session:
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=text)]),
                        turn_complete=True,
                    )
                    await self._collect_turn(session=session, result=result, expect_tool=False)
            return result.audio_bytes or None
        except Exception as exc:
            logger.warning(
                "Gemini audio reply synthesis failed; falling back to text",
                extra={"error_type": type(exc).__name__},
            )
            return None

    async def _collect_turn(
        self,
        *,
        session: Any,
        result: LiveTurnResult,
        expect_tool: bool,
    ) -> None:
        async for message in session.receive():
            if message.server_content:
                sc = message.server_content
                if sc.input_transcription and sc.input_transcription.text:
                    result.input_transcript_chunks.append(sc.input_transcription.text)
                if sc.output_transcription and sc.output_transcription.text:
                    result.output_transcript_chunks.append(sc.output_transcription.text)
                if sc.model_turn and sc.model_turn.parts:
                    for part in sc.model_turn.parts:
                        if part.text:
                            result.text_chunks.append(part.text)
                        if part.inline_data and part.inline_data.data:
                            result.audio_chunks.append(part.inline_data.data)
                if sc.turn_complete:
                    break

            if message.tool_call and message.tool_call.function_calls:
                responses: list[types.FunctionResponse] = []
                for call in message.tool_call.function_calls:
                    if call.name == _EXTRACTION_TOOL_NAME and call.args is not None:
                        result.tool_args = dict(call.args)
                    responses.append(
                        types.FunctionResponse(
                            name=call.name,
                            id=call.id,
                            response={"status": "received"},
                        )
                    )
                if responses:
                    await session.send_tool_response(function_responses=responses)
                if expect_tool and result.tool_args is not None:
                    break

            if message.go_away is not None:
                logger.warning("Gemini Live server requested disconnect (go_away)")
                break
