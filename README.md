# DukaanLedger

A production-minded, multilingual, voice-first digital **udhaar** (credit/debt) ledger for small Indian shopkeepers. Built with **FastAPI**, **Telegram Bot API** (`python-telegram-bot`), **Google GenAI SDK** (`gemini-3.1-flash-lite` + **Gemini Live API**), **LangGraph**, **SQLAlchemy**, and **Supabase PostgreSQL**.

---

## Core Capabilities

- **Multilingual Voice & Text Understanding**: Understands natural spoken **Gujarati, Hindi, English, and code-mixed speech** (Gujlish / Hinglish) from Telegram voice notes (`audio/ogg`) and text messages.
- **Explicit Confirmation & Financial Safety**: Every mutation follows **Extract → Validate → Preview → Confirm → Commit**. AI outputs never write directly to the database, ambiguous inputs ask for clarification instead of guessing, and plain-text `"haan"` is rejected if multiple actions are pending.
- **Deterministic Financial Ledger**: All balances, settlements, daily/monthly reports, corrections, and reversals are computed in Python/PostgreSQL using `Decimal` / `NUMERIC(14, 2)`:
  ```text
  Outstanding balance =
      Credit sales - Payments - Settlement reductions + Debit adjustments
  ```
- **Immutable Audit Trail**: Corrections and reversals preserve original transaction rows (`status='corrected'` / `'reversed'`) and append immutable records to `audit_logs`.
- **Multi-Tenant Shop Isolation & Idempotency**: Every Telegram chat maps to an isolated `shop_id`, with `processed_updates` deduplication and per-shop `idempotency_key` enforcement.

---

## Supported Telegram Commands & Operations

### Slash Commands
- `/start` — Register/open your shop and view quick examples
- `/help` — Display supported commands and usage
- `/balance` — List all customers with outstanding balances + total due
- `/balance <name>` — Check an individual customer's balance
- `/customers` — List all registered customers
- `/today` — View today's sales (cash + credit), collections, and entry count
- `/history <name>` — View a customer's recent transaction history
- `/cancel` — Discard an active pending confirmation

### 20 Supported Voice & Text Scenarios
1. Credit sale (`record_credit`)
2. Cash sale — named or walk-in (`record_cash_sale`)
3. Partial payment (`record_payment`)
4. Full payment (`record_payment`)
5. Multiple items in one bill (`multiple_items`)
6. Multiple customers in one message (`multiple_customers`)
7. Customer balance inquiry (`customer_balance`)
8. All outstanding balances (`all_balances`)
9. Customer transaction history (`transaction_history`)
10. Daily sales, credit & collections summary (`daily_summary`)
11. Monthly summary (`monthly_summary`)
12. Add new customer (`create_customer`)
13. Search customer with honorific normalization (`search_customer`)
14. Correct existing transaction (`correct_transaction`)
15. Reverse / delete existing transaction with audit trail (`reverse_transaction`)
16. Negotiated debt settlement (`record_settlement`)
17. Ambiguous / missing amount clarification (`ambiguous_amount`)
18. Ambiguous customer clarification (`ambiguous_customer`)
19. Out-of-domain capability explanation (`unsupported_request`)
20. Cancel pending confirmation (`confirmation_cancel`)

---

## Architecture & Documentation

- [Architecture & Gemini Audio/Live Strategy](docs/architecture.md)
- [Database Schema, Balance Formula & Supabase Migrations](docs/database.md)
- [Evaluation Dataset & Metrics](docs/evaluation.md)
- [Telegram BotFather Setup, Deployment & Limitations](docs/deployment.md)

### Project Layout

```text
├── app/
│   ├── main.py                     # FastAPI factory & graceful shutdown lifespan
│   ├── config.py                   # Pydantic Settings (env-based secrets & modes)
│   ├── api/                        # Routes (/health, /health/ready, /webhooks/telegram) & DI
│   ├── bot/                        # Telegram polling/webhook handler, router, formatter, keyboards
│   ├── core/                       # Exceptions, structured JSON/console logging, security & rate limiter
│   ├── ai/                         # Gemini unary & Live API clients, FFmpeg audio prep, extraction service
│   ├── schemas/                    # Strict Pydantic contracts (extraction, transactions, ledger, conversation)
│   ├── workflows/                  # Modular LangGraph StateGraph & nodes
│   ├── services/                   # Deterministic ledger, transaction, customer, confirmation, report services
│   ├── database/                   # SQLAlchemy ORM models, Supabase SQL migration, repositories
│   └── utils/                      # FFmpeg audio helpers, name normalization, multilingual date parser
├── tests/
│   ├── unit/                       # Config, health, logging, ledger math, audio/schema, seed tests
│   ├── integration/                # Telegram webhook, end-to-end workflow, and 6 safety invariants
│   └── evaluation/                 # 20-case multilingual dataset, metrics, extraction & workflow evals
├── scripts/
│   ├── seed_dev_data.py            # Idempotent dev test data seeder (blocked in production)
│   ├── setup_webhook.py            # Telegram webhook set/info/delete CLI
│   └── run_evaluation.py           # Offline (mock) and live Gemini evaluation runner
├── docs/                           # Architecture, database, evaluation, and deployment docs
├── Dockerfile                      # Production container (Python 3.11 + FFmpeg + dynamic $PORT)
└── docker-compose.yml              # API webhook service + polling profile
```

---

## Local Setup & Quick Start

### 1. Create Virtual Environment & Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Verify FFmpeg is installed on `PATH` (required when using Live API PCM conversion or `ENABLE_VOICE_REPLIES=true`):

```powershell
ffmpeg -version
```

### 2. Configure `.env`

```powershell
Copy-Item .env.example .env
```

Set the required variables:
- **Telegram** (from `@BotFather`):
  - `TELEGRAM_MODE=polling`
  - `TELEGRAM_BOT_TOKEN=<your-bot-token>`
- **Gemini** (from Google AI Studio):
  - `GEMINI_API_KEY=<your-api-key>`
  - `GEMINI_MODEL=gemini-3.1-flash-lite` *(recommended default for voice + text structured extraction)*
  - `GEMINI_LIVE_MODEL=gemini-4-live` *(used if `AUDIO_EXTRACTION_MODE=live` or `ENABLE_VOICE_REPLIES=true`)*
  - `AUDIO_EXTRACTION_MODE=auto`
- **Database** (Supabase PostgreSQL or local SQLite):
  - **Supabase**: In Supabase Dashboard, click **Connect** (top bar) → **URI** → **Session pooler** (`:5432`) or **Transaction pooler** (`:6543`), replace `[YOUR-PASSWORD]`, and change `postgresql://` to `postgresql+asyncpg://`. Run [001_initial_schema.sql](app/database/migrations/001_initial_schema.sql) once in Supabase **SQL Editor**.
  - **Quick Local SQLite**: `DATABASE_URL=sqlite+aiosqlite:///./dukaanledger.db`

### 3. Run Locally (Polling Mode)

*(If you previously registered a webhook for your bot token, delete it first with `python -m scripts.setup_webhook delete`.)*

```powershell
.venv\Scripts\python.exe -m app.bot.telegram_handler
```

Optional: seed realistic test customers and historical entries into your dev shop (after sending `/start` once):

```powershell
.venv\Scripts\python.exe -m scripts.seed_dev_data
```

Optional: run the FastAPI API server for `/health` and `/health/ready`:

```powershell
.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

---

## Testing, Linting & Evaluation

```powershell
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
.venv\Scripts\pytest.exe -v
.venv\Scripts\python.exe -m scripts.run_evaluation --mode mock
```

- **Tests**: `39 passed` across unit, integration/safety, seed, and evaluation suites (using deterministic mocks and async SQLite).
- **Evaluation**: `20 / 20` deterministic mock evaluation cases passed (`100.0%` confirmation safety, `0.0%` incorrect DB writes). Note that mock tests validate schema, routing, and ledger invariants rather than live speech-recognition accuracy.
- **Optional Live Gemini Evaluation**:
  ```powershell
  .venv\Scripts\python.exe -m scripts.run_evaluation --mode live
  ```

---

## Production Deployment (Docker + Render + Supabase)

1. Push the repository to GitHub (`.env` is gitignored).
2. Create a **Docker Web Service** on Render pointing to the repo ([Dockerfile](Dockerfile) installs `ffmpeg` and binds `${PORT:-8000}` automatically).
3. Set Render **Health Check Path** to `/health` and configure production environment variables:
   - `ENVIRONMENT=production`
   - `TELEGRAM_MODE=webhook`
   - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (random URL-safe string), `TELEGRAM_WEBHOOK_URL=https://<your-service>.onrender.com/webhooks/telegram`
   - `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite`, `AUDIO_EXTRACTION_MODE=auto`
   - `DATABASE_URL` (Supabase pooler URI with `postgresql+asyncpg://`)
4. Stop any local polling process and register the Telegram webhook:
   ```powershell
   .venv\Scripts\python.exe -m scripts.setup_webhook set --url "https://<your-service>.onrender.com/webhooks/telegram" --secret "<your-webhook-secret>"
   .venv\Scripts\python.exe -m scripts.setup_webhook info
   ```

See [docs/deployment.md](docs/deployment.md) for free-tier limits (Render cold starts, in-memory rate limiting, on-demand-only reporting, and API/audio limits).

---

## Engineering Notes & Issues Resolved

Key technical challenges encountered and resolved during development and live testing:

1. **Gemini Live API WebSocket `1007` (Invalid Argument)**:
   - *Cause*: Native-audio Live models (`gemini-3.1-flash-live-preview`, `gemini-4-live`) reject `response_modalities=[Modality.TEXT]` with `1007`, and `BidiGenerateContent` rejects raw Pydantic JSON schemas containing `$defs`, `$ref`, `anyOf`, and `exclusiveMinimum`. Additionally, `google-genai` 3.10.0 left `realtime_input_config.automatic_activity_detection` un-camelCased.
   - *Fix*: Built a clean Gemini-native `types.Schema` declaration (`build_extraction_schema()` in `app/ai/live_session.py`), configured `response_modalities=[Modality.AUDIO]` with `input_audio_transcription` / `output_audio_transcription`, and used `audio_stream_end=True`.

2. **Gemini Live API 30s Timeout on Pre-recorded Voice Notes**:
   - *Cause*: Telegram voice notes are pre-recorded `.ogg` files rather than continuous live microphone streams; Live API WebSocket VAD and audio synthesis could stall on short clips until hitting the 30s timeout.
   - *Fix*: Added `AUDIO_EXTRACTION_MODE=auto` (default), which routes recorded `audio/ogg` voice notes directly to unary `generate_content` using `types.Part.from_bytes(data=..., mime_type="audio/ogg")` on `gemini-3.1-flash-lite` (1–3s response with native JSON schema), while keeping Live API available for `AUDIO_EXTRACTION_MODE=live` (with 600ms trailing PCM silence before `audio_stream_end=True`) and optional `ENABLE_VOICE_REPLIES=true`.

3. **`google-genai` `GenerateContentConfig` `exclusiveMinimum` `ValidationError`**:
   - *Cause*: Passing Pydantic `LedgerExtractionOutput` (which has `gt=Decimal("0")` fields emitting `exclusiveMinimum: 0.0`) directly into `GenerateContentConfig(response_schema=...)` caused `google-genai` 3.10.0's `t_schema` validator to fail before sending the HTTP request.
   - *Fix*: Shared `build_extraction_schema()` (`types.Schema` without `exclusiveMinimum`) for `GenerateContentConfig.response_schema`, while keeping strict Pydantic `gt=0` validation inside `ExtractionService`, and caught SDK serialization exceptions cleanly as `GeminiIntegrationError`.

4. **Local Polling Event Loop Mismatch & Supabase PgBouncer Compatibility**:
   - *Cause*: Initializing SQLAlchemy's `asyncpg` engine inside a separate `asyncio.run()` before `Application.run_polling()` bound pool connections to a closed event loop. Also, Supabase Transaction Pooler (`:6543`) requires disabling prepared-statement caching in `asyncpg`.
   - *Fix*: Wired `create_all_tables` and `dispose` into `python-telegram-bot`'s `post_init` and `post_shutdown` lifecycle hooks inside the polling loop, and automatically set `statement_cache_size=0` for `:6543` PostgreSQL URLs in `app/database/connection.py`.

5. **Render Dynamic `$PORT` Binding**:
   - *Fix*: Updated `Dockerfile` `CMD` and `HEALTHCHECK` to bind `${PORT:-8000}` dynamically so the same container works locally on `8000` and on Render's assigned `$PORT`.
