# DukaanLedger

A multilingual, voice-first digital udhaar (credit/debt) ledger for small Indian shopkeepers, built with FastAPI, Telegram Bot API, Google Gemini Live API, LangGraph, and Supabase PostgreSQL.

> **Current Status:** Initial foundation and modular architecture scaffold. Core configuration, FastAPI health endpoint, structured logging, Pydantic contracts, protocol interfaces, Docker setup, Pytest, and Ruff are configured. Full Telegram, Gemini Live, LangGraph, and database implementations will be added in subsequent phases.

## Architecture Principles

- **Strict Layer Separation**: Telegram transport (`app/bot`), Gemini AI extraction (`app/ai`), workflow orchestration (`app/workflows`), business services (`app/services`), and persistence (`app/database`) communicate through typed Python `Protocol` interfaces and Pydantic schemas.
- **No Direct AI Writes**: AI extraction produces unconfirmed `TransactionDraft` proposals only and has no access to database repositories.
- **Explicit Confirmation Gate**: Transactions require an explicit `TransactionConfirmation(confirmed=True)` before `TransactionService` commits to the ledger.
- **Testable Without External Credentials**: Configuration, FastAPI routes, and service interfaces operate cleanly without live Telegram, Gemini, or Supabase credentials.

## Project Structure

```text
├── app/
│   ├── main.py                  # FastAPI app factory and lifespan
│   ├── config.py                # Pydantic Settings configuration
│   ├── api/                     # FastAPI routes and dependency injection
│   ├── bot/                     # Telegram transport, routing, and formatting interfaces
│   ├── core/                    # Exceptions, structured logging, security helpers
│   ├── ai/                      # Gemini Live client, audio prep, extraction interfaces
│   ├── schemas/                 # Pydantic contracts (drafts, ledger, conversation)
│   ├── workflows/               # Modular LangGraph state and workflow interfaces
│   ├── services/                # Business services and confirmation gate
│   ├── database/                # SQLAlchemy async manager, ORM base, repositories
│   └── utils/                   # Audio, language, and date helper stubs
├── tests/
│   ├── conftest.py              # Shared pytest fixtures
│   ├── unit/                    # Fast isolated unit tests
│   ├── integration/             # Module integration tests
│   └── evaluation/              # Extraction evaluation scaffold and metrics
├── scripts/                     # Operational and maintenance scripts
├── docs/                        # Architecture documentation
├── .env.example                 # Environment variable template
├── Dockerfile                   # Production container definition
├── docker-compose.yml           # Local container orchestration
├── pyproject.toml               # Project metadata, Pytest, and Ruff config
└── requirements.txt             # Runtime Python dependencies
```

See [docs/architecture.md](docs/architecture.md) for layer boundaries and data-flow invariants.

## Local Setup

### Prerequisites

- Python 3.11+
- `pip` or `uv`
- Docker (optional, for containerized runs)

### 1. Create a virtual environment and install dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Or with `uv`:

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
uv pip install --python .venv\Scripts\python.exe pytest pytest-asyncio httpx ruff
```

### 2. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Fill in `.env` when integrating Telegram, Gemini, or Supabase PostgreSQL. Running the API health endpoint and unit tests works without external credentials.

### 3. Run the FastAPI server

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Verify the health endpoint:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

### 4. Run tests and linting

```powershell
pytest
ruff check .
ruff format --check .
```

## Docker

Build and run with Docker Compose:

```powershell
docker compose up --build
```
