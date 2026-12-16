"""Unit tests for FFmpeg audio validation/transcoding and Gemini extraction guards."""

import shutil
import subprocess
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.ai.audio_processor import AudioProcessor
from app.ai.extraction_service import ExtractionService
from app.ai.gemini_client import GenAIGeminiClient, extract_json_payload
from app.ai.live_session import build_extraction_schema, build_extraction_tool
from app.core.exceptions import AudioProcessingError, GeminiIntegrationError
from app.schemas.extraction import ExtractionIntent


@pytest.mark.unit
def test_direct_audio_mode_selection_and_validation() -> None:
    """GenAIGeminiClient selects unary OGG extraction in auto/standard mode when model is set."""
    client_auto = GenAIGeminiClient(
        api_key="dummy",
        model="gemini-3.1-flash-lite",
        live_model="gemini-4-live",
        audio_extraction_mode="auto",
    )
    assert client_auto.prefers_direct_audio is True

    client_live = GenAIGeminiClient(
        api_key="dummy",
        model="gemini-3.1-flash-lite",
        live_model="gemini-4-live",
        audio_extraction_mode="live",
    )
    assert client_live.prefers_direct_audio is False

    processor = AudioProcessor(max_file_size_bytes=2048, max_duration_seconds=30)
    assert (
        processor.validate_raw_audio(
            raw_bytes=b"OggS\x00\x02",
            source_mime_type="audio/ogg; codecs=opus",
            duration_seconds=4,
        )
        == "audio/ogg"
    )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_extraction_service_uses_direct_audio_path_when_preferred() -> None:
    """ExtractionService sends raw OGG bytes directly without PCM conversion when preferred."""

    class DirectAudioClient:
        is_configured = True
        prefers_direct_audio = True

        async def extract_from_audio_bytes(
            self,
            *,
            audio_bytes: bytes,
            mime_type: str,
            reference_date: date,
        ) -> dict[str, Any]:
            assert audio_bytes == b"OggS_payload"
            assert mime_type == "audio/ogg"
            return {
                "intent": "record_credit",
                "language": "Gujarati-Hindi mixed",
                "customer_name": "Ramesh bhai",
                "transaction_type": "credit_sale",
                "amount": 240,
                "transcript": "Ramesh bhai ne 3 kilo chawal udhaar aapyu, 240 rupiya.",
            }

        async def extract_from_pcm_audio(self, **kwargs: object) -> dict[str, Any]:
            raise AssertionError("PCM path should not run when prefers_direct_audio is True")

        async def extract_from_text(self, **kwargs: object) -> dict[str, Any]:
            return {}

        async def synthesize_reply_audio(self, **kwargs: object) -> bytes | None:
            return None

    svc = ExtractionService(
        gemini_client=DirectAudioClient(),  # type: ignore[arg-type]
        audio_processor=AudioProcessor(),
    )
    res = await svc.extract_from_voice(
        audio_bytes=b"OggS_payload",
        mime_type="audio/ogg",
        duration_seconds=3,
        reference_date=date(2026, 12, 16),
    )
    assert res.intent == ExtractionIntent.RECORD_CREDIT
    assert res.normalized_customer_name == "ramesh"
    assert res.amount == Decimal("240")


@pytest.mark.unit
def test_live_api_setup_payload_avoids_1007_invalid_schema_fields() -> None:
    """Live API tool and config must serialize cleanly without raw Pydantic $defs or TEXT-only."""
    from google import genai
    from google.genai import _common, _live_converters, types

    api_client = genai.Client(api_key="dummy")._api_client
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        tools=[build_extraction_tool()],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    setup_dict = _common.convert_to_dict(
        _live_converters._LiveConnectParameters_to_mldev(
            api_client=api_client,
            from_object=types.LiveConnectParameters(
                model="models/gemini-3.1-flash-live-preview",
                config=cfg,
            ).model_dump(exclude_none=True),
        )
    )
    setup = setup_dict["setup"]
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    decl = setup["tools"][0]["functionDeclarations"][0]
    assert "parameters" in decl
    assert "parameters_json_schema" not in decl
    assert "$defs" not in str(decl)
    assert "realtimeInputConfig" not in setup


@pytest.mark.unit
def test_generate_content_schema_serializes_without_exclusive_minimum_error() -> None:
    """GenerateContentConfig must serialize build_extraction_schema cleanly in google-genai."""
    from google import genai
    from google.genai import _common, models, types

    api_client = genai.Client(api_key="dummy")._api_client
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=build_extraction_schema(),
        temperature=0.0,
    )
    req = models._GenerateContentParameters_to_mldev(
        api_client=api_client,
        from_object={
            "model": "gemini-3.1-flash-lite",
            "contents": [types.Part.from_bytes(data=b"OggS", mime_type="audio/ogg"), "Extract"],
            "config": cfg.model_dump(exclude_none=True),
        },
    )
    body = _common.convert_to_dict(req)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "responseSchema" in body["generationConfig"]


@pytest.mark.unit
def test_extract_json_payload_handles_fenced_and_invalid_text() -> None:
    """JSON extraction helper should parse fenced JSON and safely return None on garbage."""
    fenced = 'Sure:\n```json\n{"intent": "customer_balance", "customer_name": "Ramesh"}\n```'
    assert extract_json_payload(fenced) == {
        "intent": "customer_balance",
        "customer_name": "Ramesh",
    }
    assert extract_json_payload("not json at all") is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_audio_processor_rejects_oversized_empty_and_unsupported_audio() -> None:
    """AudioProcessor must reject invalid MIME types, empty payloads, and oversized clips."""
    processor = AudioProcessor(max_file_size_bytes=1024, max_duration_seconds=5)

    with pytest.raises(AudioProcessingError):
        await processor.prepare_for_gemini(raw_bytes=b"123", source_mime_type="video/mp4")

    with pytest.raises(AudioProcessingError):
        await processor.prepare_for_gemini(raw_bytes=b"", source_mime_type="audio/ogg")

    with pytest.raises(AudioProcessingError):
        await processor.prepare_for_gemini(raw_bytes=b"x" * 2048, source_mime_type="audio/ogg")

    # 6 seconds of 16kHz 16-bit mono PCM (192000 bytes) exceeds 5s limit
    too_long_pcm = b"\x00" * (16000 * 2 * 6)
    processor_large = AudioProcessor(max_file_size_bytes=500_000, max_duration_seconds=5)
    with pytest.raises(AudioProcessingError):
        await processor_large.prepare_for_gemini(
            raw_bytes=too_long_pcm,
            source_mime_type="audio/pcm;rate=16000",
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_audio_processor_transcodes_ogg_opus_to_pcm16k_with_ffmpeg() -> None:
    """OGG/Opus audio converts cleanly to 16kHz mono PCM via FFmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None, "FFmpeg binary must be installed for audio conversion"

    # Generate 0.5s synthetic OGG/Opus audio in memory using ffmpeg
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.5",
            "-c:a",
            "libopus",
            "-f",
            "ogg",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    ogg_bytes = proc.stdout
    processor = AudioProcessor(ffmpeg_binary=ffmpeg)
    processed = await processor.prepare_for_gemini(
        raw_bytes=ogg_bytes,
        source_mime_type="audio/ogg",
        duration_seconds=1,
    )
    assert processed.mime_type == "audio/pcm;rate=16000"
    assert processed.sample_rate_hz == 16000
    assert 0.3 <= processed.duration_seconds <= 0.7
    assert len(processed.data) > 0


@pytest.mark.unit
@pytest.mark.asyncio
async def test_extraction_service_forces_clarification_when_amount_missing() -> None:
    """ExtractionService must never invent missing amounts and must request clarification."""

    class MissingAmountGeminiClient:
        is_configured = True

        async def extract_from_pcm_audio(
            self,
            *,
            pcm_bytes: bytes,
            mime_type: str,
            reference_date: date,
        ) -> dict[str, Any]:
            return {
                "intent": "record_credit",
                "language": "Hindi",
                "customer_name": "Mukesh bhai",
                "amount": None,
            }

        async def extract_from_text(self, *, text: str, reference_date: date) -> dict[str, Any]:
            return {
                "intent": "record_credit",
                "language": "Hindi",
                "customer_name": "Mukesh bhai",
                "amount": None,
            }

        async def synthesize_reply_audio(
            self, *, text: str, language: str = "mixed"
        ) -> bytes | None:
            return None

    svc = ExtractionService(
        gemini_client=MissingAmountGeminiClient(),
        audio_processor=AudioProcessor(),
    )
    res = await svc.extract_from_text(
        text="Mukesh bhai ko 2 kilo shakkar udhaar diya hai",
        reference_date=date(2026, 12, 16),
    )
    assert res.intent == ExtractionIntent.CLARIFICATION
    assert res.requires_clarification is True
    assert "amount" in res.missing_fields
    assert res.normalized_customer_name == "mukesh"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_extraction_service_rejects_invalid_schema_from_ai() -> None:
    """Invalid negative AI amounts must fail strict Pydantic extraction validation."""

    class BadGeminiClient:
        is_configured = True

        async def extract_from_pcm_audio(self, **kwargs: object) -> dict[str, Any]:
            return {}

        async def extract_from_text(self, **kwargs: object) -> dict[str, Any]:
            return {
                "intent": "record_credit",
                "customer_name": "Ramesh",
                "amount": Decimal("-50"),
            }

        async def synthesize_reply_audio(
            self, *, text: str, language: str = "mixed"
        ) -> bytes | None:
            return None

    svc = ExtractionService(
        gemini_client=BadGeminiClient(),
        audio_processor=AudioProcessor(),
    )
    with pytest.raises(GeminiIntegrationError):
        await svc.extract_from_text(text="bad output", reference_date=date(2026, 12, 16))
