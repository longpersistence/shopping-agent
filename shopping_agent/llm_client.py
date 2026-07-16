from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

from shopping_agent.catalog import ProductCatalog
from shopping_agent.config import PROMPT_VERSION, DeepSeekConfig
from shopping_agent.exceptions import LLMConfigurationError, LLMResponseError
from shopping_agent.models import CandidateDecision, ShoppingConstraints
from shopping_agent.prompts import build_candidate_decision_prompt, build_no_match_prompt, build_system_prompt


class DeepSeekClient:
    def __init__(self, config: DeepSeekConfig):
        self.config = config

    def parse_requirement(self, instruction: str, catalog: ProductCatalog) -> tuple[ShoppingConstraints, dict[str, Any]]:
        if not self.config.api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY is not configured.")

        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": build_system_prompt(catalog)},
                {"role": "user", "content": instruction},
            ],
            "temperature": self.config.temperature,
            "stream": False,
            "response_format": {"type": "json_object"},
            "thinking": {"type": self.config.thinking},
            "max_tokens": 800,
        }
        url = f"{self.config.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        started = time.time()
        for attempt in range(1, self.config.max_retries + 1):
            try:
                data = post_json(url, headers, payload, self.config.timeout_seconds)
                content = data["choices"][0]["message"].get("content", "")
                if not content:
                    raise LLMResponseError("DeepSeek returned empty content.")
                constraints = ShoppingConstraints.from_dict(extract_json_object(content))
                metadata = {
                    "model": self.config.model,
                    "prompt_version": PROMPT_VERSION,
                    "elapsed_seconds": round(time.time() - started, 3),
                    "attempt": attempt,
                    "usage": data.get("usage", {}),
                    "cache_hit": False,
                }
                return constraints, metadata
            except (OSError, KeyError, ValueError, LLMResponseError) as exc:
                last_error = exc
                if attempt >= self.config.max_retries:
                    break
                time.sleep(min(2 ** (attempt - 1), 8))
        raise LLMResponseError(f"DeepSeek parsing failed: {last_error}")

    def choose_candidate(
        self,
        instruction: str,
        constraints: ShoppingConstraints,
        ranked_candidates: list[dict[str, Any]],
    ) -> tuple[CandidateDecision, dict[str, Any]]:
        if not self.config.api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY is not configured.")
        if not ranked_candidates:
            return CandidateDecision(decision_type="no_selection"), {"model": self.config.model}

        content, metadata = self._complete_json(
            build_candidate_decision_prompt(instruction, constraints, ranked_candidates),
            max_tokens=600,
            step_name="candidate decision",
        )
        return CandidateDecision.from_dict(content), metadata

    def explain_no_match(self, instruction: str, constraints: ShoppingConstraints) -> tuple[str, dict[str, Any]]:
        if not self.config.api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY is not configured.")
        text, metadata = self._complete_text(build_no_match_prompt(instruction, constraints), max_tokens=250)
        return text.strip(), metadata

    def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        step_name: str = "tool calling",
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not self.config.api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY is not configured.")
        payload = {
            "model": self.config.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": self.config.temperature,
            "stream": False,
            "thinking": {"type": self.config.thinking},
            "max_tokens": 1000,
        }
        data, metadata = self._post_with_retry(payload, step_name)
        message = data["choices"][0]["message"]
        if not isinstance(message, dict):
            raise LLMResponseError("DeepSeek tool-calling response message is not an object.")
        return message, metadata

    def _complete_json(self, prompt: str, max_tokens: int, step_name: str) -> tuple[dict[str, Any], dict[str, Any]]:
        payload = {
            "model": self.config.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.config.temperature,
            "stream": False,
            "response_format": {"type": "json_object"},
            "thinking": {"type": self.config.thinking},
            "max_tokens": max_tokens,
        }
        data, metadata = self._post_with_retry(payload, step_name)
        content = data["choices"][0]["message"].get("content", "")
        if not content:
            raise LLMResponseError(f"DeepSeek returned empty content for {step_name}.")
        return extract_json_object(content), metadata

    def _complete_text(self, prompt: str, max_tokens: int) -> tuple[str, dict[str, Any]]:
        payload = {
            "model": self.config.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.config.temperature,
            "stream": False,
            "thinking": {"type": self.config.thinking},
            "max_tokens": max_tokens,
        }
        data, metadata = self._post_with_retry(payload, "no-match explanation")
        content = data["choices"][0]["message"].get("content", "")
        if not content:
            raise LLMResponseError("DeepSeek returned empty no-match explanation.")
        return content, metadata

    def _post_with_retry(self, payload: dict[str, Any], step_name: str) -> tuple[dict[str, Any], dict[str, Any]]:
        url = f"{self.config.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        last_error: Exception | None = None
        started = time.time()
        for attempt in range(1, self.config.max_retries + 1):
            try:
                data = post_json(url, headers, payload, self.config.timeout_seconds)
                metadata = {
                    "model": self.config.model,
                    "prompt_version": PROMPT_VERSION,
                    "elapsed_seconds": round(time.time() - started, 3),
                    "attempt": attempt,
                    "usage": data.get("usage", {}),
                    "cache_hit": False,
                }
                return data, metadata
            except (OSError, KeyError, ValueError, LLMResponseError) as exc:
                last_error = exc
                if attempt >= self.config.max_retries:
                    break
                time.sleep(min(2 ** (attempt - 1), 8))
        raise LLMResponseError(f"DeepSeek {step_name} failed: {last_error}")


def post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        if exc.code >= 500 or exc.code == 429:
            raise LLMResponseError(f"DeepSeek temporary error HTTP {exc.code}: {raw[:500]}") from exc
        raise LLMResponseError(f"DeepSeek request failed HTTP {exc.code}: {raw[:500]}") from exc


def extract_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise LLMResponseError("Model JSON output must be an object.")
    return value
