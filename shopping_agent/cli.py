from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from shopping_agent.agent import Agent
from shopping_agent.utils import read_jsonl, write_jsonl


PROJECT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_DIR / "data"
OUTPUT_DIR = PROJECT_DIR / "outputs"


def run_public_tasks(data_dir: Path, tasks_path: Path, out_path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    tasks = read_jsonl(tasks_path)
    if limit is not None:
        tasks = tasks[:limit]
    agent = Agent(data_dir)
    rows = []
    for task in tasks:
        result = agent.run(task["instruction"])
        rows.append({"task_id": task["task_id"], **result})
    write_jsonl(out_path, rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the DeepSeek shopping agent.")
    parser.add_argument("--data", default=str(DATA_DIR))
    parser.add_argument("--instruction")
    parser.add_argument("--tasks")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", default=str(OUTPUT_DIR / "agent_simulation.jsonl"))
    args = parser.parse_args(argv)

    data_dir = Path(args.data)
    if args.instruction:
        result = Agent(data_dir).run(args.instruction)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    tasks_path = Path(args.tasks) if args.tasks else data_dir / "tasks.jsonl"
    run_public_tasks(data_dir, tasks_path, Path(args.out), args.limit)
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
