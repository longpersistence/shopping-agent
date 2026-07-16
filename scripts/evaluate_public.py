from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from shopping_agent.catalog import ProductCatalog  # noqa: E402
from shopping_agent.models import ShoppingConstraints  # noqa: E402
from shopping_agent.tools import rank_candidates, search_products, validate_product  # noqa: E402
from shopping_agent.utils import read_jsonl  # noqa: E402


def expected_constraints(instruction: str) -> ShoppingConstraints | None:
    match = re.fullmatch(r"Find a (shirt|mug) about (.+) from (.+) with price under \$(\d+)\.", instruction)
    if match:
        return ShoppingConstraints(
            item_type=match.group(1),
            required_tags=[match.group(2)],
            required_manufacturer=match.group(3),
            max_price_exclusive=float(match.group(4)),
            prefer_lowest_price=False,
        )
    match = re.fullmatch(r"I need a (.+) themed (shirt|mug) that costs less than \$(\d+)\.", instruction)
    if match:
        return ShoppingConstraints(
            item_type=match.group(2),
            required_tags=[match.group(1)],
            max_price_exclusive=float(match.group(3)),
            prefer_lowest_price=False,
        )
    match = re.fullmatch(r"Buy an affordable (shirt|mug) related to (.+); prefer (.+) if available\.", instruction)
    if match:
        return ShoppingConstraints(
            item_type=match.group(1),
            required_tags=[match.group(2)],
            preferred_manufacturer=match.group(3),
            prefer_lowest_price=True,
        )
    return None


def constraints_from_trace(row: dict[str, Any]) -> ShoppingConstraints | None:
    for step in row.get("trace", []):
        if step.get("step") == "understand_requirement" and isinstance(step.get("constraints"), dict):
            return ShoppingConstraints.from_dict(step["constraints"])
    return None


def required_fields_present(row: dict[str, Any]) -> bool:
    return {"instruction", "purchased_product_id", "trace", "summary"}.issubset(row)


def result_shape_valid(row: dict[str, Any]) -> bool:
    if row.get("validation_errors"):
        return False
    if not required_fields_present(row):
        return False
    product_id = row.get("purchased_product_id")
    return (
        isinstance(row.get("instruction"), str)
        and (product_id is None or isinstance(product_id, str))
        and isinstance(row.get("trace"), list)
        and isinstance(row.get("summary"), str)
    )


def has_tool_calling_fallback(row: dict[str, Any]) -> bool:
    metadata = row.get("metadata", {})
    if isinstance(metadata, dict) and metadata.get("agent_mode") == "legacy_json_fallback":
        return True
    return any(step.get("step") == "tool_calling_fallback" for step in row.get("trace", []))


def has_recorded_llm_error(row: dict[str, Any]) -> bool:
    metadata = row.get("metadata", {})
    if isinstance(metadata, dict) and metadata.get("tool_calls_error"):
        return True
    for step in row.get("trace", []):
        if step.get("status") == "error":
            return True
        observation = step.get("observation")
        if isinstance(observation, dict) and observation.get("status") == "error":
            return True
    return False


def trace_usage_totals(row: dict[str, Any]) -> dict[str, int]:
    totals = {
        "llm_response_count": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "prompt_cache_hit_tokens": 0,
        "prompt_cache_miss_tokens": 0,
    }
    for step in row.get("trace", []):
        if step.get("step") != "llm_response":
            continue
        usage = step.get("usage", {})
        if not isinstance(usage, dict):
            continue
        totals["llm_response_count"] += 1
        for key in ["prompt_tokens", "completion_tokens", "total_tokens", "prompt_cache_miss_tokens"]:
            totals[key] += int(usage.get(key) or 0)
        cache_hit = usage.get("prompt_cache_hit_tokens")
        if cache_hit is None:
            cache_hit = usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
        totals["prompt_cache_hit_tokens"] += int(cache_hit or 0)
    return totals


def evaluate(results_path: Path, data_dir: Path) -> dict[str, Any]:
    rows = read_jsonl(results_path)
    catalog = ProductCatalog(data_dir / "products.jsonl")
    errors: list[dict[str, Any]] = []
    legacy_local_parse_cache_hit_rows = 0
    missing_trace_constraints_count = 0
    tool_calling_fallback_count = 0
    recorded_llm_error_count = 0
    valid_product_id_count = 0
    hard_constraint_valid = 0
    local_ranking_top1_match = 0
    oracle_ok = 0
    required_fields_present_count = 0
    result_shape_valid_count = 0
    usage_totals = {
        "llm_response_count": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "prompt_cache_hit_tokens": 0,
        "prompt_cache_miss_tokens": 0,
    }

    for row in rows:
        task_id = row.get("task_id")
        if required_fields_present(row):
            required_fields_present_count += 1
        if result_shape_valid(row):
            result_shape_valid_count += 1
        if any(step.get("cache_hit") for step in row.get("trace", []) if isinstance(step, dict)):
            legacy_local_parse_cache_hit_rows += 1
        if has_tool_calling_fallback(row):
            tool_calling_fallback_count += 1
        if has_recorded_llm_error(row):
            recorded_llm_error_count += 1
        row_usage = trace_usage_totals(row)
        for key, value in row_usage.items():
            usage_totals[key] += value

        product_id = row.get("purchased_product_id")
        product = catalog.get_product_by_id(product_id) if product_id else None
        if product:
            valid_product_id_count += 1
        else:
            errors.append({"task_id": task_id, "type": "invalid_product_id", "product_id": product_id})
            continue

        trace_constraints = constraints_from_trace(row)
        if trace_constraints is None:
            missing_trace_constraints_count += 1
            errors.append({"task_id": task_id, "type": "missing_trace_constraints"})
            continue
        violations = validate_product(product, trace_constraints)
        if not violations:
            hard_constraint_valid += 1
        else:
            errors.append(
                {
                    "task_id": task_id,
                    "type": "hard_constraint_violation",
                    "product_id": product_id,
                    "violations": violations,
                }
            )

        trace_candidates = search_products(catalog, trace_constraints)
        trace_ranked = rank_candidates(trace_candidates, trace_constraints)
        if trace_ranked and trace_ranked[0]["product_id"] == product_id:
            local_ranking_top1_match += 1
        else:
            errors.append({"task_id": task_id, "type": "local_ranking_top1_mismatch", "product_id": product_id})

        expected = expected_constraints(row["instruction"])
        if expected is None:
            errors.append({"task_id": task_id, "type": "oracle_parse_failed"})
            continue
        expected = catalog.normalize_constraints(expected)
        ranked = rank_candidates(search_products(catalog, expected), expected)
        expected_id = ranked[0]["product_id"] if ranked else None
        if product_id == expected_id:
            oracle_ok += 1
        else:
            errors.append(
                {
                    "task_id": task_id,
                    "type": "oracle_product_mismatch",
                    "actual": product_id,
                    "expected": expected_id,
                }
            )

    total = len(rows)
    return {
        "total_tasks": total,
        "required_fields_present": required_fields_present_count,
        "result_shape_valid": result_shape_valid_count,
        "valid_product_id_count": valid_product_id_count,
        "hard_constraint_valid": hard_constraint_valid,
        "local_ranking_top1_match": local_ranking_top1_match,
        "oracle_correct": oracle_ok,
        "missing_trace_constraints_count": missing_trace_constraints_count,
        "tool_calling_fallback_count": tool_calling_fallback_count,
        "recorded_llm_error_count": recorded_llm_error_count,
        "legacy_local_parse_cache_hit_rows": legacy_local_parse_cache_hit_rows,
        "usage_totals": usage_totals,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate public task results.")
    parser.add_argument("--results", default=str(PROJECT_DIR / "outputs" / "all_tasks_tool_calls.jsonl"))
    parser.add_argument("--data", default=str(PROJECT_DIR / "data"))
    parser.add_argument("--report", default=str(PROJECT_DIR / "outputs" / "evaluation_tool_calls.json"))
    args = parser.parse_args()
    report = evaluate(Path(args.results), Path(args.data))
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
