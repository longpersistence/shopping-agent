from __future__ import annotations

from shopping_agent.agent import Agent
from shopping_agent.dialogue import has_constraint_conflict
from shopping_agent.models import CandidateDecision, ShoppingConstraints


class FakeDeepSeekClient:
    def __init__(self):
        self.config = type("Config", (), {"model": "fake-model"})()

    def parse_requirement(self, instruction, catalog):
        return (
            ShoppingConstraints(
                item_type="shirt",
                required_tags=["Barn"],
                required_manufacturer="Konopelski-Inc",
                max_price_exclusive=17,
                prefer_lowest_price=False,
                goal_summary="fake parse",
            ),
            {"model": "fake-model", "cache_hit": False},
        )

    def choose_candidate(self, instruction, constraints, ranked_candidates):
        return (
            CandidateDecision(
                selected_product_id=ranked_candidates[0]["product_id"],
                decision_type="select_candidate",
                reason="Fake model selected the top ranked valid candidate.",
                considered_candidate_ids=[p["product_id"] for p in ranked_candidates],
                confidence=1.0,
            ),
            {"model": "fake-model"},
        )

    def explain_no_match(self, instruction, constraints):
        return "No matching product is available.", {"model": "fake-model"}


class FakeToolCallingDeepSeekClient:
    def __init__(self):
        self.config = type("Config", (), {"model": "fake-tool-model"})()
        self.calls = 0

    def complete_with_tools(self, messages, tools, step_name="tool calling"):
        self.calls += 1
        if self.calls == 1:
            return (
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_search",
                            "type": "function",
                            "function": {
                                "name": "search_products",
                                "arguments": (
                                    '{"item_type":"shirt","required_tags":["Barn"],'
                                    '"required_manufacturer":"Konopelski-Inc",'
                                    '"preferred_manufacturer":null,'
                                    '"max_price_exclusive":17,'
                                    '"min_price_inclusive":null,'
                                    '"prefer_lowest_price":false}'
                                ),
                            },
                        }
                    ],
                },
                {"model": "fake-tool-model", "usage": {}},
            )
        if self.calls == 2:
            return (
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_rank",
                            "type": "function",
                            "function": {
                                "name": "rank_candidates",
                                "arguments": (
                                    '{"candidate_ids":["P0000"],'
                                    '"preferred_manufacturer":null,'
                                    '"prefer_lowest_price":false}'
                                ),
                            },
                        }
                    ],
                },
                {"model": "fake-tool-model", "usage": {}},
            )
        return (
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_select",
                        "type": "function",
                        "function": {
                            "name": "select_product",
                            "arguments": (
                                '{"product_id":"P0000",'
                                '"reason":"Only valid Barn shirt under budget.",'
                                '"considered_candidate_ids":["P0000"],'
                                '"confidence":1.0}'
                            ),
                        },
                    }
                ],
            },
            {"model": "fake-tool-model", "usage": {}},
        )


def test_agent_run_with_mocked_model(data_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("SHOPPING_AGENT_CACHE", str(tmp_path / "cache.jsonl"))
    agent = Agent(data_dir)
    agent.deepseek = FakeDeepSeekClient()
    result = agent.run("Find a shirt about Barn from Konopelski-Inc with price under $17.")
    assert result["purchased_product_id"] == "P0000"
    assert {"instruction", "purchased_product_id", "trace", "summary"}.issubset(result)
    assert any(step.get("step") == "deepseek_choose_candidate" for step in result["trace"])


def test_agent_run_with_mocked_tool_calls(data_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("SHOPPING_AGENT_CACHE", str(tmp_path / "cache.jsonl"))
    agent = Agent(data_dir)
    agent.deepseek = FakeToolCallingDeepSeekClient()
    result = agent.run("Find a shirt about Barn from Konopelski-Inc with price under $17.")
    assert result["purchased_product_id"] == "P0000"
    assert result["metadata"]["agent_mode"] == "deepseek_official_tool_calls"
    assert any(step.get("step") == "llm_tool_call" for step in result["trace"])
    assert any(step.get("step") == "local_verify" and step.get("passed") for step in result["trace"])


def test_agent_empty_instruction(data_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("SHOPPING_AGENT_CACHE", str(tmp_path / "cache.jsonl"))
    result = Agent(data_dir).run("")
    assert result["purchased_product_id"] is None
    assert any(step.get("step") == "input_check" for step in result["trace"])


def test_dialogue_detects_tool_call_constraint_conflict():
    trace = [
        {
            "step": "tool_observation",
            "tool": "check_constraints",
            "observation": {
                "can_execute": False,
                "conflicts": ["min_price_inclusive must be lower than max_price_exclusive"],
            },
        }
    ]
    assert has_constraint_conflict(trace)
