from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ParseCache:
    def __init__(self, path: Path):
        self.path = path
        self.rows = self._load()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        rows: dict[str, dict[str, Any]] = {}
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                if "cache_key" in row:
                    rows[row["cache_key"]] = row
        return rows

    def get(self, key: str) -> dict[str, Any] | None:
        return self.rows.get(key)

    def put(self, key: str, row: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stored = {"cache_key": key, **row}
        self.rows[key] = stored
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(stored, ensure_ascii=False) + "\n")
