# DukaanLedger

A production-minded, multilingual, voice-first digital udhaar (credit/debt) ledger for small Indian shopkeepers. Built with FastAPI, Telegram Bot API (`python-telegram-bot`), Google GenAI SDK (Gemini Live API), LangGraph, SQLAlchemy, and Supabase PostgreSQL.

## Core Capabilities

- **Multilingual Voice & Text Understanding**: Supports Gujarati, Hindi, English, and mixed utterances (Gujlish/Hinglish) via Gemini Live API (`google-genai`) with FFmpeg OGG/Opus -> 16 kHz PCM conversion and optional spoken audio feedback with reliable text fallback.
- **Strict Confirmation & Financial Safety**: Every mutation follows **Extract → Validate → Preview → Confirm → Commit**. AI extraction never writes directly to the database.
- **Deterministic Financial Ledger**: All balances, daily/monthly reports, settlements, corrections, and reversals are calculated in Python/PostgreSQL using `Decimal` / `NUMERIC(14, 2)` and preserve full audit trails (`audit_logs`) without silent overwrites or deletions.
- **Shop-Level Isolation & Idempotency**: Every shop (`shops.telegram_chat_id`) is isolated across customers, transactions, confirmations, and audit logs, with update deduplication (`processed_updates`) and transaction `idempotency_key` enforcement.

## Documentation

- [Architecture & Gemini Live Integration](docs/architecture.md)
- [Database Schema, Balance Formula & Supabase Migrations](docs/database.md)
- [Evaluation Dataset & Metrics](docs/evaluation.md)
- [Telegram BotFather Setup, Deployment & Limitations](docs/deployment.md)

## Quick Start (Local Development)

### 1. Install dependencies & ensure FFmpeg is available

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Verify `ffmpeg -version` works on your `PATH`.

### 2. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Set `TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL` (plus `GEMINI_MODEL` for structured text extraction fallback), and `DATABASE_URL` (`postgresql+asyncpg://...` for Supabase PostgreSQL, or `sqlite+aiosqlite:///./dukaanledger.db` for local testing).

### 3. Run in Local Polling Mode or Webhook API Mode

Run Telegram long polling locally:

```powershell
python -m app.bot.telegram_handler
```

Or start the FastAPI webhook server:

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Check health:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

### 4. Run Tests, Linting, and Evaluation

```powershell
pytest -v
ruff check .
ruff format --check .
python -m scripts.run_evaluation --mode mock
```

## Docker

Run webhook API service:

```powershell
docker compose up --build
```

Run local polling worker via Docker Compose profile:

```powershell
docker compose --profile polling up --build bot-polling
```
