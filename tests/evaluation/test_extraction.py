"""Evaluation harness scaffold for extraction benchmarking.

Datasets belong in `tests/evaluation/datasets/`. Keep datasets empty during
repository initialization; no synthetic test queries are defined here yet.
"""

from pathlib import Path

from tests.evaluation.evaluation_metrics import ExtractionEvaluationScore

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"


def get_dataset_files() -> list[Path]:
    """Return non-hidden dataset files available for extraction evaluation."""
    if not DATASETS_DIR.exists():
        return []
    return sorted(
        path for path in DATASETS_DIR.iterdir() if path.is_file() and not path.name.startswith(".")
    )


def create_empty_score() -> ExtractionEvaluationScore:
    """Return a zero-initialized evaluation score placeholder."""
    return ExtractionEvaluationScore()
