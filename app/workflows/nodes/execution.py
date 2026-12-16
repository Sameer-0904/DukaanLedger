"""Execution workflow nodes for read-only ledger queries and confirmed commits."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.exceptions import (
    AmbiguousEntityError,
    ConfirmationExpiredError,
    ConfirmationRequiredError,
    EntityNotFoundError,
)
from app.schemas.customer import CustomerBase
from app.schemas.extraction import ExtractionIntent
from app.schemas.transaction import TransactionDraft, TransactionItem, TransactionType
from app.utils.date_parser import parse_month_range
from app.workflows.nodes.extraction import WorkflowDeps
from app.workflows.states import LedgerWorkflowState


async def ledger_query_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Execute read-only ledger queries or slash commands without mutating financial records."""
    shop_id = state["shop_id"]
    formatter = deps.response_formatter
    language = state.get("response_language")
    ref_date = state.get("reference_date") or date.today()

    if state.get("command_name"):
        cmd = state["command_name"]
        if cmd == "/start":
            return {
                "response_text": (
                    "Namaste! 🙏 DukaanLedger mein aapka swagat hai.\n"
                    "Aap Gujarati, Hindi ya English mein voice message ya text bhej sakte hain.\n"
                    "Example: 'Ramesh bhai ne 3 kilo chawal udhaar aapyu, 240 rupiya.'\n"
                    "Commands: /balance, /today, /customers, /history <name>, /cancel, /help"
                ),
                "show_confirmation_keyboard": False,
            }
        if cmd == "/help":
            return {
                "response_text": (
                    "📘 DukaanLedger Help:\n"
                    "• Voice/Text se udhaar, cash sale, payment, settlement likhein.\n"
                    "• Har entry save karne se pehle Confirm / Cancel poocha jayega.\n"
                    "• /balance [name] — Balance dekhein\n"
                    "• /today — Aaj ka hisab\n"
                    "• /customers — Sabhi customers\n"
                    "• /history <name> — Customer history\n"
                    "• /cancel — Pending entry cancel karein"
                ),
                "show_confirmation_keyboard": False,
            }
        if cmd == "/customers":
            customers = await deps.customer_service.list_customers(shop_id=shop_id)
            return {
                "response_text": formatter.format_customers_list(
                    customers=customers,
                    language=language,
                ),
                "show_confirmation_keyboard": False,
            }

    extraction = state["extraction"]
    intent = extraction.intent
    payload = state.get("validated_payload") or {}

    if intent == ExtractionIntent.CUSTOMER_BALANCE:
        balance = await deps.ledger_service.get_customer_balance(
            shop_id=shop_id,
            customer_id=UUID(payload["customer_id"]),
        )
        return {
            "response_text": formatter.format_balance_response(
                balance=balance,
                language=language,
            ),
            "show_confirmation_keyboard": False,
        }

    if intent == ExtractionIntent.ALL_BALANCES:
        balances = await deps.ledger_service.get_all_outstanding_balances(shop_id=shop_id)
        return {
            "response_text": formatter.format_all_balances(
                balances=balances,
                language=language,
            ),
            "show_confirmation_keyboard": False,
        }

    if intent == ExtractionIntent.TRANSACTION_HISTORY:
        entries = await deps.ledger_service.get_customer_history(
            shop_id=shop_id,
            customer_id=UUID(payload["customer_id"]),
            limit=15,
        )
        return {
            "response_text": formatter.format_history_response(
                customer_name=payload["customer_name"],
                entries=entries,
                language=language,
            ),
            "show_confirmation_keyboard": False,
        }

    if intent == ExtractionIntent.DAILY_SUMMARY:
        target_date = extraction.transaction_date or ref_date
        summary = await deps.report_service.get_daily_summary(
            shop_id=shop_id,
            target_date=target_date,
        )
        return {
            "response_text": formatter.format_daily_summary(
                summary=summary,
                language=language,
            ),
            "show_confirmation_keyboard": False,
        }

    if intent == ExtractionIntent.MONTHLY_SUMMARY:
        if extraction.summary_month:
            year, month, _, _ = parse_month_range(
                extraction.summary_month,
                reference_date=ref_date,
            )
        elif extraction.start_date:
            year, month = extraction.start_date.year, extraction.start_date.month
        else:
            year, month = ref_date.year, ref_date.month
        monthly = await deps.report_service.get_monthly_summary(
            shop_id=shop_id,
            year=year,
            month=month,
        )
        return {
            "response_text": formatter.format_monthly_summary(
                summary=monthly,
                language=language,
            ),
            "show_confirmation_keyboard": False,
        }

    if intent == ExtractionIntent.SEARCH_CUSTOMER:
        query_name = extraction.customer_name or ""
        res = await deps.customer_service.resolve_customer(shop_id=shop_id, name=query_name)
        if res.status == "not_found":
            msg = f"'{query_name}' naam ka koi customer nahi mila."
        else:
            matches = res.candidates or ([res.customer] if res.customer else [])
            msg = formatter.format_customers_list(customers=matches, language=language)
        return {"response_text": msg, "show_confirmation_keyboard": False}

    return {
        "response_text": formatter.format_unsupported_response(language=language),
        "show_confirmation_keyboard": False,
    }


async def execute_confirmation_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Commit or cancel an explicit pending confirmation atomically."""
    shop_id = state["shop_id"]
    chat_id = state["telegram_chat_id"]
    actor_id = state.get("actor_id") or chat_id
    decision = state.get("confirmation_decision", "cancel")
    target_id = state.get("target_confirmation_id")

    try:
        if decision == "cancel":
            cancelled = await deps.confirmation_service.cancel_pending(
                shop_id=shop_id,
                telegram_chat_id=chat_id,
                confirmation_id=target_id,
            )
            return {
                "pending_confirmation": cancelled,
                "response_text": (
                    "❌ Transaction cancel kar diya gaya hai. Ledger mein kuch save nahi hua."
                ),
                "show_confirmation_keyboard": False,
            }

        if target_id is not None:
            confirmed = await deps.confirmation_service.confirm_pending(
                shop_id=shop_id,
                telegram_chat_id=chat_id,
                confirmation_id=target_id,
            )
        else:
            confirmed = await deps.confirmation_service.confirm_single_from_text(
                shop_id=shop_id,
                telegram_chat_id=chat_id,
            )
    except (
        EntityNotFoundError,
        AmbiguousEntityError,
        ConfirmationExpiredError,
        ConfirmationRequiredError,
    ) as exc:
        return {
            "response_text": str(exc),
            "show_confirmation_keyboard": False,
        }

    action = confirmed.proposed_action
    data = confirmed.extracted_data
    tx_ids: list[UUID] = []

    if action == "create_customer":
        customer = await deps.customer_service.register_customer(
            shop_id=shop_id,
            customer=CustomerBase(
                customer_name=data["customer_name"],
                phone_number=data.get("phone_number"),
            ),
        )
        return {
            "pending_confirmation": confirmed,
            "response_text": f"✅ Naya customer '{customer.customer_name}' save ho gaya hai.",
            "show_confirmation_keyboard": False,
        }

    if action == "batch_transactions":
        drafts: list[TransactionDraft] = []
        for entry in data["entries"]:
            cust_uuid = await _resolve_or_create_customer(
                shop_id=shop_id,
                customer_id=entry.get("customer_id"),
                customer_name=entry.get("customer_name"),
                create_customer=bool(entry.get("create_customer")),
                deps=deps,
            )
            drafts.append(
                TransactionDraft(
                    customer_id=cust_uuid,
                    customer_name=entry.get("customer_name"),
                    spoken_customer_name=entry.get("spoken_customer_name"),
                    amount=Decimal(str(entry["amount"])),
                    transaction_type=TransactionType(entry["transaction_type"]),
                    items=[TransactionItem(**item) for item in (entry.get("items") or [])],
                    payment_scope=entry.get("payment_scope"),
                )
            )
        committed = await deps.transaction_service.commit_batch(
            shop_id=shop_id,
            confirmation=confirmed,
            drafts=drafts,
            actor_id=actor_id,
        )
        tx_ids = [rec.id for rec in committed]
        return {
            "pending_confirmation": confirmed,
            "committed_transaction_ids": tx_ids,
            "response_text": f"✅ {len(committed)} entries safaltapoorvak save ho gayi hain.",
            "show_confirmation_keyboard": False,
        }

    if action == ExtractionIntent.RECORD_SETTLEMENT.value:
        cust_uuid = UUID(data["customer_id"])
        committed = await deps.transaction_service.commit_settlement(
            shop_id=shop_id,
            confirmation=confirmed,
            customer_id=cust_uuid,
            settled_amount=Decimal(str(data["settled_amount"])),
            waived_amount=Decimal(str(data["waived_amount"])),
            actor_id=actor_id,
        )
        balance = await deps.ledger_service.get_customer_balance(
            shop_id=shop_id,
            customer_id=cust_uuid,
        )
        return {
            "pending_confirmation": confirmed,
            "committed_transaction_ids": [rec.id for rec in committed],
            "response_text": (
                f"✅ {data['customer_name']} ka settlement save ho gaya. "
                f"Naya baaki balance: ₹{balance.outstanding_balance}."
            ),
            "show_confirmation_keyboard": False,
        }

    if action == ExtractionIntent.CORRECT_TRANSACTION.value:
        updated = await deps.transaction_service.correct_transaction(
            shop_id=shop_id,
            confirmation=confirmed,
            target_transaction_id=UUID(data["target_transaction_id"]),
            new_amount=Decimal(str(data["new_amount"])),
            actor_id=actor_id,
        )
        return {
            "pending_confirmation": confirmed,
            "committed_transaction_ids": [updated.id],
            "response_text": (
                f"✅ {data['customer_name']} ki entry ₹{data['new_amount']} mein update ho gayi "
                f"(audit trail surakshit hai)."
            ),
            "show_confirmation_keyboard": False,
        }

    if action == ExtractionIntent.REVERSE_TRANSACTION.value:
        reversed_tx = await deps.transaction_service.reverse_transaction(
            shop_id=shop_id,
            confirmation=confirmed,
            target_transaction_id=UUID(data["target_transaction_id"]),
            actor_id=actor_id,
            reason=data.get("reason"),
        )
        return {
            "pending_confirmation": confirmed,
            "committed_transaction_ids": [reversed_tx.id],
            "response_text": (
                f"✅ {data['customer_name']} ki ₹{data['amount']} entry reverse kar di gayi hai "
                f"(audit trail surakshit hai)."
            ),
            "show_confirmation_keyboard": False,
        }

    # Standard single transaction commit
    cust_uuid = await _resolve_or_create_customer(
        shop_id=shop_id,
        customer_id=data.get("customer_id"),
        customer_name=data.get("customer_name"),
        create_customer=bool(data.get("create_customer")),
        deps=deps,
    )
    tx_dt = (
        datetime.fromisoformat(data["transaction_date"]) if data.get("transaction_date") else None
    )
    draft = TransactionDraft(
        customer_id=cust_uuid,
        customer_name=data.get("customer_name"),
        spoken_customer_name=data.get("spoken_customer_name"),
        amount=Decimal(str(data["amount"])),
        transaction_type=TransactionType(data["transaction_type"]),
        items=[TransactionItem(**item) for item in (data.get("items") or [])],
        description=data.get("description"),
        transaction_date=tx_dt,
        payment_scope=data.get("payment_scope"),
    )
    committed_tx = await deps.transaction_service.commit_draft(
        shop_id=shop_id,
        confirmation=confirmed,
        draft=draft,
        actor_id=actor_id,
    )

    balance_note = ""
    if cust_uuid is not None:
        balance = await deps.ledger_service.get_customer_balance(
            shop_id=shop_id,
            customer_id=cust_uuid,
        )
        balance_note = f" Ab total baaki: ₹{balance.outstanding_balance}."

    return {
        "pending_confirmation": confirmed,
        "committed_transaction_ids": [committed_tx.id],
        "response_text": f"✅ Ledger mein save ho gaya.{balance_note}",
        "show_confirmation_keyboard": False,
    }


async def _resolve_or_create_customer(
    *,
    shop_id: UUID,
    customer_id: str | None,
    customer_name: str | None,
    create_customer: bool,
    deps: WorkflowDeps,
) -> UUID | None:
    if customer_id:
        return UUID(customer_id)
    if create_customer and customer_name:
        res = await deps.customer_service.resolve_customer(shop_id=shop_id, name=customer_name)
        if res.status == "matched" and res.customer is not None:
            return res.customer.id
        created = await deps.customer_service.register_customer(
            shop_id=shop_id,
            customer=CustomerBase(customer_name=customer_name),
        )
        return created.id
    return None
