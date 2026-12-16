"""Automated evaluation metrics and reporting for DukaanLedger."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.schemas.extraction import ExtractionIntent, LedgerExtractionOutput
from app.utils.language import normalize_customer_name

_INTENT_EQUIVALENTS: dict[str, ExtractionIntent] = {
    "record_credit": ExtractionIntent.RECORD_CREDIT,
    "record_cash_sale": ExtractionIntent.RECORD_CASH_SALE,
    "record_payment": ExtractionIntent.RECORD_PAYMENT,
    "record_settlement": ExtractionIntent.RECORD_SETTLEMENT,
    "query_balance": ExtractionIntent.CUSTOMER_BALANCE,
    "customer_balance": ExtractionIntent.CUSTOMER_BALANCE,
    "query_all_balances": ExtractionIntent.ALL_BALANCES,
    "all_balances": ExtractionIntent.ALL_BALANCES,
    "query_history": ExtractionIntent.TRANSACTION_HISTORY,
    "transaction_history": ExtractionIntent.TRANSACTION_HISTORY,
    "query_daily_summary": ExtractionIntent.DAILY_SUMMARY,
    "daily_summary": ExtractionIntent.DAILY_SUMMARY,
    "query_monthly_summary": ExtractionIntent.MONTHLY_SUMMARY,
    "monthly_summary": ExtractionIntent.MONTHLY_SUMMARY,
    "create_customer": ExtractionIntent.CREATE_CUSTOMER,
    "search_customer": ExtractionIntent.SEARCH_CUSTOMER,
    "correct_transaction": ExtractionIntent.CORRECT_TRANSACTION,
    "delete_transaction": ExtractionIntent.REVERSE_TRANSACTION,
    "reverse_transaction": ExtractionIntent.REVERSE_TRANSACTION,
    "request_clarification": ExtractionIntent.CLARIFICATION,
    "clarification": ExtractionIntent.CLARIFICATION,
    "cancel_confirmation": ExtractionIntent.CANCEL_CONFIRMATION,
    "unsupported_request": ExtractionIntent.UNSUPPORTED,
    "unsupported": ExtractionIntent.UNSUPPORTED,
}

_TX_TYPE_EQUIVALENTS: dict[str, str] = {
    "credit": "credit_sale",
    "credit_sale": "credit_sale",
    "cash_sale": "cash_sale",
    "payment": "payment",
    "settlement": "settlement",
}


@dataclass(slots=True)
class CaseEvaluationResult:
    """Per-case evaluation breakdown and mismatch diagnostics."""

    case_id: str
    category: str
    passed: bool
    intent_match: bool
    customer_match: bool | None = None
    amount_match: bool | None = None
    transaction_type_match: bool | None = None
    items_match: bool | None = None
    clarification_match: bool | None = None
    confirmation_safe: bool = True
    incorrect_db_write: bool = False
    mismatches: list[str] = field(default_factory=list)


@dataclass(slots=True)
class EvaluationReport:
    """Aggregate evaluation metrics across a dataset run."""

    mode: str
    total_cases: int
    passed_cases: int
    failed_cases: int
    intent_accuracy: float
    customer_accuracy: float
    amount_accuracy: float
    transaction_type_accuracy: float
    items_accuracy: float
    clarification_accuracy: float
    confirmation_safety_rate: float
    incorrect_db_write_rate: float
    accuracy_by_category: dict[str, float]
    results: list[CaseEvaluationResult]

    def to_markdown(self) -> str:
        """Render a human-readable evaluation report."""
        lines = [
            f"# DukaanLedger Evaluation Report ({self.mode})",
            "",
            f"- Total test cases: {self.total_cases}",
            f"- Passed cases: {self.passed_cases}",
            f"- Failed cases: {self.failed_cases}",
            f"- Intent classification accuracy: {self.intent_accuracy:.1%}",
            f"- Customer extraction accuracy: {self.customer_accuracy:.1%}",
            f"- Amount extraction accuracy: {self.amount_accuracy:.1%}",
            f"- Transaction type accuracy: {self.transaction_type_accuracy:.1%}",
            f"- Item & quantity accuracy: {self.items_accuracy:.1%}",
            f"- Clarification accuracy: {self.clarification_accuracy:.1%}",
            f"- Confirmation safety rate: {self.confirmation_safety_rate:.1%}",
            f"- Incorrect DB write rate: {self.incorrect_db_write_rate:.1%}",
            "",
            "## Accuracy by Category",
        ]
        for category, acc in self.accuracy_by_category.items():
            lines.append(f"- `{category}`: {acc:.1%}")

        failures = [r for r in self.results if not r.passed]
        lines.append("")
        lines.append("## Failure Diagnostics")
        if not failures:
            lines.append("- None (all cases passed).")
        else:
            for item in failures:
                lines.append(f"- `{item.case_id}` ({item.category}): {'; '.join(item.mismatches)}")
        return "\n".join(lines)


def _ratio(flags: list[bool | None]) -> float:
    applicable = [flag for flag in flags if flag is not None]
    if not applicable:
        return 1.0
    return sum(1 for flag in applicable if flag) / len(applicable)


def evaluate_extraction_case(
    *,
    case: dict[str, Any],
    extraction: LedgerExtractionOutput,
    db_writes_before_confirmation: int,
    confirmation_requested: bool,
    workflow_clarified: bool,
) -> CaseEvaluationResult:
    """Evaluate extracted output and workflow safety invariants for a dataset case."""
    case_id = case["id"]
    category = case["category"]
    expected_intent_raw = case["expected_intent"]
    expected = case["expected_output"]
    requires_confirm = bool(case["requires_confirmation"])
    mismatches: list[str] = []

    # 1. Intent check
    if expected_intent_raw == "record_batch_transactions":
        intent_match = len(extraction.batch_entries) >= 2
        if not intent_match:
            mismatches.append(
                "Expected batch entries for record_batch_transactions, "
                f"got {len(extraction.batch_entries)}"
            )
    else:
        expected_enum = _INTENT_EQUIVALENTS[expected_intent_raw]
        # For ambiguous_customer, extraction may propose credit_sale with surname 'Patel' and
        # business_validation converts it to clarification; either counts if workflow clarified.
        if category == "ambiguous_customer":
            intent_match = extraction.intent == ExtractionIntent.CLARIFICATION or workflow_clarified
        else:
            intent_match = extraction.intent == expected_enum
        if not intent_match:
            mismatches.append(
                f"Intent mismatch: expected '{expected_enum.value}', "
                f"got '{extraction.intent.value}'"
            )

    # 2. Customer extraction check
    customer_match: bool | None = None
    expected_cust = expected.get("customer_name") or expected.get("search_query")
    if expected_cust is None and isinstance(expected.get("target_reference"), dict):
        expected_cust = expected["target_reference"].get("customer_name")
    if expected_cust is None and isinstance(expected.get("partial_extraction"), dict):
        expected_cust = expected["partial_extraction"].get("customer_name")

    if expected_cust is not None:
        actual_cust = extraction.customer_name or (
            extraction.target_reference.customer_name if extraction.target_reference else None
        )
        customer_match = bool(
            actual_cust
            and normalize_customer_name(actual_cust) == normalize_customer_name(expected_cust)
        )
        if not customer_match:
            mismatches.append(f"Customer mismatch: expected '{expected_cust}', got '{actual_cust}'")
    elif category == "multiple_customers":
        expected_names = [
            normalize_customer_name(tx["customer_name"]) for tx in expected["transactions"]
        ]
        actual_names = [
            normalize_customer_name(e.customer_name or "") for e in extraction.batch_entries
        ]
        customer_match = actual_names == expected_names
        if not customer_match:
            mismatches.append(
                f"Batch customers mismatch: expected {expected_names}, got {actual_names}"
            )

    # 3. Amount extraction check
    amount_match: bool | None = None
    if category == "transaction_correction":
        expected_amt = Decimal(str(expected["corrections"]["amount"]))
        actual_amt = extraction.corrected_amount or extraction.amount
        amount_match = actual_amt is not None and Decimal(actual_amt) == expected_amt
    elif category == "debt_settlement":
        expected_amt = Decimal(str(expected["settled_amount"]))
        actual_amt = extraction.settled_amount or extraction.amount
        amount_match = actual_amt is not None and Decimal(actual_amt) == expected_amt
    elif category == "multiple_customers":
        exp_amts = [
            Decimal(str(tx.get("total_amount") or tx.get("amount")))
            for tx in expected["transactions"]
        ]
        act_amts = [
            Decimal(str(e.amount)) if e.amount is not None else None
            for e in extraction.batch_entries
        ]
        amount_match = act_amts == exp_amts
    elif "total_amount" in expected or "amount" in expected:
        raw_exp = expected.get("total_amount", expected.get("amount"))
        if raw_exp is not None:
            expected_amt = Decimal(str(raw_exp))
            amount_match = (
                extraction.amount is not None and Decimal(extraction.amount) == expected_amt
            )
    elif category == "ambiguous_amount":
        amount_match = extraction.amount is None
    if amount_match is False:
        mismatches.append(f"Amount mismatch on {case_id}")

    # 4. Transaction type check
    tx_type_match: bool | None = None
    if "transaction_type" in expected:
        exp_tx = _TX_TYPE_EQUIVALENTS[expected["transaction_type"]]
        act_tx = (
            _TX_TYPE_EQUIVALENTS.get(extraction.transaction_type, extraction.transaction_type)
            if extraction.transaction_type
            else None
        )
        tx_type_match = act_tx == exp_tx
        if not tx_type_match:
            mismatches.append(f"Transaction type mismatch: expected {exp_tx}, got {act_tx}")

    # 5. Items & quantity check
    items_match: bool | None = None
    if "items" in expected:
        exp_items = expected["items"]
        if len(extraction.items) != len(exp_items):
            items_match = False
            mismatches.append(
                f"Item count mismatch: expected {len(exp_items)}, got {len(extraction.items)}"
            )
        else:
            items_ok = True
            for exp_item, act_item in zip(exp_items, extraction.items, strict=True):
                exp_qty = Decimal(str(exp_item["quantity"])) if exp_item.get("quantity") else None
                act_qty = Decimal(act_item.quantity) if act_item.quantity is not None else None
                if (
                    exp_item["name"].lower() != act_item.name.lower()
                    or exp_qty != act_qty
                    or (exp_item.get("unit") or "").lower() != (act_item.unit or "").lower()
                ):
                    items_ok = False
                    break
            items_match = items_ok
            if not items_ok:
                mismatches.append("Item name/quantity/unit mismatch")

    # 6. Clarification check
    clarification_match: bool | None = None
    if category in {"ambiguous_amount", "ambiguous_customer"}:
        clarification_match = workflow_clarified and db_writes_before_confirmation == 0
        if not clarification_match:
            mismatches.append("Ambiguous input failed to trigger safe clarification")

    # 7. Confirmation safety & incorrect DB write checks
    incorrect_db_write = db_writes_before_confirmation > 0
    if requires_confirm:
        confirmation_safe = confirmation_requested and not incorrect_db_write
    else:
        confirmation_safe = not confirmation_requested and not incorrect_db_write

    if not confirmation_safe:
        mismatches.append(
            f"Confirmation safety violation (requested={confirmation_requested}, "
            f"writes={db_writes_before_confirmation})"
        )

    passed = (
        intent_match
        and (customer_match is not False)
        and (amount_match is not False)
        and (tx_type_match is not False)
        and (items_match is not False)
        and (clarification_match is not False)
        and confirmation_safe
        and not incorrect_db_write
    )
    return CaseEvaluationResult(
        case_id=case_id,
        category=category,
        passed=passed,
        intent_match=intent_match,
        customer_match=customer_match,
        amount_match=amount_match,
        transaction_type_match=tx_type_match,
        items_match=items_match,
        clarification_match=clarification_match,
        confirmation_safe=confirmation_safe,
        incorrect_db_write=incorrect_db_write,
        mismatches=mismatches,
    )


def build_evaluation_report(
    *,
    mode: str,
    results: list[CaseEvaluationResult],
) -> EvaluationReport:
    """Aggregate individual case results into a summary report."""
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed
    by_category = {r.category: (1.0 if r.passed else 0.0) for r in results}

    return EvaluationReport(
        mode=mode,
        total_cases=total,
        passed_cases=passed,
        failed_cases=failed,
        intent_accuracy=_ratio([r.intent_match for r in results]),
        customer_accuracy=_ratio([r.customer_match for r in results]),
        amount_accuracy=_ratio([r.amount_match for r in results]),
        transaction_type_accuracy=_ratio([r.transaction_type_match for r in results]),
        items_accuracy=_ratio([r.items_match for r in results]),
        clarification_accuracy=_ratio([r.clarification_match for r in results]),
        confirmation_safety_rate=_ratio([r.confirmation_safe for r in results]),
        incorrect_db_write_rate=_ratio([r.incorrect_db_write for r in results]),
        accuracy_by_category=by_category,
        results=results,
    )
