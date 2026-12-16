"""Transport-agnostic message router orchestrating DB transactions and LangGraph turns."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.ai.extraction_service import ExtractionServiceProtocol
from app.bot.response_formatter import ResponseFormatter, ResponseFormatterProtocol
from app.core.exceptions import RateLimitExceededError
from app.core.logging import get_logger
from app.core.security import InMemoryRateLimiter
from app.database.connection import DatabaseProtocol
from app.database.repositories import (
    SQLAlchemyAuditRepository,
    SQLAlchemyConfirmationRepository,
    SQLAlchemyCustomerRepository,
    SQLAlchemyShopRepository,
    SQLAlchemyTransactionRepository,
    SQLAlchemyUpdateRepository,
)
from app.schemas.conversation import IncomingMessage
from app.services.confirmation_service import ConfirmationService
from app.services.customer_service import CustomerService
from app.services.ledger_service import LedgerService
from app.services.report_service import ReportService
from app.services.transaction_service import TransactionService
from app.workflows.ledger_workflow import LedgerWorkflow
from app.workflows.nodes.extraction import WorkflowDeps
from app.workflows.states import LedgerWorkflowState

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RoutedReply:
    """Result returned by MessageRouter for delivery back to Telegram or tests."""

    text: str
    confirmation_id: UUID | None = None
    show_confirmation_keyboard: bool = False
    language: str = "mixed"
    duplicate: bool = False


@runtime_checkable
class MessageRouterProtocol(Protocol):
    """Protocol for routing incoming shopkeeper messages through DukaanLedger."""

    async def route_message(
        self,
        message: IncomingMessage,
        *,
        reference_date: date | None = None,
    ) -> RoutedReply:
        """Process a normalized incoming message and return a formatted reply."""
        ...


class MessageRouter:
    """Coordinates idempotency, shop isolation, LangGraph execution, and DB commits."""

    def __init__(
        self,
        *,
        database: DatabaseProtocol,
        extraction_service: ExtractionServiceProtocol,
        response_formatter: ResponseFormatterProtocol | None = None,
        rate_limiter: InMemoryRateLimiter | None = None,
        confirmation_ttl_seconds: int = 300,
    ) -> None:
        self._database = database
        self._extraction_service = extraction_service
        self._response_formatter = response_formatter or ResponseFormatter()
        self._rate_limiter = rate_limiter or InMemoryRateLimiter()
        self._confirmation_ttl_seconds = confirmation_ttl_seconds

    async def route_message(
        self,
        message: IncomingMessage,
        *,
        reference_date: date | None = None,
    ) -> RoutedReply:
        """Execute a complete shopkeeper turn inside an atomic database session."""
        if not self._rate_limiter.allow(message.chat_id):
            raise RateLimitExceededError(
                "Bahut zyada messages ek saath aaye hain. Kripya thodi der baad koshish karein."
            )

        async with self._database.session() as session:
            update_repo = SQLAlchemyUpdateRepository(session)
            if message.update_id is not None:
                claimed = await update_repo.claim_update(
                    update_id=message.update_id,
                    telegram_chat_id=message.chat_id,
                )
                if not claimed:
                    logger.info(
                        "Ignored duplicate Telegram update",
                        extra={"update_id": message.update_id, "chat_id": message.chat_id},
                    )
                    return RoutedReply(text="", duplicate=True)

            shop_repo = SQLAlchemyShopRepository(session)
            shop = await shop_repo.get_or_create_by_chat_id(
                telegram_chat_id=message.chat_id,
                default_shop_name=f"Shop-{message.chat_id}",
            )

            customer_repo = SQLAlchemyCustomerRepository(session)
            transaction_repo = SQLAlchemyTransactionRepository(session)
            confirmation_repo = SQLAlchemyConfirmationRepository(session)
            audit_repo = SQLAlchemyAuditRepository(session)

            deps = WorkflowDeps(
                extraction_service=self._extraction_service,
                customer_service=CustomerService(customer_repository=customer_repo),
                ledger_service=LedgerService(
                    transaction_repository=transaction_repo,
                    customer_repository=customer_repo,
                ),
                report_service=ReportService(transaction_repository=transaction_repo),
                confirmation_service=ConfirmationService(confirmation_repository=confirmation_repo),
                transaction_service=TransactionService(
                    transaction_repository=transaction_repo,
                    audit_repository=audit_repo,
                ),
                transaction_repository=transaction_repo,
                response_formatter=self._response_formatter,
            )

            workflow = LedgerWorkflow(deps=deps)
            initial_state: LedgerWorkflowState = {
                "shop_id": shop.id,
                "telegram_chat_id": message.chat_id,
                "actor_id": message.user_id,
                "reference_date": reference_date or date.today(),
                "confirmation_ttl_seconds": self._confirmation_ttl_seconds,
                "incoming_message": message,
            }

            final_state = await workflow.run_turn(initial_state)

            pending_record = final_state.get("pending_confirmation")
            await update_repo.save_conversation_state(
                shop_id=shop.id,
                telegram_chat_id=message.chat_id,
                state_payload={
                    "last_message_id": message.message_id,
                    "last_route": final_state.get("route"),
                    "last_confirmation_id": str(pending_record.id) if pending_record else None,
                    "updated_at": datetime.now(UTC).isoformat(),
                },
            )
            await session.commit()

            return RoutedReply(
                text=final_state.get("response_text") or "Done.",
                confirmation_id=pending_record.id if pending_record else None,
                show_confirmation_keyboard=bool(final_state.get("show_confirmation_keyboard")),
                language=final_state.get("response_language") or shop.preferred_language,
                duplicate=False,
            )
