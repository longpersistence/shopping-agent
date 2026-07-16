from __future__ import annotations

from pathlib import Path

from scripts.evaluate_public import evaluate


def test_existing_full_run_matches_oracle(data_dir):
    results = Path(__file__).resolve().parents[1] / "outputs" / "all_tasks_tool_calls.jsonl"
    if not results.exists():
        return
    report = evaluate(results, data_dir)
    assert report["total_tasks"] == 50
    assert report["errors"] == []
    assert report["oracle_correct"] == 50
