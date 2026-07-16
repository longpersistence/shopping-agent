from __future__ import annotations

import json
from typing import Any

from shopping_agent.catalog import ProductCatalog
from shopping_agent.config import PROMPT_VERSION
from shopping_agent.exceptions import LLMResponseError
from shopping_agent.llm_client import DeepSeekClient
from shopping_agent.models import AgentState, CandidateDecision, ShoppingConstraints
from shopping_agent.prompts import build_tool_agent_system_prompt
from shopping_agent.tool_executor import ToolExecutionContext, ToolExecutor
from shopping_agent.tool_schemas import deepseek_tool_schemas
from shopping_agent.tools import validate_product


MAX_AGENT_STEPS = 8
MAX_SELECTION_RETRIES = 2


class ToolCallingShoppingAgent:
    """DeepSeek official Tool Calls runner with local verification."""

    def __init__(self, deepseek: DeepSeekClient, catalog: ProductCatalog):
        self.deepseek = deepseek
        self.catalog = catalog
        self.executor = ToolExecutor(catalog)
        self.tools = deepseek_tool_schemas()

    def run(self, instruction: str) -> dict[str, Any]:
        trace: list[dict[str, Any]] = [
            {"step": "state_transition", "from": None, "to": AgentState.INIT.value},
            {
                "step": "agent_mode",
                "mode": "deepseek_official_tool_calls",
                "prompt_version": PROMPT_VERSION,
            },
        ]
        context = ToolExecutionContext(instruction=instruction, catalog=self.catalog)
        understood_logged = False
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_tool_agent_system_prompt(self.catalog)},
            {"role": "user", "content": instruction},
        ]

        current_state = AgentState.INIT.value
        for step_index in range(1, MAX_AGENT_STEPS + 1):
            assistant_message, metadata = self.deepseek.complete_with_tools(messages, self.tools)
            trace.append(
                {
                    "step": "llm_response",
                    "model": metadata.get("model"),
                    "agent_step": step_index,
                    "has_tool_calls": bool(assistant_message.get("tool_calls")),
                    "usage": metadata.get("usage", {}),
                }
            )
            messages.append(compact_assistant_message(assistant_message))

            tool_calls = assistant_message.get("tool_calls") or []
            if not tool_calls:
                content = str(assistant_message.get("content") or "").strip()
                if content and context.decision and context.decision.selected_product_id:
                    selected = self.catalog.get_product_by_id(context.decision.selected_product_id)
                    if selected is not None:
                        return self._build_purchase_result(instruction, selected, context, trace)
                raise LLMResponseError("DeepSeek did not call a required tool.")

            for tool_call in tool_calls:
                tool_call_id = str(tool_call.get("id", ""))
                function = tool_call.get("function", {})
                tool_name = str(function.get("name", ""))
                arguments = parse_tool_arguments(function.get("arguments"))
                trace.append(
                    {
                        "step": "llm_tool_call",
                        "tool_call_id": tool_call_id,
                        "tool": tool_name,
                        "arguments": arguments,
                    }
                )

                observation = self.executor.execute(tool_name, arguments, context)
                if not understood_logged and isinstance(observation.get("constraints"), dict):
                    trace.append(
                        {
                            "step": "understand_requirement",
                            "status": "ok",
                            "model": self.deepseek.config.model,
                            "prompt_version": PROMPT_VERSION,
                            "source": "deepseek_tool_call_arguments",
                            "constraints": observation["constraints"],
                        }
                    )
                    understood_logged = True
                if tool_name == "search_products":
                    next_state = AgentState.CANDIDATES_FOUND.value if context.candidates else AgentState.NO_MATCH.value
                    trace.append({"step": "state_transition", "from": current_state, "to": next_state})
                    current_state = next_state
                elif tool_name == "rank_candidates":
                    trace.append({"step": "state_transition", "from": current_state, "to": AgentState.NEED_LLM_DECISION.value})
                    current_state = AgentState.NEED_LLM_DECISION.value
                elif tool_name == "select_product":
                    trace.append(
                        {
                            "step": "state_transition",
                            "from": current_state,
                            "to": AgentState.VALIDATING_SELECTION.value,
                        }
                    )
                    current_state = AgentState.VALIDATING_SELECTION.value
                    observation = self._validate_model_selection(observation, context, trace)
                    if observation.get("status") == "accepted":
                        selected = self.catalog.get_product_by_id(str(context.decision.selected_product_id))
                        if selected is None:
                            raise LLMResponseError("Accepted selection is missing from the catalog.")
                        messages.append(tool_message(tool_call_id, observation))
                        return self._build_purchase_result(instruction, selected, context, trace)
                    context.selection_retries += 1
                    if context.selection_retries > MAX_SELECTION_RETRIES:
                        messages.append(tool_message(tool_call_id, observation))
                        return self._build_no_purchase_result(
                            instruction,
                            "The model could not produce a valid product selection after local verification.",
                            trace,
                            context,
                        )
                elif tool_name == "decline_purchase":
                    messages.append(tool_message(tool_call_id, observation))
                    return self._build_no_purchase_result(
                        instruction,
                        context.decline_reason or "No product satisfies all mandatory constraints.",
                        trace,
                        context,
                    )
                elif tool_name == "ask_clarification":
                    trace.append({"step": "clarification", "status": "needed", "question": context.clarification_question})
                    messages.append(tool_message(tool_call_id, observation))
                    return self._build_no_purchase_result(
                        instruction,
                        context.clarification_question or "More information is needed before a product can be selected.",
                        trace,
                        context,
                    )

                trace.append({"step": "tool_observation", "tool": tool_name, "observation": observation})
                messages.append(tool_message(tool_call_id, observation))

        return self._build_no_purchase_result(
            instruction,
            "No purchase was made because the agent exceeded the maximum tool-calling steps.",
            trace,
            context,
        )

    def _validate_model_selection(
        self,
        observation: dict[str, Any],
        context: ToolExecutionContext,
        trace: list[dict[str, Any]],
    ) -> dict[str, Any]:
        decision = context.decision or CandidateDecision(decision_type="no_selection")
        selected_id = decision.selected_product_id
        allowed_ids = context.ranked_candidate_ids or context.candidate_ids
        violations: list[str] = []
        selected = self.catalog.get_product_by_id(selected_id) if selected_id else None
        if not selected_id:
            violations.append("selected_product_id is required")
        elif selected_id not in allowed_ids:
            violations.append("selected product is not in the current candidate set")
        if selected is None:
            violations.append("selected product does not exist in the catalog")
        elif context.constraints is not None:
            violations.extend(validate_product(selected, context.constraints))

        status = "accepted" if not violations else "rejected"
        verification = {
            **observation,
            "status": status,
            "violations": violations,
            "selected_product_id": selected_id,
            "remaining_candidate_ids": [product_id for product_id in allowed_ids if product_id != selected_id],
        }
        trace.append(
            {
                "step": "local_verify",
                "product_id": selected_id,
                "passed": not violations,
                "violations": violations,
            }
        )
        trace.append({"step": "tool_observation", "tool": "select_product", "observation": verification})
        return verification

    def _build_purchase_result(
        self,
        instruction: str,
        selected: dict[str, Any],
        context: ToolExecutionContext,
        trace: list[dict[str, Any]],
    ) -> dict[str, Any]:
        trace.append({"step": "purchase_decision", "purchased_product_id": selected["product_id"]})
        trace.append({"step": "state_transition", "from": AgentState.VALIDATING_SELECTION.value, "to": AgentState.PURCHASED.value})
        return {
            "instruction": instruction,
            "purchased_product_id": selected["product_id"],
            "trace": trace,
            "summary": build_tool_calling_summary(selected, context),
        }

    def _build_no_purchase_result(
        self,
        instruction: str,
        summary: str,
        trace: list[dict[str, Any]],
        context: ToolExecutionContext,
    ) -> dict[str, Any]:
        trace.append({"step": "purchase_decision", "purchased_product_id": None})
        if context.constraints:
            trace.append({"step": "final_constraints", "constraints": context.constraints.to_dict()})
        return {
            "instruction": instruction,
            "purchased_product_id": None,
            "trace": trace,
            "summary": summary,
        }


def compact_assistant_message(message: dict[str, Any]) -> dict[str, Any]:
    compact = {"role": "assistant", "content": message.get("content")}
    if message.get("tool_calls"):
        compact["tool_calls"] = message["tool_calls"]
    return compact


def tool_message(tool_call_id: str, observation: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": json.dumps(observation, ensure_ascii=False),
    }


def parse_tool_arguments(raw_arguments: Any) -> dict[str, Any]:
    if isinstance(raw_arguments, dict):
        return raw_arguments
    if raw_arguments is None:
        return {}
    try:
        value = json.loads(str(raw_arguments))
    except json.JSONDecodeError as exc:
        raise LLMResponseError(f"Tool arguments are not valid JSON: {raw_arguments}") from exc
    if not isinstance(value, dict):
        raise LLMResponseError("Tool arguments must decode to a JSON object.")
    return value


def build_tool_calling_summary(selected: dict[str, Any], context: ToolExecutionContext) -> str:
    constraints = context.constraints or ShoppingConstraints()
    decision_reason = context.decision.reason if context.decision else ""
    parts = [
        f"Selected {selected['product_id']} ({selected['name']})",
        f"because it is a {selected['item_type']}",
    ]
    if constraints.required_tags:
        parts.append(f"with required tag(s) {', '.join(constraints.required_tags)}")
    parts.append(f"made by {selected['manufacturer']}")
    parts.append(f"priced at ${selected['price']:.2f}")
    if constraints.max_price_exclusive is not None:
        parts.append(f"below the ${constraints.max_price_exclusive:g} limit")
    if constraints.preferred_manufacturer and selected["manufacturer"] == constraints.preferred_manufacturer:
        parts.append(f"and it matches the preferred manufacturer {constraints.preferred_manufacturer}")
    if decision_reason:
        parts.append(f"DeepSeek selected it after observing tool results: {decision_reason}")
    parts.append("The selection passed local constraint verification.")
    return " ".join(parts)
