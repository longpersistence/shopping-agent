from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from shopping_agent.cli import run_public_tasks  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run public shopping tasks.")
    parser.add_argument("--data", default=str(PROJECT_DIR / "data"))
    parser.add_argument("--tasks", default=str(PROJECT_DIR / "data" / "tasks.jsonl"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", default=str(PROJECT_DIR / "outputs" / "all_tasks_tool_calls.jsonl"))
    args = parser.parse_args()
    rows = run_public_tasks(Path(args.data), Path(args.tasks), Path(args.out), args.limit)
    print(f"wrote {len(rows)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
