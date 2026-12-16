"""Transaction execution service enforcing confirmation, idempotency, and audit trails."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from app.core.exceptions import ConfirmationRequiredError, EntityNotFoundError, ValidationError
from app.database.repositories.base import (
    AuditRepositoryProtocol,
    TransactionRepositoryProtocol,
)
from app.schemas.conversation import ConfirmationStatus, PendingConfirmationRecord
from app.schemas.transaction import (
    TransactionDraft,
    TransactionRecord,
    TransactionStatus,
    TransactionType,
)


def _tx_snapshot(record: TransactionRecord) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "shop_id": str(record.shop_id),
        "customer_id": str(record.customer_id) if record.customer_id else None,
        "transaction_type": record.transaction_type.value,
        "amount": str(record.amount),
        "status": record.status.value,
        "transaction_date": record.transaction_date.isoformat(),
        "description": record.description,
    }


@runtime_checkable
class TransactionServiceProtocol(Protocol):
    """Protocol for committing confirmed financial operations with audit logs."""

    async def commit_draft(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        draft: TransactionDraft,
        actor_id: str,
        source: str = "telegram",
        idempotency_key: str | None = None,
    ) -> TransactionRecord:
        """Persist a single confirmed transaction and audit entry."""
        ...

    async def commit_settlement(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        customer_id: UUID,
        settled_amount: Decimal,
        waived_amount: Decimal,
        actor_id: str,
        description: str | None = None,
        source: str = "telegram",
        idempotency_prefix: str | None = None,
    ) -> list[TransactionRecord]:
        """Atomically record payment and settlement waiver entries with audit trail."""
        ...

    async def commit_batch(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        drafts: list[TransactionDraft],
        actor_id: str,
        source: str = "telegram",
    ) -> list[TransactionRecord]:
        """Persist multiple confirmed transactions atomically."""
        ...

    async def correct_transaction(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        target_transaction_id: UUID,
        new_amount: Decimal,
        actor_id: str,
        new_description: str | None = None,
        source: str = "telegram",
    ) -> TransactionRecord:
        """Preserve original transaction as corrected, create active replacement, and audit."""
        ...

    async def reverse_transaction(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        target_transaction_id: UUID,
        actor_id: str,
        reason: str | None = None,
    ) -> TransactionRecord:
        """Preserve original transaction as reversed and record audit trail."""
        ...


class TransactionService:
    """Financial transaction executor guarded by confirmed PendingConfirmation records."""

    def __init__(
        self,
        *,
        transaction_repository: TransactionRepositoryProtocol,
        audit_repository: AuditRepositoryProtocol,
    ) -> None:
        self._transaction_repository = transaction_repository
        self._audit_repository = audit_repository

    def _require_confirmed_gate(
        self, confirmation: PendingConfirmationRecord, shop_id: UUID
    ) -> None:
        if confirmation.shop_id != shop_id:
            raise ConfirmationRequiredError("Confirmation does not belong to this shop.")
        if confirmation.status != ConfirmationStatus.CONFIRMED:
            raise ConfirmationRequiredError(
                "Transaction cannot be committed without explicit shopkeeper confirmation."
            )

    async def commit_draft(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        draft: TransactionDraft,
        actor_id: str,
        source: str = "telegram",
        idempotency_key: str | None = None,
    ) -> TransactionRecord:
        """Commit a confirmed credit sale, cash sale, payment, or adjustment."""
        self._require_confirmed_gate(confirmation, shop_id)

        if draft.amount <= Decimal("0"):
            raise ValidationError("Transaction amount must be positive.")

        if (
            draft.transaction_type
            in {
                TransactionType.CREDIT_SALE,
                TransactionType.PAYMENT,
                TransactionType.SETTLEMENT,
            }
            and draft.customer_id is None
        ):
            raise ValidationError(
                f"{draft.transaction_type.value} requires a resolved customer_id."
            )

        effective_key = idempotency_key or f"conf:{confirmation.id}:0"
        existing = await self._transaction_repository.get_by_idempotency_key(
            shop_id=shop_id,
            idempotency_key=effective_key,
        )
        if existing is not None:
            return existing

        items_payload: dict[str, Any] | list[dict[str, Any]] | None = None
        if draft.items:
            items_payload = [item.model_dump(mode="json") for item in draft.items]
        elif draft.transaction_type == TransactionType.ADJUSTMENT and draft.adjustment_direction:
            items_payload = {"direction": draft.adjustment_direction}

        record = await self._transaction_repository.create(
            shop_id=shop_id,
            customer_id=draft.customer_id,
            transaction_type=draft.transaction_type,
            amount=draft.amount.quantize(Decimal("0.01")),
            description=draft.description,
            items=items_payload,
            transaction_date=draft.transaction_date or datetime.now(UTC),
            created_by=actor_id,
            source=source,
            idempotency_key=effective_key,
            status=TransactionStatus.ACTIVE,
        )
        await self._audit_repository.record_event(
            shop_id=shop_id,
            transaction_id=record.id,
            action="create",
            previous_data=None,
            new_data=_tx_snapshot(record),
            performed_by=actor_id,
        )
        return record

    async def commit_settlement(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        customer_id: UUID,
        settled_amount: Decimal,
        waived_amount: Decimal,
        actor_id: str,
        description: str | None = None,
        source: str = "telegram",
        idempotency_prefix: str | None = None,
    ) -> list[TransactionRecord]:
        """Record negotiated debt settlement (collected payment + waived reduction)."""
        self._require_confirmed_gate(confirmation, shop_id)
        if settled_amount <= Decimal("0") and waived_amount <= Decimal("0"):
            raise ValidationError("Settlement must have positive settled or waived amount.")

        prefix = idempotency_prefix or f"conf:{confirmation.id}"
        now = datetime.now(UTC)
        created: list[TransactionRecord] = []

        if settled_amount > Decimal("0"):
            payment_key = f"{prefix}:settlement_payment"
            existing_pay = await self._transaction_repository.get_by_idempotency_key(
                shop_id=shop_id,
                idempotency_key=payment_key,
            )
            if existing_pay is not None:
                created.append(existing_pay)
            else:
                payment_tx = await self._transaction_repository.create(
                    shop_id=shop_id,
                    customer_id=customer_id,
                    transaction_type=TransactionType.PAYMENT,
                    amount=settled_amount.quantize(Decimal("0.01")),
                    description=description or "Negotiated debt settlement payment",
                    items={"settlement_component": "collected"},
                    transaction_date=now,
                    created_by=actor_id,
                    source=source,
                    idempotency_key=payment_key,
                )
                await self._audit_repository.record_event(
                    shop_id=shop_id,
                    transaction_id=payment_tx.id,
                    action="settle_payment",
                    previous_data=None,
                    new_data=_tx_snapshot(payment_tx),
                    performed_by=actor_id,
                )
                created.append(payment_tx)

        if waived_amount > Decimal("0"):
            waiver_key = f"{prefix}:settlement_waiver"
            existing_waiver = await self._transaction_repository.get_by_idempotency_key(
                shop_id=shop_id,
                idempotency_key=waiver_key,
            )
            if existing_waiver is not None:
                created.append(existing_waiver)
            else:
                waiver_tx = await self._transaction_repository.create(
                    shop_id=shop_id,
                    customer_id=customer_id,
                    transaction_type=TransactionType.SETTLEMENT,
                    amount=waived_amount.quantize(Decimal("0.01")),
                    description=description or "Negotiated debt settlement waiver",
                    items={"settlement_component": "waived"},
                    transaction_date=now,
                    created_by=actor_id,
                    source=source,
                    idempotency_key=waiver_key,
                )
                await self._audit_repository.record_event(
                    shop_id=shop_id,
                    transaction_id=waiver_tx.id,
                    action="settle_waiver",
                    previous_data=None,
                    new_data=_tx_snapshot(waiver_tx),
                    performed_by=actor_id,
                )
                created.append(waiver_tx)

        return created

    async def commit_batch(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        drafts: list[TransactionDraft],
        actor_id: str,
        source: str = "telegram",
    ) -> list[TransactionRecord]:
        """Persist multiple confirmed transactions atomically within the session."""
        self._require_confirmed_gate(confirmation, shop_id)
        if not drafts:
            raise ValidationError("Batch cannot be empty.")

        records: list[TransactionRecord] = []
        for idx, draft in enumerate(drafts):
            record = await self.commit_draft(
                shop_id=shop_id,
                confirmation=confirmation,
                draft=draft,
                actor_id=actor_id,
                source=source,
                idempotency_key=f"conf:{confirmation.id}:{idx}",
            )
            records.append(record)
        return records

    async def correct_transaction(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        target_transaction_id: UUID,
        new_amount: Decimal,
        actor_id: str,
        new_description: str | None = None,
        source: str = "telegram",
    ) -> TransactionRecord:
        """Preserve the original transaction as `corrected` and insert an active replacement."""
        self._require_confirmed_gate(confirmation, shop_id)
        if new_amount <= Decimal("0"):
            raise ValidationError("Corrected amount must be greater than zero.")

        original = await self._transaction_repository.get_by_id(
            shop_id=shop_id,
            transaction_id=target_transaction_id,
        )
        if original is None:
            raise EntityNotFoundError("Target transaction not found for correction.")
        if original.status != TransactionStatus.ACTIVE:
            raise ValidationError(
                f"Cannot correct transaction in status '{original.status.value}'."
            )

        previous_snapshot = _tx_snapshot(original)
        updated_original = await self._transaction_repository.update_status(
            shop_id=shop_id,
            transaction_id=original.id,
            new_status=TransactionStatus.CORRECTED,
        )
        await self._audit_repository.record_event(
            shop_id=shop_id,
            transaction_id=original.id,
            action="correct_supersede",
            previous_data=previous_snapshot,
            new_data=_tx_snapshot(updated_original),
            performed_by=actor_id,
        )

        replacement = await self._transaction_repository.create(
            shop_id=shop_id,
            customer_id=original.customer_id,
            transaction_type=original.transaction_type,
            amount=new_amount.quantize(Decimal("0.01")),
            description=new_description or original.description,
            items={
                "corrected_from_transaction_id": str(original.id),
                "original_items": original.items,
            },
            transaction_date=original.transaction_date,
            created_by=actor_id,
            source=source,
            idempotency_key=f"conf:{confirmation.id}:correction",
            status=TransactionStatus.ACTIVE,
        )
        await self._audit_repository.record_event(
            shop_id=shop_id,
            transaction_id=replacement.id,
            action="correct_create",
            previous_data=previous_snapshot,
            new_data=_tx_snapshot(replacement),
            performed_by=actor_id,
        )
        return replacement

    async def reverse_transaction(
        self,
        *,
        shop_id: UUID,
        confirmation: PendingConfirmationRecord,
        target_transaction_id: UUID,
        actor_id: str,
        reason: str | None = None,
    ) -> TransactionRecord:
        """Preserve the original transaction as `reversed` and append an audit log entry."""
        self._require_confirmed_gate(confirmation, shop_id)

        original = await self._transaction_repository.get_by_id(
            shop_id=shop_id,
            transaction_id=target_transaction_id,
        )
        if original is None:
            raise EntityNotFoundError("Target transaction not found for reversal.")
        if original.status != TransactionStatus.ACTIVE:
            raise ValidationError(
                f"Cannot reverse transaction in status '{original.status.value}'."
            )

        previous_snapshot = _tx_snapshot(original)
        reversed_record = await self._transaction_repository.update_status(
            shop_id=shop_id,
            transaction_id=original.id,
            new_status=TransactionStatus.REVERSED,
        )
        new_snapshot = _tx_snapshot(reversed_record)
        if reason:
            new_snapshot["reason"] = reason

        await self._audit_repository.record_event(
            shop_id=shop_id,
            transaction_id=original.id,
            action="reverse",
            previous_data=previous_snapshot,
            new_data=new_snapshot,
            performed_by=actor_id,
        )
        return reversed_record
