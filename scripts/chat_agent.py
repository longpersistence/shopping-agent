from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from shopping_agent import Agent  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Start a multi-turn shopping Agent chat.")
    parser.add_argument("--data", default=str(PROJECT_DIR / "data"))
    parser.add_argument("--session-id", default="")
    args = parser.parse_args()

    session_id = args.session_id or uuid.uuid4().hex[:12]
    agent = Agent(args.data)
    print(f"Shopping Agent session: {session_id}")
    print("Type a shopping request. Type 'exit' or 'quit' to stop.")
    while True:
        try:
            user_message = input("User > ").strip()
        except EOFError:
            break
        if user_message.lower() in {"exit", "quit"}:
            break
        if not user_message:
            continue
        result = agent.run_turn(session_id, user_message)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
