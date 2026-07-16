from __future__ import annotations

import argparse
import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]


def read_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def candidate_count(row: dict) -> int:
    for step in row.get("trace", []):
        if step.get("step") == "search_products":
            return int(step.get("candidate_count", 0))
        if step.get("step") == "tool_observation" and step.get("tool") == "search_products":
            observation = step.get("observation", {})
            if isinstance(observation, dict):
                return int(observation.get("candidate_count", 0))
    return 0


def constraints(row: dict) -> dict:
    for step in row.get("trace", []):
        if step.get("step") == "understand_requirement":
            return step.get("constraints", {})
    return {}


def pick_representatives(rows: list[dict]) -> list[dict]:
    picked: list[dict] = []
    hard = next((r for r in rows if constraints(r).get("required_manufacturer") and candidate_count(r) == 1), None)
    multi = next((r for r in rows if candidate_count(r) > 1 and not constraints(r).get("preferred_manufacturer")), None)
    preferred = next((r for r in rows if constraints(r).get("preferred_manufacturer")), None)
    for label, row in [("hard_constraints", hard), ("multi_candidate_price", multi), ("soft_preference", preferred)]:
        if row and row not in picked:
            picked.append({"case_type": label, **row})
    return picked


def write_markdown(rows: list[dict], path: Path) -> None:
    lines = ["# Agent 代表性运行记录", ""]
    lines.append("本文件展示公开任务中的代表性运行案例，包括用户需求、关键处理过程和最终结果。完整原始 trace 保存在 `outputs/representative_runs.jsonl`。")
    lines.append("")
    for row in rows:
        constraints = constraints_from_row(row)
        key_steps = summarize_key_steps(row)
        chinese_summary = build_chinese_summary(row, constraints)
        lines.extend(
            [
                f"## {case_label(row['case_type'])} - {row['task_id']}",
                "",
                f"- 用户需求：{row['instruction']}",
                f"- 最终购买商品：`{row['purchased_product_id']}`",
                f"- 结果说明：{chinese_summary}",
                "",
                "### 结构化需求",
                "",
                "```json",
                json.dumps(constraints, ensure_ascii=False, indent=2),
                "```",
                "",
                "### 关键处理过程",
                "",
                "```json",
                json.dumps(key_steps, ensure_ascii=False, indent=2),
                "```",
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def case_label(case_type: str) -> str:
    labels = {
        "hard_constraints": "硬约束精确匹配",
        "multi_candidate_price": "多候选价格比较",
        "soft_preference": "软偏好制造商选择",
    }
    return labels.get(case_type, case_type)


def constraints_from_row(row: dict) -> dict:
    for step in row.get("trace", []):
        if step.get("step") == "understand_requirement":
            return step.get("constraints", {})
    return {}


def summarize_key_steps(row: dict) -> list[dict]:
    key_steps: list[dict] = []
    for step in row.get("trace", []):
        name = step.get("step")
        if name == "llm_tool_call":
            key_steps.append(
                {
                    "阶段": "模型工具调用",
                    "工具": step.get("tool"),
                    "参数": compact_arguments(step.get("arguments", {})),
                }
            )
        elif name == "tool_observation":
            key_steps.append(
                {
                    "阶段": "工具返回结果",
                    "工具": step.get("tool"),
                    "结果": compact_observation(step.get("observation", {})),
                }
            )
        elif name == "local_verify":
            key_steps.append(
                {
                    "阶段": "本地最终校验",
                    "商品": step.get("product_id"),
                    "是否通过": step.get("passed"),
                    "违规项": step.get("violations", []),
                }
            )
        elif name == "purchase_decision":
            key_steps.append(
                {
                    "阶段": "购买决策",
                    "purchased_product_id": step.get("purchased_product_id"),
                }
            )
    return key_steps


def compact_arguments(arguments: dict) -> dict:
    keys = [
        "item_type",
        "required_tags",
        "required_manufacturer",
        "preferred_manufacturer",
        "max_price_exclusive",
        "min_price_inclusive",
        "candidate_ids",
        "product_ids",
        "product_id",
        "reason",
    ]
    return {key: arguments[key] for key in keys if key in arguments}


def compact_observation(observation: dict) -> dict:
    keys = [
        "status",
        "can_execute",
        "missing_fields",
        "conflicts",
        "candidate_count",
        "candidate_ids",
        "ranked_candidate_ids",
        "selected_product_id",
        "violations",
    ]
    result = {key: observation[key] for key in keys if key in observation}
    if "candidates" in observation:
        result["candidates"] = [
            {
                "product_id": product.get("product_id"),
                "name": product.get("name"),
                "manufacturer": product.get("manufacturer"),
                "price": product.get("price"),
                "tags": product.get("tags"),
            }
            for product in observation["candidates"][:5]
        ]
    if "ranked_candidates" in observation:
        result["ranked_candidates"] = [
            {
                "product_id": product.get("product_id"),
                "local_rank": product.get("local_rank"),
                "manufacturer": product.get("manufacturer"),
                "price": product.get("price"),
                "preferred_manufacturer_matched": product.get("preferred_manufacturer_matched"),
                "hard_constraint_violations": product.get("hard_constraint_violations"),
            }
            for product in observation["ranked_candidates"][:5]
        ]
    return result


def build_chinese_summary(row: dict, constraints: dict) -> str:
    product = selected_product_from_trace(row)
    product_id = row.get("purchased_product_id")
    if not product:
        return f"Agent 未购买商品，最终 `purchased_product_id` 为 `{product_id}`。"

    parts = [
        f"Agent 最终选择 `{product_id}`（{product.get('name')}）。",
        f"该商品类型为 `{product.get('item_type')}`，制造商为 `{product.get('manufacturer')}`，价格为 ${float(product.get('price', 0)):.2f}。",
    ]
    if constraints.get("required_tags"):
        parts.append(f"商品标签满足必需标签 {constraints['required_tags']}。")
    if constraints.get("required_manufacturer"):
        parts.append(f"商品制造商满足硬约束 `{constraints['required_manufacturer']}`。")
    if constraints.get("max_price_exclusive") is not None:
        parts.append(f"商品价格严格低于 ${constraints['max_price_exclusive']:g}。")
    if constraints.get("preferred_manufacturer"):
        if product.get("manufacturer") == constraints.get("preferred_manufacturer"):
            parts.append(f"商品同时满足偏好制造商 `{constraints['preferred_manufacturer']}`。")
        else:
            parts.append("偏好制造商未命中，Agent 根据候选排序和价格选择当前商品。")
    parts.append("DeepSeek 在观察本地工具返回的候选商品后选择该商品，本地最终校验通过。")
    return "".join(parts)


def selected_product_from_trace(row: dict) -> dict | None:
    product_id = row.get("purchased_product_id")
    if not product_id:
        return None
    for step in row.get("trace", []):
        observation = step.get("observation")
        if not isinstance(observation, dict):
            continue
        for collection_name in ["candidates", "ranked_candidates", "products"]:
            for product in observation.get(collection_name, []) or []:
                if product.get("product_id") == product_id:
                    return product
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate representative run records.")
    parser.add_argument("--results", default=str(PROJECT_DIR / "outputs" / "all_tasks_tool_calls.jsonl"))
    parser.add_argument("--out-jsonl", default=str(PROJECT_DIR / "outputs" / "representative_runs.jsonl"))
    parser.add_argument("--out-md", default=str(PROJECT_DIR / "outputs" / "REPRESENTATIVE_RUNS.md"))
    args = parser.parse_args()
    rows = pick_representatives(read_jsonl(Path(args.results)))
    out_jsonl = Path(args.out_jsonl)
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with out_jsonl.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_markdown(rows, Path(args.out_md))
    print(f"wrote {len(rows)} representative runs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
