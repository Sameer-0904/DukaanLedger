# DukaanLedger Setup & Deployment Guide

## 1. Create a Telegram Bot via BotFather

1. Open Telegram and message `@BotFather`.
2. Send `/newbot`, choose a display name (e.g., `DukaanLedger`), and choose a username ending in `bot` (e.g., `dukaanledger_shop_bot`).
3. Copy the HTTP API token into `TELEGRAM_BOT_TOKEN` in `.env` (never commit `.env` or log the token).
4. Optional: Configure bot commands in `@BotFather` via `/setcommands`:
   - `start - Welcome and quick examples`
   - `help - Show usage instructions`
   - `balance - Check customer or all outstanding balances`
   - `customers - List registered customers`
   - `today - Show today's sales and collections`
   - `history - Show customer transaction history`
   - `cancel - Cancel pending confirmation`

## 2. Local Development (Long Polling Mode)

Polling mode lets you test voice and text messages locally without deploying a public HTTPS webhook:

1. Copy `.env.example` to `.env` and set `TELEGRAM_MODE=polling`, `TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL` (and `GEMINI_MODEL` for structured text extraction fallback), and `DATABASE_URL` (e.g., Supabase PostgreSQL `postgresql+asyncpg://...` or local SQLite `sqlite+aiosqlite:///./dukaanledger.db` for quick local trials).
2. Ensure `ffmpeg` is installed on `PATH`.
3. Start the polling bot:

```powershell
.venv\Scripts\python.exe -m app.bot.telegram_handler
```

4. Optionally run the FastAPI API server in parallel for health checks:

```powershell
.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

## 3. Production Deployment (Docker + Render + Supabase)

1. **Database**: Create a free Supabase project, run [001_initial_schema.sql](file:///c:/Users/HP/OneDrive/Desktop/DukaanLedger/app/database/migrations/001_initial_schema.sql) in the SQL Editor, and copy the pooled PostgreSQL URI using the `postgresql+asyncpg://` prefix into `DATABASE_URL`.
2. **Host (Render Docker Web Service)**:
   - Create a Web Service pointing to this repository using the [Dockerfile](file:///c:/Users/HP/OneDrive/Desktop/DukaanLedger/Dockerfile) (which installs Python 3.11 and `ffmpeg`).
   - Set **Health Check Path** to `/health`.
   - Set environment variables: `ENVIRONMENT=production`, `TELEGRAM_MODE=webhook`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (strong random string), `TELEGRAM_WEBHOOK_URL=https://<your-render-service>.onrender.com/webhooks/telegram`, `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL`, `GEMINI_MODEL`, `DATABASE_URL`, `LOG_LEVEL=INFO`.
3. **Register the Telegram Webhook**:

```powershell
.venv\Scripts\python.exe -m scripts.setup_webhook set
.venv\Scripts\python.exe -m scripts.setup_webhook info
```

## 4. Free-Tier & Operational Limitations

- **Render Free Tier**: Spins down after inactivity; cold starts can delay the first incoming webhook beyond Telegram's short timeout, causing Telegram to retry (handled safely via `processed_updates` idempotency, though cold-start latency still affects UX).
- **In-Memory Rate Limiter**: `InMemoryRateLimiter` resets on container restart and is per-worker rather than distributed across multiple replicas.
- **No Scheduled Background Jobs**: Daily/monthly reports are generated on demand when requested; automatic scheduled WhatsApp/Telegram reminder notifications are not implemented.
- **Audio Retention & Size Limits**: Raw voice notes are processed in memory and not stored persistently; clips larger than `MAX_AUDIO_FILE_SIZE_BYTES` (default 5 MB) or longer than `MAX_AUDIO_DURATION_SECONDS` (default 60s) are rejected.
- **API Quotas**: Gemini Free Tier / Live API concurrent session limits and Supabase free-tier connection/storage caps apply.

## 5. Real-User Testing Checklist

- [ ] `/start` registers the shop isolated to your `telegram_chat_id`.
- [ ] Send voice note: *"Ramesh bhai ne 3 kilo chawal udhaar aapyu, 240 rupiya."* -> Verify preview + Confirm/Cancel buttons appear and DB transaction count is still 0.
- [ ] Tap **Confirm** -> Verify saved confirmation + updated ₹240 balance.
- [ ] Send *"Ramesh ka kitna baaki hai?"* -> Verify ₹240 response without creating any DB write.
- [ ] Send *"Ramesh ne 100 rupaye diye."* -> Confirm -> Verify balance drops to ₹140.
- [ ] Send *"Mukesh ko 2 kilo shakkar udhaar diya."* (no amount) -> Verify clarification prompt and zero DB write.
- [ ] Send an entry and tap **Cancel** -> Verify draft discarded and balance unchanged.
- [ ] Test `/today`, `/balance`, `/customers`, `/history Ramesh`, and `/cancel`.
