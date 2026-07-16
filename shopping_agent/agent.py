from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from shopping_agent.cache import ParseCache
from shopping_agent.catalog import ProductCatalog
from shopping_agent.config import PROMPT_VERSION, DeepSeekConfig, load_dotenv
from shopping_agent.dialogue import DialogueManager
from shopping_agent.exceptions import AgentError
from shopping_agent.llm_client import DeepSeekClient
from shopping_agent.models import AgentState, CandidateDecision, DialogueState, ShoppingConstraints
from shopping_agent.tool_calling_agent import ToolCallingShoppingAgent
from shopping_agent.tools import rank_candidates, search_products, validate_product


class Agent:
    """Shopping Agent that uses DeepSeek for parsing and local tools for decisions."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.project_dir = self.data_dir.parent
        load_dotenv(self.project_dir / ".env")
        self.catalog = ProductCatalog(self.data_dir / "products.jsonl")
        self.deepseek = DeepSeekClient(DeepSeekConfig.from_env())
        cache_path = Path(os.environ.get("SHOPPING_AGENT_CACHE", self.project_dir / "outputs" / "deepseek_parse_cache.jsonl"))
        self.cache = ParseCache(cache_path)
        self.sessions: dict[str, DialogueState] = {}
        self.dialogue = DialogueManager()

    def run(self, instruction: str) -> dict[str, Any]:
        instruction = str(instruction or "").strip()
        if not instruction:
            return self._run_legacy(instruction)
        try:
            result = ToolCallingShoppingAgent(self.deepseek, self.catalog).run(instruction)
            result.setdefault("metadata", {})
            result["metadata"]["agent_mode"] = "deepseek_official_tool_calls"
            return result
        except (AgentError, AttributeError) as exc:
            result = self._run_legacy(instruction)
            result.setdefault("metadata", {})
            result["metadata"]["agent_mode"] = "legacy_json_fallback"
            result["metadata"]["tool_calls_error"] = str(exc)
            result["trace"].insert(
                0,
                {
                    "step": "tool_calling_fallback",
                    "status": "used_legacy_json_flow",
                    "error": str(exc),
                },
            )
            return result

    def _run_legacy(self, instruction: str) -> dict[str, Any]:
        trace: list[dict[str, Any]] = []
        instruction = str(instruction or "").strip()
        if not instruction:
            return {
                "instruction": instruction,
                "purchased_product_id": None,
                "trace": [
                    {"step": "state_transition", "from": None, "to": AgentState.INIT.value},
                    {"step": "input_check", "status": "error", "message": "instruction is empty"},
                    {"step": "state_transition", "from": AgentState.INIT.value, "to": AgentState.FAILED.value},
                ],
                "summary": "No purchase was made because the instruction is empty.",
            }

        trace.append({"step": "state_transition", "from": None, "to": AgentState.INIT.value})
        try:
            constraints, llm_meta = self._parse_with_cache(instruction)
            constraints = self.catalog.normalize_constraints(constraints)
            trace.append(
                {
                    "step": "understand_requirement",
                    "status": "ok",
                    "model": llm_meta.get("model"),
                    "prompt_version": PROMPT_VERSION,
                    "cache_hit": llm_meta.get("cache_hit", False),
                    "constraints": constraints.to_dict(),
                }
            )
        except AgentError as exc:
            trace.append({"step": "understand_requirement", "status": "error", "error": str(exc)})
            trace.append({"step": "state_transition", "from": AgentState.INIT.value, "to": AgentState.FAILED.value})
            return {
                "instruction": instruction,
                "purchased_product_id": None,
                "trace": trace,
                "summary": f"No purchase was made because the language model step failed: {exc}",
            }

        if constraints.need_clarification:
            trace.append({"step": "state_transition", "from": AgentState.INIT.value, "to": AgentState.NEED_CLARIFICATION.value})
            trace.append(
                {
                    "step": "clarification",
                    "status": "needed",
                    "question": constraints.clarification_question,
                }
            )
            return {
                "instruction": instruction,
                "purchased_product_id": None,
                "trace": trace,
                "summary": constraints.clarification_question
                or "More information is needed before a product can be selected.",
            }

        if not constraints.can_execute or constraints.conflicts:
            trace.append({"step": "state_transition", "from": AgentState.INIT.value, "to": AgentState.FAILED.value})
            trace.append({"step": "constraint_check", "status": "blocked", "conflicts": constraints.conflicts})
            return {
                "instruction": instruction,
                "purchased_product_id": None,
                "trace": trace,
                "summary": "No purchase was made because the request cannot be executed: "
                + "; ".join(constraints.conflicts or ["unsupported request"]),
            }

        trace.append({"step": "state_transition", "from": AgentState.INIT.value, "to": AgentState.READY_TO_SEARCH.value})
        trace.append(
            {
                "step": "tool_call_simulation",
                "actor": "DeepSeek",
                "requested_tools": ["search_products", "rank_candidates"],
                "status": "approved_by_state_machine",
            }
        )
        trace.append(
            {
                "step": "plan",
                "actions": [
                    "search_products",
                    "rank_candidates",
                    "deepseek_choose_candidate",
                    "validate_selection",
                    "purchase_decision",
                ],
            }
        )
        candidates = search_products(self.catalog, constraints)
        trace.append(
            {
                "step": "search_products",
                "tool": "search_products",
                "candidate_count": len(candidates),
                "candidate_ids": [p["product_id"] for p in candidates],
            }
        )
        if not candidates:
            trace.append({"step": "state_transition", "from": AgentState.READY_TO_SEARCH.value, "to": AgentState.NO_MATCH.value})
            summary = "No product satisfies all mandatory constraints. No purchase was made."
            try:
                explanation, explanation_meta = self.deepseek.explain_no_match(instruction, constraints)
                trace.append(
                    {
                        "step": "explain_no_match",
                        "actor": "DeepSeek",
                        "status": "ok",
                        "model": explanation_meta.get("model"),
                        "summary": explanation,
                    }
                )
                summary = explanation
            except AgentError as exc:
                trace.append({"step": "explain_no_match", "actor": "DeepSeek", "status": "error", "error": str(exc)})
            return {
                "instruction": instruction,
                "purchased_product_id": None,
                "trace": trace,
                "summary": summary,
            }

        trace.append({"step": "state_transition", "from": AgentState.READY_TO_SEARCH.value, "to": AgentState.CANDIDATES_FOUND.value})
        ranked = rank_candidates(candidates, constraints)
        trace.append(
            {
                "step": "rank_candidates",
                "tool": "rank_candidates",
                "rule": [
                    "hard constraints first",
                    "preferred manufacturer if available",
                    "lower price",
                    "product_id tie break",
                ],
                "ranked_candidate_ids": [p["product_id"] for p in ranked],
            }
        )

        trace.append({"step": "state_transition", "from": AgentState.CANDIDATES_FOUND.value, "to": AgentState.NEED_LLM_DECISION.value})
        decision = self._choose_candidate_with_model(instruction, constraints, ranked, trace)
        ordered_for_validation = reorder_with_model_choice(ranked, decision.selected_product_id)

        trace.append({"step": "state_transition", "from": AgentState.NEED_LLM_DECISION.value, "to": AgentState.VALIDATING_SELECTION.value})
        selected: dict[str, Any] | None = None
        for product in ordered_for_validation:
            violations = validate_product(product, constraints)
            trace.append(
                {
                    "step": "validate_selection",
                    "product_id": product["product_id"],
                    "passed": not violations,
                    "violations": violations,
                }
            )
            if not violations:
                selected = product
                break

        if selected is None:
            trace.append({"step": "purchase_decision", "purchased_product_id": None})
            trace.append({"step": "state_transition", "from": AgentState.VALIDATING_SELECTION.value, "to": AgentState.NO_MATCH.value})
            return {
                "instruction": instruction,
                "purchased_product_id": None,
                "trace": trace,
                "summary": "No validated product remains after final constraint checks. No purchase was made.",
            }

        trace.append({"step": "purchase_decision", "purchased_product_id": selected["product_id"]})
        trace.append({"step": "state_transition", "from": AgentState.VALIDATING_SELECTION.value, "to": AgentState.PURCHASED.value})
        return {
            "instruction": instruction,
            "purchased_product_id": selected["product_id"],
            "trace": trace,
            "summary": build_summary(selected, constraints, len(candidates), decision),
        }

    def run_turn(self, session_id: str, user_message: str) -> dict[str, Any]:
        """Optional extension: multi-turn wrapper with local dialogue state."""
        state = self.dialogue.get(session_id)
        combined = self.dialogue.build_context_message(state, user_message)
        result = self.run(combined)
        constraints = find_constraints_in_trace(result.get("trace", []))
        state = self.dialogue.update(session_id, user_message, result, constraints)
        self.sessions[session_id] = state
        return result

    def _choose_candidate_with_model(
        self,
        instruction: str,
        constraints: ShoppingConstraints,
        ranked: list[dict[str, Any]],
        trace: list[dict[str, Any]],
    ) -> CandidateDecision:
        candidate_ids = [product["product_id"] for product in ranked]
        fallback = CandidateDecision(
            selected_product_id=ranked[0]["product_id"],
            decision_type="fallback_ranked_first",
            reason="Fallback to the first locally ranked candidate.",
            considered_candidate_ids=candidate_ids,
            confidence=0.0,
        )
        try:
            decision, metadata = self.deepseek.choose_candidate(instruction, constraints, ranked)
            if decision.selected_product_id not in candidate_ids:
                trace.append(
                    {
                        "step": "deepseek_choose_candidate",
                        "actor": "DeepSeek",
                        "status": "invalid_selection",
                        "model": metadata.get("model"),
                        "decision": decision.to_dict(),
                        "allowed_candidate_ids": candidate_ids,
                        "fallback_product_id": fallback.selected_product_id,
                    }
                )
                return fallback
            trace.append(
                {
                    "step": "deepseek_choose_candidate",
                    "actor": "DeepSeek",
                    "status": "ok",
                    "model": metadata.get("model"),
                    "decision": decision.to_dict(),
                    "allowed_candidate_ids": candidate_ids,
                }
            )
            return decision
        except AgentError as exc:
            trace.append(
                {
                    "step": "deepseek_choose_candidate",
                    "actor": "DeepSeek",
                    "status": "error",
                    "error": str(exc),
                    "fallback_product_id": fallback.selected_product_id,
                }
            )
            return fallback

    def _parse_with_cache(self, instruction: str) -> tuple[ShoppingConstraints, dict[str, Any]]:
        key_payload = {
            "instruction": instruction,
            "model": self.deepseek.config.model,
            "prompt_version": PROMPT_VERSION,
            "vocab_hash": self.catalog.vocab_hash,
        }
        cache_key = hashlib.sha256(json.dumps(key_payload, sort_keys=True).encode("utf-8")).hexdigest()
        cached = self.cache.get(cache_key)
        if cached:
            metadata = dict(cached.get("metadata", {}))
            metadata["cache_hit"] = True
            return ShoppingConstraints.from_dict(cached["constraints"]), metadata

        constraints, metadata = self.deepseek.parse_requirement(instruction, self.catalog)
        self.cache.put(
            cache_key,
            {
                "instruction": instruction,
                "constraints": constraints.to_dict(),
                "metadata": metadata,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            },
        )
        return constraints, metadata


def find_constraints_in_trace(trace: list[dict[str, Any]]) -> ShoppingConstraints | None:
    for step in trace:
        if step.get("step") == "understand_requirement" and isinstance(step.get("constraints"), dict):
            return ShoppingConstraints.from_dict(step["constraints"])
        if step.get("step") == "final_constraints" and isinstance(step.get("constraints"), dict):
            return ShoppingConstraints.from_dict(step["constraints"])
        if step.get("step") == "tool_observation":
            observation = step.get("observation")
            if isinstance(observation, dict) and isinstance(observation.get("constraints"), dict):
                return ShoppingConstraints.from_dict(observation["constraints"])
    return None


def reorder_with_model_choice(candidates: list[dict[str, Any]], selected_product_id: str | None) -> list[dict[str, Any]]:
    if not selected_product_id:
        return candidates
    selected = [product for product in candidates if product["product_id"] == selected_product_id]
    rest = [product for product in candidates if product["product_id"] != selected_product_id]
    return selected + rest


def build_summary(
    product: dict[str, Any],
    constraints: ShoppingConstraints,
    candidate_count: int,
    decision: CandidateDecision | None = None,
) -> str:
    parts = [
        f"Selected {product['product_id']} ({product['name']})",
        f"because it is a {product['item_type']}",
    ]
    if constraints.required_tags:
        parts.append(f"with required tag(s) {', '.join(constraints.required_tags)}")
    parts.append(f"made by {product['manufacturer']}")
    parts.append(f"priced at ${product['price']:.2f}")
    if constraints.max_price_exclusive is not None:
        parts.append(f"below the ${constraints.max_price_exclusive:g} limit")
    if constraints.preferred_manufacturer and product["manufacturer"] == constraints.preferred_manufacturer:
        parts.append(f"and it satisfies the preferred manufacturer {constraints.preferred_manufacturer}")
    if decision and decision.reason:
        parts.append(f"DeepSeek decision rationale: {decision.reason}")
    parts.append(f"from {candidate_count} valid candidate(s).")
    return " ".join(parts)
