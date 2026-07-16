from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from shopping_agent import Agent  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one shopping instruction.")
    parser.add_argument("instruction")
    parser.add_argument("--data", default=str(PROJECT_DIR / "data"))
    args = parser.parse_args()
    result = Agent(args.data).run(args.instruction)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
