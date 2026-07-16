from __future__ import annotations

import os

import pytest

from shopping_agent.agent import Agent


@pytest.mark.integration
def test_deepseek_api_single_case(data_dir, tmp_path, monkeypatch):
    if not os.environ.get("DEEPSEEK_API_KEY"):
        pytest.skip("DEEPSEEK_API_KEY is not set in the process environment.")
    monkeypatch.setenv("SHOPPING_AGENT_CACHE", str(tmp_path / "cache.jsonl"))
    result = Agent(data_dir).run("Find a shirt about Barn from Konopelski-Inc with price under $17.")
    assert result["purchased_product_id"] == "P0000"
