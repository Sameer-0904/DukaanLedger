"""Evaluation metric definitions for multilingual extraction and safety checks."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ExtractionEvaluationScore:
    """Summary metrics for evaluating AI extraction accuracy and confirmation safety."""

    total_cases: int = 0
    intent_accuracy: float = 0.0
    amount_exact_match: float = 0.0
    customer_name_match: float = 0.0
    transaction_type_accuracy: float = 0.0
    unsafe_direct_write_count: int = 0
