# DukaanLedger Architecture Overview

DukaanLedger is structured around strict separation of concerns so transport, AI inference, workflow orchestration, business rules, and database persistence can evolve and be tested independently.

## Layer Boundaries

1. **API Layer (`app/api/`)**: FastAPI application routes, health probes, and dependency injection providers (`app/api/dependencies.py`).
2. **Bot Layer (`app/bot/`)**: Telegram Bot API transport (`telegram_handler.py`), transport-agnostic routing (`message_router.py`), and multilingual readback formatting (`response_formatter.py`).
3. **AI Layer (`app/ai/`)**: Google GenAI / Gemini Live API client interface (`gemini_client.py`), audio preparation (`audio_processor.py`), prompt templates (`prompts/`), and structured extraction (`extraction_service.py`). This layer returns read-only drafts and never mutates the ledger directly.
4. **Workflow Layer (`app/workflows/`)**: Modular LangGraph orchestration (`ledger_workflow.py`, `states.py`) coordinating extraction, validation, readback, confirmation checks, and service calls.
5. **Service Layer (`app/services/`)**: Core business operations (`transaction_service.py`, `customer_service.py`, `ledger_service.py`, `confirmation_service.py`) guarded by explicit shopkeeper confirmation before persistence.
6. **Database Layer (`app/database/`)**: Async SQLAlchemy connection management (`connection.py`), declarative ORM base (`models.py`), and repository protocol interfaces (`repositories/base.py`) targeting Supabase PostgreSQL.
7. **Core & Schemas (`app/core/`, `app/schemas/`, `app/utils/`)**: Pydantic settings (`app/config.py`), structured JSON/console logging, constant-time webhook security helpers, exception hierarchy, typed Pydantic contracts, and pure helpers.

## Safety Invariant

AI extraction produces `TransactionDraft` candidates only. Persisting a `TransactionRecord` requires passing through `ConfirmationService` and `TransactionService` with an explicit `TransactionConfirmation(confirmed=True)` decision.
