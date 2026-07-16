from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from shopping_agent.utils import nullable_float, nullable_str


@dataclass
class ShoppingConstraints:
    item_type: str | None = None
    required_tags: list[str] = field(default_factory=list)
    required_manufacturer: str | None = None
    preferred_manufacturer: str | None = None
    max_price_exclusive: float | None = None
    min_price_inclusive: float | None = None
    prefer_lowest_price: bool = True
    need_clarification: bool = False
    clarification_question: str | None = None
    conflicts: list[str] = field(default_factory=list)
    can_execute: bool = True
    goal_summary: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShoppingConstraints":
        return cls(
            item_type=nullable_str(data.get("item_type")),
            required_tags=[str(x).strip() for x in data.get("required_tags", []) if str(x).strip()],
            required_manufacturer=nullable_str(data.get("required_manufacturer")),
            preferred_manufacturer=nullable_str(data.get("preferred_manufacturer")),
            max_price_exclusive=nullable_float(data.get("max_price_exclusive")),
            min_price_inclusive=nullable_float(data.get("min_price_inclusive")),
            prefer_lowest_price=bool(data.get("prefer_lowest_price", True)),
            need_clarification=bool(data.get("need_clarification", False)),
            clarification_question=nullable_str(data.get("clarification_question")),
            conflicts=[str(x).strip() for x in data.get("conflicts", []) if str(x).strip()],
            can_execute=bool(data.get("can_execute", True)),
            goal_summary=str(data.get("goal_summary", "")).strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AgentState(str, Enum):
    INIT = "INIT"
    NEED_CLARIFICATION = "NEED_CLARIFICATION"
    READY_TO_SEARCH = "READY_TO_SEARCH"
    CANDIDATES_FOUND = "CANDIDATES_FOUND"
    NEED_LLM_DECISION = "NEED_LLM_DECISION"
    VALIDATING_SELECTION = "VALIDATING_SELECTION"
    PURCHASED = "PURCHASED"
    NO_MATCH = "NO_MATCH"
    FAILED = "FAILED"


@dataclass
class CandidateDecision:
    selected_product_id: str | None = None
    decision_type: str = "select_candidate"
    reason: str = ""
    considered_candidate_ids: list[str] = field(default_factory=list)
    confidence: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CandidateDecision":
        confidence = data.get("confidence")
        try:
            confidence_value = float(confidence) if confidence is not None else None
        except (TypeError, ValueError):
            confidence_value = None
        return cls(
            selected_product_id=nullable_str(data.get("selected_product_id")),
            decision_type=str(data.get("decision_type", "select_candidate")).strip() or "select_candidate",
            reason=str(data.get("reason", "")).strip(),
            considered_candidate_ids=[
                str(x).strip() for x in data.get("considered_candidate_ids", []) if str(x).strip()
            ],
            confidence=confidence_value,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DialogueState:
    session_id: str
    status: AgentState = AgentState.INIT
    constraints: ShoppingConstraints | None = None
    last_question: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "status": self.status.value,
            "constraints": self.constraints.to_dict() if self.constraints else None,
            "last_question": self.last_question,
            "history": self.history,
        }
