from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROMPT_VERSION = "deepseek-shopping-parser-v1"
DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-v4-flash"


@dataclass
class DeepSeekConfig:
    api_key: str | None
    base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    model: str = DEFAULT_DEEPSEEK_MODEL
    timeout_seconds: float = 60.0
    max_retries: int = 3
    temperature: float = 0.0
    thinking: str = "disabled"

    @classmethod
    def from_env(cls) -> "DeepSeekConfig":
        return cls(
            api_key=os.environ.get("DEEPSEEK_API_KEY"),
            base_url=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL).rstrip("/"),
            model=os.environ.get("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL),
            timeout_seconds=float(os.environ.get("DEEPSEEK_TIMEOUT_SECONDS", "60")),
            max_retries=int(os.environ.get("DEEPSEEK_MAX_RETRIES", "3")),
            temperature=float(os.environ.get("DEEPSEEK_TEMPERATURE", "0")),
            thinking=os.environ.get("DEEPSEEK_THINKING", "disabled"),
        )


def load_dotenv(path: Path) -> None:
    """Minimal .env loader so the project does not require python-dotenv."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().lstrip("\ufeff")
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
