from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from shopping_agent.catalog import ProductCatalog
from shopping_agent.models import CandidateDecision, ShoppingConstraints
from shopping_agent.tools import rank_candidates, search_products, validate_product
from shopping_agent.utils import normalize_text


MAX_CANDIDATE_DETAILS = 12


@dataclass
class ToolExecutionContext:
    instruction: str
    catalog: ProductCatalog
    constraints: ShoppingConstraints | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    ranked_candidates: list[dict[str, Any]] = field(default_factory=list)
    decision: CandidateDecision | None = None
    clarification_question: str | None = None
    decline_reason: str | None = None
    selection_retries: int = 0

    @property
    def candidate_ids(self) -> list[str]:
        return [product["product_id"] for product in self.candidates]

    @property
    def ranked_candidate_ids(self) -> list[str]:
        return [product["product_id"] for product in self.ranked_candidates]


class ToolExecutor:
    def __init__(self, catalog: ProductCatalog):
        self.catalog = catalog

    def execute(self, name: str, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        if name == "check_constraints":
            return self._check_constraints(args, context)
        if name == "search_products":
            return self._search_products(args, context)
        if name == "rank_candidates":
            return self._rank_candidates(args, context)
        if name == "get_product_details":
            return self._get_product_details(args)
        if name == "select_product":
            return self._select_product(args, context)
        if name == "decline_purchase":
            return self._decline_purchase(args, context)
        if name == "ask_clarification":
            return self._ask_clarification(args, context)
        return {"status": "error", "error": f"Unknown tool: {name}"}

    def _check_constraints(self, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        constraints = self._constraints_from_args(args, context)
        context.constraints = constraints
        missing_fields: list[str] = []
        conflicts = list(constraints.conflicts)

        if constraints.item_type is None:
            missing_fields.append("item_type")
        if constraints.min_price_inclusive is not None and constraints.max_price_exclusive is not None:
            if constraints.min_price_inclusive >= constraints.max_price_exclusive:
                conflicts.append("min_price_inclusive must be lower than max_price_exclusive")
        for tag in constraints.required_tags:
            if normalize_text(tag) not in self.catalog.tag_map:
                conflicts.append(f"Unknown required tag: {tag}")
        for manufacturer in [constraints.required_manufacturer, constraints.preferred_manufacturer]:
            if manufacturer and normalize_text(manufacturer) not in self.catalog.manufacturer_map:
                conflicts.append(f"Unknown manufacturer: {manufacturer}")

        can_execute = not conflicts and not missing_fields and constraints.can_execute
        return {
            "status": "ok",
            "can_execute": can_execute,
            "missing_fields": missing_fields,
            "conflicts": conflicts,
            "constraints": constraints.to_dict(),
        }

    def _search_products(self, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        constraints = self._constraints_from_args(args, context)
        context.constraints = constraints
        candidates = search_products(self.catalog, constraints)
        context.candidates = candidates
        context.ranked_candidates = []
        return {
            "status": "ok",
            "candidate_count": len(candidates),
            "candidate_ids": [product["product_id"] for product in candidates],
            "constraints": constraints.to_dict(),
            "candidates": [public_product(product) for product in candidates[:MAX_CANDIDATE_DETAILS]],
        }

    def _rank_candidates(self, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        if context.constraints is None:
            context.constraints = ShoppingConstraints()
        if args.get("preferred_manufacturer") is not None:
            context.constraints.preferred_manufacturer = self.catalog.canonical_manufacturer(
                str(args.get("preferred_manufacturer"))
            )
        if "prefer_lowest_price" in args:
            context.constraints.prefer_lowest_price = bool(args.get("prefer_lowest_price"))

        candidate_ids = [str(x) for x in args.get("candidate_ids", []) if str(x).strip()]
        source = context.candidates
        if candidate_ids:
            candidate_set = set(candidate_ids)
            source = [product for product in context.candidates if product["product_id"] in candidate_set]
        if not source:
            source = context.candidates

        ranked = rank_candidates(source, context.constraints)
        context.ranked_candidates = ranked
        return {
            "status": "ok",
            "ranked_candidate_ids": [product["product_id"] for product in ranked],
            "ranking_rule": [
                "mandatory constraints are already filtered",
                "preferred manufacturer if available",
                "lower price",
                "product_id tie break",
            ],
            "ranked_candidates": [
                ranked_product_evidence(product, context.constraints, index + 1)
                for index, product in enumerate(ranked[:MAX_CANDIDATE_DETAILS])
            ],
        }

    def _get_product_details(self, args: dict[str, Any]) -> dict[str, Any]:
        product_ids = [str(x) for x in args.get("product_ids", []) if str(x).strip()]
        products = []
        missing = []
        for product_id in product_ids:
            product = self.catalog.get_product_by_id(product_id)
            if product is None:
                missing.append(product_id)
            else:
                products.append(public_product(product))
        return {"status": "ok", "products": products, "missing_product_ids": missing}

    def _select_product(self, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        decision = CandidateDecision.from_dict(
            {
                "selected_product_id": args.get("product_id"),
                "reason": args.get("reason", ""),
                "considered_candidate_ids": args.get("considered_candidate_ids", []),
                "confidence": args.get("confidence"),
            }
        )
        context.decision = decision
        return {
            "status": "pending_local_validation",
            "decision": decision.to_dict(),
            "allowed_candidate_ids": context.ranked_candidate_ids or context.candidate_ids,
        }

    def _decline_purchase(self, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        reason = str(args.get("reason", "")).strip() or "No product satisfies all mandatory constraints."
        context.decline_reason = reason
        return {"status": "declined", "reason": reason}

    def _ask_clarification(self, args: dict[str, Any], context: ToolExecutionContext) -> dict[str, Any]:
        question = str(args.get("question", "")).strip() or "Could you clarify your shopping requirement?"
        context.clarification_question = question
        return {
            "status": "clarification_needed",
            "question": question,
            "missing_fields": [str(x) for x in args.get("missing_fields", [])],
        }

    def _constraints_from_args(
        self,
        args: dict[str, Any],
        context: ToolExecutionContext,
    ) -> ShoppingConstraints:
        previous = context.constraints.to_dict() if context.constraints else {}
        merged = {**previous, **args}
        constraints = ShoppingConstraints.from_dict(merged)
        normalized = self.catalog.normalize_constraints(constraints)
        if (
            normalized.required_manufacturer
            and normalized.preferred_manufacturer
            and normalized.required_manufacturer == normalized.preferred_manufacturer
        ):
            normalized.preferred_manufacturer = None
        return normalized


def public_product(product: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_id": product["product_id"],
        "name": product["name"],
        "item_type": product["item_type"],
        "manufacturer": product["manufacturer"],
        "price": product["price"],
        "tags": product["tags"],
    }


def ranked_product_evidence(
    product: dict[str, Any],
    constraints: ShoppingConstraints,
    local_rank: int,
) -> dict[str, Any]:
    return {
        **public_product(product),
        "local_rank": local_rank,
        "preferred_manufacturer_matched": bool(
            constraints.preferred_manufacturer and product["manufacturer"] == constraints.preferred_manufacturer
        ),
        "hard_constraint_violations": validate_product(product, constraints),
    }
