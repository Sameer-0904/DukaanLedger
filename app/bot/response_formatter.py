"""Multilingual response formatter for transaction previews, balances, and reports."""

from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

from app.schemas.customer import CustomerSummary
from app.schemas.ledger import CustomerBalance, DailySummary, LedgerEntry, MonthlySummary
from app.utils.language import SupportedLanguage, normalize_language_code


def _fmt_inr(amount: Decimal | int | float | str) -> str:
    dec = Decimal(str(amount)).quantize(Decimal("0.01"))
    if dec == dec.to_integral_value():
        return f"₹{int(dec)}"
    return f"₹{dec}"


@runtime_checkable
class ResponseFormatterProtocol(Protocol):
    """Protocol for rendering shopkeeper-friendly multilingual responses."""

    def format_confirmation_preview(
        self,
        *,
        proposed_action: str,
        extracted_data: dict[str, Any],
        language: str | None = None,
    ) -> str:
        """Render an explicit confirmation preview before committing any write."""
        ...

    def format_balance_response(
        self,
        *,
        balance: CustomerBalance,
        language: str | None = None,
    ) -> str:
        """Render a customer's current outstanding balance."""
        ...

    def format_all_balances(
        self,
        *,
        balances: list[CustomerBalance],
        language: str | None = None,
    ) -> str:
        """Render a list of all outstanding balances."""
        ...

    def format_history_response(
        self,
        *,
        customer_name: str,
        entries: list[LedgerEntry],
        language: str | None = None,
    ) -> str:
        """Render a customer's transaction history."""
        ...

    def format_daily_summary(
        self,
        *,
        summary: DailySummary,
        language: str | None = None,
    ) -> str:
        """Render a deterministic daily summary."""
        ...

    def format_monthly_summary(
        self,
        *,
        summary: MonthlySummary,
        language: str | None = None,
    ) -> str:
        """Render a deterministic monthly summary."""
        ...

    def format_customers_list(
        self,
        *,
        customers: list[CustomerSummary],
        language: str | None = None,
    ) -> str:
        """Render registered shop customers."""
        ...

    def format_unsupported_response(self, *, language: str | None = None) -> str:
        """Explain supported DukaanLedger capabilities politely."""
        ...


class ResponseFormatter:
    """Multilingual formatter supporting Gujarati, Hindi, English, and mixed speech."""

    def format_confirmation_preview(
        self,
        *,
        proposed_action: str,
        extracted_data: dict[str, Any],
        language: str | None = None,
    ) -> str:
        """Format a clear preview asking explicit confirmation."""
        lang = normalize_language_code(language)

        if proposed_action == "batch_transactions":
            entries = extracted_data.get("entries", [])
            lines = ["📋 Batch transaction preview:"]
            for idx, entry in enumerate(entries, start=1):
                cust = entry.get("customer_name") or "Cash Customer"
                tx_type = entry.get("transaction_type", "credit_sale")
                amt = _fmt_inr(entry.get("amount", 0))
                lines.append(f"{idx}. {cust} — {tx_type.replace('_', ' ')}: {amt}")
            lines.append("\nKya main in sabhi ko ledger mein save karun? (Confirm / Cancel)")
            return "\n".join(lines)

        if proposed_action == "correct_transaction":
            cust = extracted_data.get("customer_name") or "Customer"
            orig_amt = _fmt_inr(extracted_data.get("original_amount", 0))
            new_amt = _fmt_inr(extracted_data.get("new_amount", 0))
            return (
                f"⚠️ Transaction Correction Preview:\n"
                f"Customer: {cust}\n"
                f"Original amount: {orig_amt} → New amount: {new_amt}\n"
                f"Original entry will be marked corrected with audit trail.\n"
                f"Kya main yeh correction save karun?"
            )

        if proposed_action == "reverse_transaction":
            cust = extracted_data.get("customer_name") or "Customer"
            amt = _fmt_inr(extracted_data.get("amount", 0))
            return (
                f"⚠️ Transaction Reversal Preview:\n"
                f"Customer: {cust}\n"
                f"Amount to reverse: {amt}\n"
                f"Entry will be reversed and preserved in audit history.\n"
                f"Kya main yeh entry reverse karun?"
            )

        if proposed_action == "record_settlement":
            cust = extracted_data.get("customer_name") or "Customer"
            settled = _fmt_inr(extracted_data.get("settled_amount", 0))
            waived = _fmt_inr(extracted_data.get("waived_amount", 0))
            return (
                f"🤝 Debt Settlement Preview:\n"
                f"Customer: {cust}\n"
                f"Collected: {settled} | Waived: {waived}\n"
                f"Kya main yeh settlement ledger mein save karun?"
            )

        if proposed_action == "create_customer":
            cust = extracted_data.get("customer_name", "")
            phone = extracted_data.get("phone_number") or "Not provided"
            return (
                f"👤 New Customer Preview:\n"
                f"Name: {cust}\nPhone: {phone}\n"
                f"Kya main naya customer save karun?"
            )

        cust = extracted_data.get("customer_name") or "Cash Customer"
        amt = _fmt_inr(extracted_data.get("amount", 0))
        items = extracted_data.get("items") or []
        item_text = ", ".join(
            f"{item['quantity']} {item.get('unit') or ''} {item['name']}".strip()
            if item.get("quantity")
            else item["name"]
            for item in items
        )
        new_cust_note = " (New customer)" if extracted_data.get("create_customer") else ""

        if proposed_action == "record_payment":
            if lang == SupportedLanguage.ENGLISH:
                return f"{cust} paid {amt}. Should I save this payment to the ledger?"
            if lang == SupportedLanguage.GUJARATI:
                return f"{cust} e {amt} jama karyaa che. Su aa payment ledger ma save karu?"
            return f"{cust} ne {amt} payment kiya hai. Kya ise ledger mein save karun?"

        if proposed_action == "record_cash_sale":
            desc = f" ({item_text})" if item_text else ""
            if lang == SupportedLanguage.ENGLISH:
                return f"Cash sale of {amt}{desc} for {cust}. Save to ledger?"
            return f"{cust} ko {amt}{desc} ki cash bikri hui hai. Kya ise save karun?"

        desc = f" ({item_text})" if item_text else ""
        if lang == SupportedLanguage.ENGLISH:
            return (
                f"Credit sale of {amt}{desc} for {cust}{new_cust_note}. "
                f"Should I save this to the ledger?"
            )
        if lang == SupportedLanguage.GUJARATI:
            return (
                f"{cust}{new_cust_note} ne {amt}{desc} udhaar aapyu che. "
                f"Su aa entry ledger ma save karu?"
            )
        return (
            f"{cust}{new_cust_note} ko {amt}{desc} ka udhaar diya gaya hai. "
            f"Kya main ise ledger mein save karun?"
        )

    def format_balance_response(
        self,
        *,
        balance: CustomerBalance,
        language: str | None = None,
    ) -> str:
        """Format a deterministic customer balance reply."""
        lang = normalize_language_code(language)
        amt = _fmt_inr(balance.outstanding_balance)
        if lang == SupportedLanguage.ENGLISH:
            return f"{balance.customer_name}'s outstanding balance is {amt}."
        if lang == SupportedLanguage.GUJARATI:
            return f"{balance.customer_name} na {amt} baaki che."
        return f"{balance.customer_name} ka {amt} baaki hai."

    def format_all_balances(
        self,
        *,
        balances: list[CustomerBalance],
        language: str | None = None,
    ) -> str:
        """Format all outstanding customer balances."""
        if not balances:
            return "Koi customer ka udhaar baaki nahi hai."
        total = sum((b.outstanding_balance for b in balances), Decimal("0.00"))
        lines = ["📒 Outstanding Customer Balances:"]
        for idx, b in enumerate(balances, start=1):
            lines.append(f"{idx}. {b.customer_name}: {_fmt_inr(b.outstanding_balance)}")
        lines.append(f"\nTotal outstanding: {_fmt_inr(total)}")
        return "\n".join(lines)

    def format_history_response(
        self,
        *,
        customer_name: str,
        entries: list[LedgerEntry],
        language: str | None = None,
    ) -> str:
        """Format recent ledger entries for a customer."""
        if not entries:
            return f"{customer_name} ki koi transaction history nahi mili."
        lines = [f"📜 Transaction History — {customer_name}:"]
        for entry in entries:
            date_str = entry.transaction_date.strftime("%Y-%m-%d")
            status_tag = f" [{entry.status.value}]" if entry.status.value != "active" else ""
            lines.append(
                f"• {date_str} | {entry.transaction_type.value}: "
                f"{_fmt_inr(entry.amount)}{status_tag}"
            )
        return "\n".join(lines)

    def format_daily_summary(
        self,
        *,
        summary: DailySummary,
        language: str | None = None,
    ) -> str:
        """Format daily ledger report."""
        return (
            f"📊 Daily Summary ({summary.summary_date.isoformat()}):\n"
            f"• Total Sales: {_fmt_inr(summary.total_sales)}\n"
            f"• Cash Sales: {_fmt_inr(summary.cash_sales)}\n"
            f"• Udhaar Given: {_fmt_inr(summary.credit_sales)}\n"
            f"• Collections: {_fmt_inr(summary.collections)}\n"
            f"• Entries: {summary.transaction_count}"
        )

    def format_monthly_summary(
        self,
        *,
        summary: MonthlySummary,
        language: str | None = None,
    ) -> str:
        """Format monthly ledger report."""
        return (
            f"📆 Monthly Summary ({summary.year:04d}-{summary.month:02d}):\n"
            f"• Total Sales: {_fmt_inr(summary.total_sales)}\n"
            f"• Cash Sales: {_fmt_inr(summary.cash_sales)}\n"
            f"• Udhaar Given: {_fmt_inr(summary.credit_sales)}\n"
            f"• Collections: {_fmt_inr(summary.collections)}\n"
            f"• Settlement Waivers: {_fmt_inr(summary.settlement_waivers)}\n"
            f"• Entries: {summary.transaction_count}"
        )

    def format_customers_list(
        self,
        *,
        customers: list[CustomerSummary],
        language: str | None = None,
    ) -> str:
        """Format registered shop customers."""
        if not customers:
            return "Abhi koi customer registered nahi hai."
        lines = ["👥 Registered Customers:"]
        for idx, cust in enumerate(customers, start=1):
            phone = f" ({cust.phone_number})" if cust.phone_number else ""
            lines.append(f"{idx}. {cust.customer_name}{phone}")
        return "\n".join(lines)

    def format_unsupported_response(self, *, language: str | None = None) -> str:
        """Explain supported DukaanLedger operations."""
        lang = normalize_language_code(language)
        if lang == SupportedLanguage.ENGLISH:
            return (
                "I can only help with DukaanLedger shop bookkeeping: recording credit/cash sales, "
                "payments, settlements, checking customer balances, viewing history, daily/monthly "
                "summaries, and correcting or reversing entries."
            )
        return (
            "Main sirf DukaanLedger khata/udhaar kaam mein madad kar sakta hoon: "
            "udhaar aur cash sale likhna, payment/settlement jama karna, customer balance "
            "aur history check karna, daily/monthly hisab dekhna, aur entry sudharna."
        )
