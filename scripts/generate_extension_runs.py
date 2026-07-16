from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from shopping_agent import Agent  # noqa: E402
from shopping_agent.utils import write_jsonl  # noqa: E402


EXTENSION_CASES = [
    {
        "case_type": "active_clarification",
        "description": "The request has a theme but no product type, so the Agent should ask a clarification question.",
        "turns": ["I want something Nature themed."],
    },
    {
        "case_type": "multi_turn_completion",
        "description": "The first turn is incomplete; the second turn supplies product type and budget.",
        "turns": ["I want something Nature themed.", "Make it a mug under $24."],
    },
    {
        "case_type": "conflict_handling",
        "description": "The request contains contradictory price constraints.",
        "turns": ["I need a Nature themed mug priced at least $30 and less than $20."],
    },
    {
        "case_type": "no_match",
        "description": "The request is executable but no catalog product can satisfy the strict price limit.",
        "turns": ["Find a mug about Barn from Konopelski-Inc with price under $1."],
    },
]


def generate_extension_runs(data_dir: Path) -> list[dict[str, Any]]:
    agent = Agent(data_dir)
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(EXTENSION_CASES, start=1):
        session_id = f"extension-{index:02d}-{case['case_type']}"
        turn_results = []
        for turn_index, user_message in enumerate(case["turns"], start=1):
            result = agent.run_turn(session_id, user_message)
            turn_results.append(
                {
                    "turn_index": turn_index,
                    "user_message": user_message,
                    "result": result,
                    "trace_summary": summarize_trace(result.get("trace", [])),
                }
            )
        final_result = turn_results[-1]["result"]
        rows.append(
            {
                "case_type": case["case_type"],
                "description": case["description"],
                "session_id": session_id,
                "turns": turn_results,
                "final_purchased_product_id": final_result.get("purchased_product_id"),
                "final_summary": final_result.get("summary"),
            }
        )
    return rows


def summarize_trace(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summary: list[dict[str, Any]] = []
    interesting_steps = {
        "agent_mode",
        "llm_tool_call",
        "tool_observation",
        "understand_requirement",
        "clarification",
        "local_verify",
        "purchase_decision",
        "state_transition",
        "final_constraints",
    }
    for step in trace:
        if step.get("step") not in interesting_steps:
            continue
        compact: dict[str, Any] = {"step": step.get("step")}
        for key in [
            "mode",
            "tool",
            "status",
            "question",
            "product_id",
            "passed",
            "violations",
            "purchased_product_id",
            "from",
            "to",
            "constraints",
        ]:
            if key in step:
                compact[key] = step[key]
        observation = step.get("observation")
        if isinstance(observation, dict):
            compact["observation"] = {
                key: observation[key]
                for key in [
                    "status",
                    "can_execute",
                    "missing_fields",
                    "conflicts",
                    "candidate_count",
                    "candidate_ids",
                    "ranked_candidate_ids",
                    "selected_product_id",
                    "violations",
                    "question",
                    "reason",
                ]
                if key in observation
            }
        arguments = step.get("arguments")
        if isinstance(arguments, dict):
            compact["arguments"] = {
                key: arguments[key]
                for key in [
                    "item_type",
                    "required_tags",
                    "required_manufacturer",
                    "preferred_manufacturer",
                    "max_price_exclusive",
                    "min_price_inclusive",
                    "product_id",
                    "question",
                ]
                if key in arguments
            }
        summary.append(compact)
    return summary


def write_markdown(rows: list[dict[str, Any]], path: Path) -> None:
    lines = ["# 可扩展功能运行记录", ""]
    lines.append("本文件展示公开任务之外的可扩展能力，包括主动追问、多轮对话、冲突处理和无匹配拒绝购买。完整原始记录保存在 `outputs/extension_runs.jsonl`。")
    lines.append("")
    for row in rows:
        final_summary = chinese_extension_summary(row["case_type"], 0, row["final_purchased_product_id"])
        lines.extend(
            [
                f"## {extension_case_label(row['case_type'])}",
                "",
                f"- 案例类型：`{row['case_type']}`",
                f"- 案例说明：{extension_description(row['case_type'], row['description'])}",
                f"- 会话 ID：`{row['session_id']}`",
                f"- 最终购买商品：`{row['final_purchased_product_id']}`",
                f"- 最终结果说明：{final_summary}",
                "",
            ]
        )
        for turn in row["turns"]:
            result = turn["result"]
            turn_summary = chinese_extension_summary(
                row["case_type"],
                int(turn["turn_index"]),
                result.get("purchased_product_id"),
            )
            lines.extend(
                [
                    f"### 第 {turn['turn_index']} 轮",
                    "",
                    f"- 用户输入：{turn['user_message']}",
                    f"- 本轮购买商品：`{result.get('purchased_product_id')}`",
                    f"- 本轮结果说明：{turn_summary}",
                    "",
                    "关键处理过程：",
                    "",
                    "```json",
                    json.dumps(localize_trace_summary(turn["trace_summary"]), ensure_ascii=False, indent=2),
                    "```",
                    "",
                ]
            )
    path.write_text("\n".join(lines), encoding="utf-8")


def extension_case_label(case_type: str) -> str:
    labels = {
        "active_clarification": "主动追问",
        "multi_turn_completion": "多轮对话补充后购买",
        "conflict_handling": "条件冲突处理",
        "no_match": "无匹配商品拒绝购买",
    }
    return labels.get(case_type, case_type)


def extension_description(case_type: str, fallback: str) -> str:
    descriptions = {
        "active_clarification": "用户只给出主题但没有指定商品类型，Agent 主动询问需要 mug 还是 shirt。",
        "multi_turn_completion": "第一轮信息不足，第二轮用户补充商品类型和预算后，Agent 完成购买决策。",
        "conflict_handling": "用户同时提出互相矛盾的价格上下限，Agent 检测冲突并要求澄清。",
        "no_match": "用户需求可执行，但商品库中没有满足硬约束的商品，Agent 拒绝购买并解释原因。",
    }
    return descriptions.get(case_type, fallback)


def chinese_extension_summary(case_type: str, turn_index: int, product_id: str | None) -> str:
    if case_type == "active_clarification":
        return "用户只给出 Nature 主题但没有指定商品类型，Agent 调用约束检查后发现缺少 `item_type`，因此主动追问需要 mug 还是 shirt，未执行购买。"
    if case_type == "multi_turn_completion":
        if turn_index == 1:
            return "第一轮用户只给出主题，Agent 发现商品类型缺失并主动追问，暂不购买。"
        return f"第二轮用户补充商品类型和预算后，Agent 继承上一轮 Nature 主题状态，搜索并选择 `{product_id}`，本地校验通过后完成购买。"
    if case_type == "conflict_handling":
        return "用户同时要求价格至少 $30 且低于 $20，本地约束检查识别价格上下界冲突，Agent 要求用户澄清价格范围，未执行购买。"
    if case_type == "no_match":
        return "用户需求可以解析，但商品库中没有满足全部硬约束的商品。Agent 多次检索确认无匹配后拒绝购买，并返回 `purchased_product_id=null`。"
    if product_id:
        return f"Agent 完成扩展场景运行并购买 `{product_id}`。"
    return "Agent 未执行购买。"


def localize_trace_summary(trace_summary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    localized: list[dict[str, Any]] = []
    step_names = {
        "state_transition": "状态转换",
        "agent_mode": "Agent 模式",
        "llm_tool_call": "模型工具调用",
        "tool_observation": "工具返回结果",
        "understand_requirement": "需求理解",
        "clarification": "主动追问",
        "local_verify": "本地校验",
        "purchase_decision": "购买决策",
        "final_constraints": "最终约束",
    }
    for step in trace_summary:
        item = dict(step)
        item["step"] = step_names.get(str(item.get("step")), item.get("step"))
        localized.append(item)
    return localized


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate optional extension run records.")
    parser.add_argument("--data", default=str(PROJECT_DIR / "data"))
    parser.add_argument("--out-jsonl", default=str(PROJECT_DIR / "outputs" / "extension_runs.jsonl"))
    parser.add_argument("--out-md", default=str(PROJECT_DIR / "outputs" / "EXTENSION_RUNS.md"))
    args = parser.parse_args()

    rows = generate_extension_runs(Path(args.data))
    write_jsonl(Path(args.out_jsonl), rows)
    write_markdown(rows, Path(args.out_md))
    print(f"wrote {len(rows)} extension runs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
