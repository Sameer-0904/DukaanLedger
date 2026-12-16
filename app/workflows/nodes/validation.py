"""Schema validation and business validation workflow nodes."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.schemas.extraction import ExtractionIntent, LedgerExtractionOutput
from app.schemas.transaction import TransactionRecord, TransactionStatus, TransactionType
from app.utils.date_parser import parse_month_range
from app.utils.language import normalize_customer_name
from app.workflows.nodes.extraction import WorkflowDeps, build_command_extraction
from app.workflows.states import LedgerWorkflowState

_IST = timezone(timedelta(hours=5, minutes=30))


async def schema_validation_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Validate slash command conversion or extracted schema completeness."""
    if state.get("route") in {"clarification", "error", "confirmation_decision"}:
        return {}

    if state.get("route") == "command_query":
        cmd = state.get("command_name", "")
        arg = state.get("command_arg")
        if cmd in {"/start", "/help", "/customers"}:
            return {"route": "ledger_query"}
        if cmd == "/history" and not arg:
            return {
                "route": "clarification",
                "clarification_message": (
                    "Kripya customer ka naam likhein: `/history <customer_name>`"
                ),
            }
        mapped = build_command_extraction(cmd, arg)
        if mapped is not None:
            return {"extraction": mapped, "route": "extract"}
        return {
            "route": "clarification",
            "clarification_message": deps.response_formatter.format_unsupported_response(),
        }

    extraction = state.get("extraction")
    if extraction is None:
        return {
            "route": "error",
            "error_message": "Extraction output missing.",
        }

    if extraction.intent == ExtractionIntent.CANCEL_CONFIRMATION:
        return {
            "route": "confirmation_decision",
            "confirmation_decision": "cancel",
            "target_confirmation_id": None,
        }

    if extraction.intent == ExtractionIntent.UNSUPPORTED:
        return {
            "route": "clarification",
            "clarification_message": deps.response_formatter.format_unsupported_response(
                language=extraction.language
            ),
        }

    if extraction.intent == ExtractionIntent.CLARIFICATION or extraction.requires_clarification:
        question = extraction.clarification_question or _default_missing_prompt(extraction)
        return {
            "route": "clarification",
            "clarification_message": question,
        }

    return {}


async def business_validation_node(
    state: LedgerWorkflowState,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    """Validate business invariants, customer ambiguity, and target transaction lookup."""
    if state.get("route") in {
        "clarification",
        "error",
        "confirmation_decision",
        "ledger_query",
    }:
        return {}

    extraction = state["extraction"]
    shop_id = state["shop_id"]
    ref_date = state.get("reference_date") or date.today()
    intent = extraction.intent

    # 1. Read-only queries
    if intent in {
        ExtractionIntent.ALL_BALANCES,
        ExtractionIntent.DAILY_SUMMARY,
        ExtractionIntent.MONTHLY_SUMMARY,
        ExtractionIntent.SEARCH_CUSTOMER,
    }:
        if intent == ExtractionIntent.MONTHLY_SUMMARY and extraction.summary_month:
            try:
                parse_month_range(extraction.summary_month, reference_date=ref_date)
            except ValueError:
                return {
                    "route": "clarification",
                    "clarification_message": (
                        "Kaunse mahine ka summary chahiye? Kripya month aur year batayein."
                    ),
                }
        return {"route": "ledger_query"}

    if intent in {ExtractionIntent.CUSTOMER_BALANCE, ExtractionIntent.TRANSACTION_HISTORY}:
        if not extraction.customer_name:
            return {
                "route": "clarification",
                "clarification_message": "Kaunse customer ka hisab dekhna hai? Naam batayein.",
            }
        resolution = await deps.customer_service.resolve_customer(
            shop_id=shop_id,
            name=extraction.customer_name,
        )
        if resolution.status == "not_found":
            return {
                "route": "clarification",
                "clarification_message": (
                    f"'{extraction.customer_name}' naam ka koi customer nahi mila."
                ),
            }
        if resolution.status == "ambiguous":
            names = ", ".join(c.customer_name for c in (resolution.candidates or []))
            return {
                "route": "clarification",
                "clarification_message": (
                    f"'{extraction.customer_name}' se milte hue multiple customers mile: {names}. "
                    f"Kripya poora naam batayein."
                ),
            }
        assert resolution.customer is not None
        return {
            "route": "ledger_query",
            "validated_payload": {
                "customer_id": str(resolution.customer.id),
                "customer_name": resolution.customer.customer_name,
            },
        }

    # 2. Batch entries (multiple customers)
    if extraction.batch_entries:
        validated_entries: list[dict[str, Any]] = []
        for idx, entry in enumerate(extraction.batch_entries, start=1):
            if entry.amount is None or entry.amount <= Decimal("0"):
                return {
                    "route": "clarification",
                    "clarification_message": (
                        f"Entry #{idx} ({entry.customer_name or 'customer'}) ka amount clear nahi "
                        "hai. Kripya exact amount batayein."
                    ),
                }
            cust_id: str | None = None
            cust_name = entry.customer_name
            create_cust = False
            if entry.transaction_type != "cash_sale":
                if not cust_name:
                    return {
                        "route": "clarification",
                        "clarification_message": f"Entry #{idx} ke liye customer ka naam batayein.",
                    }
                res = await deps.customer_service.resolve_customer(shop_id=shop_id, name=cust_name)
                if res.status == "ambiguous":
                    names = ", ".join(c.customer_name for c in (res.candidates or []))
                    return {
                        "route": "clarification",
                        "clarification_message": (
                            f"'{cust_name}' ke multiple customers mile: {names}. Kaunsa customer?"
                        ),
                    }
                if res.status == "matched" and res.customer is not None:
                    cust_id = str(res.customer.id)
                    cust_name = res.customer.customer_name
                else:
                    cust_name = (
                        normalize_customer_name(cust_name).title()
                        if normalize_customer_name(cust_name)
                        else cust_name
                    )
                    create_cust = True
            validated_entries.append(
                {
                    "customer_id": cust_id,
                    "customer_name": cust_name,
                    "spoken_customer_name": entry.spoken_customer_name or entry.customer_name,
                    "create_customer": create_cust,
                    "transaction_type": entry.transaction_type,
                    "amount": str(entry.amount),
                    "items": [i.model_dump(mode="json") for i in entry.items],
                    "payment_scope": entry.payment_scope,
                }
            )
        return {
            "route": "pending_confirmation",
            "validated_action": "batch_transactions",
            "validated_payload": {"entries": validated_entries},
        }

    # 3. Customer creation
    if intent == ExtractionIntent.CREATE_CUSTOMER:
        if not extraction.customer_name:
            return {
                "route": "clarification",
                "clarification_message": "Naye customer ka naam batayein.",
            }
        existing = await deps.customer_service.resolve_customer(
            shop_id=shop_id,
            name=extraction.customer_name,
        )
        if existing.status == "matched" and existing.customer is not None:
            return {
                "route": "clarification",
                "clarification_message": (
                    f"Customer '{existing.customer.customer_name}' pehle se registered hai."
                ),
            }
        return {
            "route": "pending_confirmation",
            "validated_action": "create_customer",
            "validated_payload": {
                "customer_name": extraction.customer_name.strip(),
                "phone_number": extraction.phone_number,
            },
        }

    # 4. Corrections and Reversals (require existing customer + existing active transaction)
    if intent in {ExtractionIntent.CORRECT_TRANSACTION, ExtractionIntent.REVERSE_TRANSACTION}:
        return await _validate_modification_target(
            shop_id=shop_id,
            extraction=extraction,
            deps=deps,
        )

    # 5. Debt Settlement (requires existing customer + valid amounts)
    if intent == ExtractionIntent.RECORD_SETTLEMENT:
        return await _validate_settlement(
            shop_id=shop_id,
            extraction=extraction,
            deps=deps,
        )

    # 6. Standard single write: credit_sale / cash_sale / payment
    if extraction.amount is None or extraction.amount <= Decimal("0"):
        return {
            "route": "clarification",
            "clarification_message": (
                f"{extraction.customer_name or 'Transaction'} ke liye exact amount kitna hai?"
            ),
        }

    tx_type_map = {
        ExtractionIntent.RECORD_CREDIT: TransactionType.CREDIT_SALE.value,
        ExtractionIntent.RECORD_CASH_SALE: TransactionType.CASH_SALE.value,
        ExtractionIntent.RECORD_PAYMENT: TransactionType.PAYMENT.value,
    }
    tx_type = tx_type_map.get(intent)
    if tx_type is None:
        return {
            "route": "clarification",
            "clarification_message": deps.response_formatter.format_unsupported_response(
                language=extraction.language
            ),
        }

    customer_id: str | None = None
    display_name = extraction.customer_name
    create_customer = False
    if extraction.customer_name:
        res = await deps.customer_service.resolve_customer(
            shop_id=shop_id,
            name=extraction.customer_name,
        )
        if res.status == "ambiguous":
            names = ", ".join(c.customer_name for c in (res.candidates or []))
            return {
                "route": "clarification",
                "clarification_message": (
                    f"'{extraction.customer_name}' naam ke multiple customers mile: {names}. "
                    f"Kaunse customer ke liye entry likhni hai?"
                ),
            }
        if res.status == "matched" and res.customer is not None:
            customer_id = str(res.customer.id)
            display_name = res.customer.customer_name
        elif tx_type != TransactionType.CASH_SALE.value:
            normalized_title = normalize_customer_name(extraction.customer_name).title()
            display_name = normalized_title or extraction.customer_name
            create_customer = True
    elif tx_type != TransactionType.CASH_SALE.value:
        return {
            "route": "clarification",
            "clarification_message": "Kripya customer ka naam batayein.",
        }

    return {
        "route": "pending_confirmation",
        "validated_action": intent.value,
        "validated_payload": {
            "customer_id": customer_id,
            "customer_name": display_name,
            "spoken_customer_name": extraction.customer_name,
            "create_customer": create_customer,
            "transaction_type": tx_type,
            "amount": str(extraction.amount),
            "items": [item.model_dump(mode="json") for item in extraction.items],
            "transaction_date": (
                datetime.combine(
                    extraction.transaction_date, datetime.min.time(), tzinfo=_IST
                ).isoformat()
                if extraction.transaction_date
                else None
            ),
            "payment_scope": extraction.payment_scope,
            "description": extraction.transcript,
        },
    }


async def _validate_settlement(
    *,
    shop_id: UUID,
    extraction: LedgerExtractionOutput,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    if not extraction.customer_name:
        return {
            "route": "clarification",
            "clarification_message": "Kaunse customer ka hisab settle karna hai?",
        }
    res = await deps.customer_service.resolve_customer(
        shop_id=shop_id,
        name=extraction.customer_name,
    )
    if res.status == "not_found":
        return {
            "route": "clarification",
            "clarification_message": f"Customer '{extraction.customer_name}' nahi mila.",
        }
    if res.status == "ambiguous":
        names = ", ".join(c.customer_name for c in (res.candidates or []))
        return {
            "route": "clarification",
            "clarification_message": f"Multiple customers matched: {names}. Kaunsa customer?",
        }
    assert res.customer is not None
    balance = await deps.ledger_service.get_customer_balance(
        shop_id=shop_id,
        customer_id=res.customer.id,
    )
    settled = extraction.settled_amount or extraction.amount
    if settled is None or settled <= Decimal("0"):
        return {
            "route": "clarification",
            "clarification_message": "Settlement mein kitne rupaye mile?",
        }
    waived = extraction.waived_amount
    if waived is None:
        waived = max(Decimal("0.00"), balance.outstanding_balance - settled)
    return {
        "route": "pending_confirmation",
        "validated_action": ExtractionIntent.RECORD_SETTLEMENT.value,
        "validated_payload": {
            "customer_id": str(res.customer.id),
            "customer_name": res.customer.customer_name,
            "settled_amount": str(settled),
            "waived_amount": str(waived),
            "current_outstanding": str(balance.outstanding_balance),
        },
    }


async def _validate_modification_target(
    *,
    shop_id: UUID,
    extraction: LedgerExtractionOutput,
    deps: WorkflowDeps,
) -> dict[str, Any]:
    ref = extraction.target_reference
    target_name = (
        ref.customer_name if ref and ref.customer_name else None
    ) or extraction.customer_name
    if not target_name:
        return {
            "route": "clarification",
            "clarification_message": "Kaunse customer ki entry badalni/delete karni hai?",
        }
    res = await deps.customer_service.resolve_customer(shop_id=shop_id, name=target_name)
    if res.status == "not_found":
        return {
            "route": "clarification",
            "clarification_message": f"Customer '{target_name}' nahi mila.",
        }
    if res.status == "ambiguous":
        names = ", ".join(c.customer_name for c in (res.candidates or []))
        return {
            "route": "clarification",
            "clarification_message": f"Multiple customers matched: {names}. Specify full name.",
        }
    assert res.customer is not None

    history: list[TransactionRecord] = await deps.transaction_repository.list_for_customer(
        shop_id=shop_id,
        customer_id=res.customer.id,
        include_inactive=False,
        limit=100,
    )
    candidates = [tx for tx in history if tx.status == TransactionStatus.ACTIVE]

    orig_amt = ref.original_amount if ref and ref.original_amount else None
    if orig_amt is None and extraction.intent == ExtractionIntent.REVERSE_TRANSACTION:
        orig_amt = extraction.amount
    if orig_amt is not None:
        candidates = [tx for tx in candidates if tx.amount == orig_amt.quantize(Decimal("0.01"))]

    if ref and ref.transaction_type:
        candidates = [tx for tx in candidates if tx.transaction_type.value == ref.transaction_type]

    if ref and ref.transaction_date:
        date_filtered = [
            tx
            for tx in candidates
            if tx.transaction_date.astimezone(_IST).date() == ref.transaction_date
            or tx.transaction_date.date() == ref.transaction_date
        ]
        candidates = date_filtered

    if not candidates:
        return {
            "route": "clarification",
            "clarification_message": (
                f"{res.customer.customer_name} ki matching active entry nahi mili."
            ),
        }
    if len(candidates) > 1:
        return {
            "route": "clarification",
            "clarification_message": (
                f"{res.customer.customer_name} ki {len(candidates)} matching entries mili hain. "
                f"Kripya date ya exact amount batayein."
            ),
        }

    target_tx = candidates[0]
    if extraction.intent == ExtractionIntent.CORRECT_TRANSACTION:
        new_amt = extraction.corrected_amount or extraction.amount
        if new_amt is None or new_amt <= Decimal("0"):
            return {
                "route": "clarification",
                "clarification_message": "Naya sahi amount kitna karna hai?",
            }
        return {
            "route": "pending_confirmation",
            "validated_action": ExtractionIntent.CORRECT_TRANSACTION.value,
            "validated_payload": {
                "target_transaction_id": str(target_tx.id),
                "customer_id": str(res.customer.id),
                "customer_name": res.customer.customer_name,
                "original_amount": str(target_tx.amount),
                "new_amount": str(new_amt),
            },
        }

    return {
        "route": "pending_confirmation",
        "validated_action": ExtractionIntent.REVERSE_TRANSACTION.value,
        "validated_payload": {
            "target_transaction_id": str(target_tx.id),
            "customer_id": str(res.customer.id),
            "customer_name": res.customer.customer_name,
            "amount": str(target_tx.amount),
            "reason": extraction.transcript,
        },
    }


def _default_missing_prompt(extraction: LedgerExtractionOutput) -> str:
    if "amount" in extraction.missing_fields:
        cust = extraction.customer_name or "is entry"
        return f"{cust} ke liye exact amount kitna hai? Kripya rupaye batayein."
    if "customer_name" in extraction.missing_fields:
        return "Kripya customer ka naam batayein."
    return "Kuch jaankari adhoori hai. Kripya dobara spasht bolein."
