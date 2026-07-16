from __future__ import annotations

from shopping_agent.models import AgentState, DialogueState, ShoppingConstraints


class DialogueManager:
    """Small in-memory dialogue state manager for optional multi-turn use."""

    def __init__(self) -> None:
        self.sessions: dict[str, DialogueState] = {}

    def get(self, session_id: str) -> DialogueState:
        state = self.sessions.get(session_id)
        if state is None:
            state = DialogueState(session_id=session_id)
            self.sessions[session_id] = state
        return state

    def update(
        self,
        session_id: str,
        user_message: str,
        result: dict,
        constraints: ShoppingConstraints | None,
    ) -> DialogueState:
        state = self.get(session_id)
        if constraints is not None:
            state.constraints = constraints
        state.history.append({"user": user_message, "result": result})
        if result.get("purchased_product_id"):
            state.status = AgentState.PURCHASED
            state.last_question = None
        elif any(step.get("step") == "clarification" for step in result.get("trace", [])):
            state.status = AgentState.NEED_CLARIFICATION
            state.last_question = result.get("summary")
        elif has_constraint_conflict(result.get("trace", [])):
            state.status = AgentState.FAILED
        else:
            state.status = AgentState.NO_MATCH
        return state

    @staticmethod
    def build_context_message(state: DialogueState, user_message: str) -> str:
        if not state.constraints and not state.history:
            return user_message
        return (
            "This is a multi-turn shopping conversation.\n"
            f"Current structured state: {state.to_dict()}\n"
            f"New user message: {user_message}\n"
            "Update or override the state based on the new message. "
            "If enough information is available, continue with product search and selection."
        )


def has_constraint_conflict(trace: list[dict]) -> bool:
    for step in trace:
        if step.get("step") == "constraint_check":
            return True
        if step.get("step") != "tool_observation" or step.get("tool") != "check_constraints":
            continue
        observation = step.get("observation")
        if not isinstance(observation, dict):
            continue
        if observation.get("conflicts"):
            return True
        if observation.get("can_execute") is False and observation.get("missing_fields"):
            return False
        if observation.get("can_execute") is False:
            return True
    return False
