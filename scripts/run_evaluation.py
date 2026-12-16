"""CLI script to execute DukaanLedger's 20-case evaluation suite and print a report."""

import argparse
import asyncio
import os
import sys

from tests.evaluation.test_extraction import run_dataset_evaluation


def main() -> int:
    """Run mock or live Gemini evaluation and print the structured report."""
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Run DukaanLedger evaluation dataset.")
    parser.add_argument(
        "--mode",
        choices=["mock", "live"],
        default="mock",
        help="Use 'mock' for deterministic offline evaluation or 'live' for Gemini API.",
    )
    args = parser.parse_args()

    if args.mode == "live" and not os.getenv("GEMINI_API_KEY"):
        print(
            "Error: GEMINI_API_KEY environment variable is required for --mode live.",
            file=sys.stderr,
        )
        return 1

    report = asyncio.run(run_dataset_evaluation(live=(args.mode == "live")))
    print(report.to_markdown())
    return 0 if report.failed_cases == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
