# DukaanLedger Evaluation Framework

## Dataset

The evaluation dataset lives at [ledger_test_set.json](file:///c:/Users/HP/OneDrive/Desktop/DukaanLedger/tests/evaluation/datasets/ledger_test_set.json) and contains 20 deterministic cases (`TC001`–`TC020`) across all core ledger operations, multilingual inputs (Gujarati, Hindi, English, and mixed speech), ambiguity handling, and confirmation cancellation.

## Tracked Metrics

Implemented in [evaluation_metrics.py](file:///c:/Users/HP/OneDrive/Desktop/DukaanLedger/tests/evaluation/evaluation_metrics.py):

- Intent classification accuracy
- Customer extraction accuracy (with normalized honorific matching)
- Amount extraction accuracy
- Transaction type accuracy
- Item and quantity extraction accuracy
- Clarification accuracy
- Confirmation safety rate
- Incorrect database write rate (must remain `0.0%`)

## Running Evaluations

### Deterministic Offline Evaluation (Mock Gemini)

Verifies extraction schema validation, business validation, confirmation gating, and database safety across all 20 cases without external credentials:

```powershell
.venv\Scripts\python.exe -m scripts.run_evaluation --mode mock
```

> **Important Scope Note:** Deterministic mock runs validate extraction validation, LangGraph routing, and ledger/database invariants; they do **not** measure live speech-recognition or live Gemini model accuracy.

### Optional Live Gemini Evaluation

When `GEMINI_API_KEY` and `GEMINI_MODEL` / `GEMINI_LIVE_MODEL` are configured:

```powershell
$env:RUN_LIVE_GEMINI_EVAL="1"
.venv\Scripts\python.exe -m pytest tests/evaluation/test_extraction.py -v
.venv\Scripts\python.exe -m scripts.run_evaluation --mode live
```
