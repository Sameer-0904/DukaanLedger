# DukaanLedger Architecture

DukaanLedger is a voice-first, multilingual udhaar ledger designed around strict financial correctness, shop-level isolation, and explicit user confirmation.

## Architectural Layers

1. **API & Webhook Layer (`app/api/`)**:
   - FastAPI entrypoint (`app/main.py`) with `/health`, `/health/ready`, and `POST /webhooks/telegram`.
   - Webhook requests verify `X-Telegram-Bot-Api-Secret-Token` in constant time and dispatch processing to `BackgroundTasks` so Telegram receives fast `200 OK` responses without blocking on AI calls.
2. **Telegram Transport Layer (`app/bot/`)**:
   - Built on `python-telegram-bot` v22 supporting both local long polling (`app/bot/telegram_handler.py`) and production webhooks.
   - `MessageRouter` (`app/bot/message_router.py`) coordinates rate limiting, update deduplication, shop resolution, atomic DB transactions, and LangGraph workflow turns.
   - `ResponseFormatter` (`app/bot/response_formatter.py`) and `keyboards.py` render multilingual previews and `Confirm` / `Cancel` inline buttons bound to exact confirmation UUIDs.
3. **Audio & Gemini Extraction Layer (`app/ai/`, `app/utils/audio.py`)**:
   - `AudioProcessor` validates file size and duration limits (`5 MB` / `60s`), and pipes OGG/Opus bytes via FFmpeg stdin/stdout into 16 kHz, 16-bit mono PCM (`audio/pcm;rate=16000`) when Live API streaming is selected, without saving raw voice notes on disk.
   - **Pre-recorded Voice Notes (`AUDIO_EXTRACTION_MODE=auto` / `standard`)**: Telegram voice messages are pre-recorded OGG/Opus files rather than live bidirectional streams. When `GEMINI_MODEL` (e.g., `gemini-3.1-flash-lite`) is configured, `GenAIGeminiClient` sends the validated OGG/Opus bytes directly via `client.aio.models.generate_content(..., contents=[Part.from_bytes(..., "audio/ogg"), prompt])` with native Pydantic `response_mime_type="application/json"` + `response_schema=LedgerExtractionOutput`, avoiding Live WebSocket VAD hangs.
   - **Live API Session (`AUDIO_EXTRACTION_MODE=live` & optional voice replies)**: `GeminiLiveSessionManager` (`app/ai/live_session.py`) opens ephemeral `client.aio.live.connect(..., http_options={"api_version": "v1beta"})` WebSocket turns using `response_modalities=[Modality.AUDIO]` and clean Gemini `types.Schema` tool calling (`submit_ledger_extraction`). Optional voice replies (`ENABLE_VOICE_REPLIES=true`) synthesize 24 kHz PCM via Live API and encode OGG/Opus via FFmpeg, falling back to text on failure. All AI outputs are strictly validated by Pydantic (`ExtractionService`) and never write directly to the ledger.
4. **LangGraph Orchestration (`app/workflows/`)**:
   - Modular `StateGraph(LedgerWorkflowState)` connecting `classify_message`, `gemini_extraction`, `schema_validation`, `business_validation`, `ledger_query`, `clarification`, `pending_confirmation`, and `execute_confirmation`.
   - Pending actions and conversation snapshots persist in PostgreSQL (`pending_confirmations`, `conversation_states`) so workflows survive restarts.
5. **Deterministic Services & Persistence (`app/services/`, `app/database/`)**:
   - All balances and reports use `Decimal` / PostgreSQL `NUMERIC(14, 2)` calculations over `active` transaction rows.
   - Corrections and reversals preserve original rows (`status='corrected'` / `'reversed'`) and append immutable `audit_logs`.
