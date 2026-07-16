from __future__ import annotations

import json

from shopping_agent.catalog import ProductCatalog
from shopping_agent.models import ShoppingConstraints


def build_system_prompt(catalog: ProductCatalog) -> str:
    vocab = catalog.compact_vocab()
    schema = {
        "item_type": "shirt | mug | null",
        "required_tags": ["canonical tag strings"],
        "required_manufacturer": "canonical manufacturer string or null",
        "preferred_manufacturer": "canonical manufacturer string or null",
        "max_price_exclusive": "number or null",
        "min_price_inclusive": "number or null",
        "prefer_lowest_price": "boolean",
        "need_clarification": "boolean",
        "clarification_question": "string or null",
        "conflicts": ["strings"],
        "can_execute": "boolean",
        "goal_summary": "short English summary",
    }
    return (
        "You are a shopping requirement parser for an agent workflow. "
        "Return only one valid JSON object. Do not choose product IDs. "
        "The local tools will search, rank, and validate products.\n\n"
        "Rules:\n"
        "- 'from X' means required_manufacturer is X.\n"
        "- 'prefer X if available' means preferred_manufacturer is X, not a hard constraint.\n"
        "- 'under $17' and 'less than $17' mean max_price_exclusive is 17.\n"
        "- 'about X', 'X themed', and 'related to X' indicate required_tags contains X.\n"
        "- 'affordable' means prefer_lowest_price is true.\n"
        "- If the request lacks item type or theme, set need_clarification=true with a concise question.\n"
        "- If the request is unrelated to shopping, set can_execute=false.\n"
        "- Use canonical names from the provided vocab whenever possible.\n\n"
        f"Available vocab JSON:\n{json.dumps(vocab, ensure_ascii=False)}\n\n"
        f"Required output JSON schema example:\n{json.dumps(schema, ensure_ascii=False)}\n"
    )


def build_candidate_decision_prompt(
    instruction: str,
    constraints: ShoppingConstraints,
    ranked_candidates: list[dict],
) -> str:
    candidates = [
        {
            "product_id": product["product_id"],
            "name": product["name"],
            "item_type": product["item_type"],
            "manufacturer": product["manufacturer"],
            "price": product["price"],
            "tags": product["tags"],
        }
        for product in ranked_candidates
    ]
    schema = {
        "selected_product_id": "one product_id from candidate_ids, or null",
        "decision_type": "select_candidate | no_selection",
        "reason": "short explanation based only on candidate data",
        "considered_candidate_ids": ["candidate product IDs you compared"],
        "confidence": "number from 0 to 1",
    }
    return (
        "You are the decision step of a shopping Agent. "
        "The local tools have already filtered candidates that satisfy hard constraints. "
        "Choose exactly one product from the candidate list. Do not invent product IDs. "
        "Prefer the first-ranked candidate unless there is a clear reason from the user's stated soft preferences. "
        "Return only one valid JSON object.\n\n"
        f"User instruction:\n{instruction}\n\n"
        f"Structured constraints:\n{constraints.to_dict()}\n\n"
        f"Ranked candidate products:\n{candidates}\n\n"
        f"Required JSON schema:\n{schema}\n"
    )


def build_no_match_prompt(instruction: str, constraints: ShoppingConstraints) -> str:
    return (
        "You are explaining a shopping Agent result. "
        "No local product satisfies all mandatory constraints. "
        "Give a concise explanation and, if useful, say which constraint could be relaxed. "
        "Do not suggest a product ID.\n\n"
        f"User instruction:\n{instruction}\n\n"
        f"Structured constraints:\n{constraints.to_dict()}\n"
    )


def build_tool_agent_system_prompt(catalog: ProductCatalog) -> str:
    vocab = catalog.compact_vocab()
    return (
        "You are a single shopping Agent that uses tools to complete a purchase decision.\n"
        "You must follow a Plan-Act-Observe-Verify workflow:\n"
        "1. Understand the user's shopping goal and constraints.\n"
        "2. Call local tools to check constraints, search products, and rank candidates.\n"
        "3. Observe tool results before selecting a product.\n"
        "4. Select only a product returned by the tools, or decline/ask clarification.\n\n"
        "Hard constraints cannot be violated: item_type, required_tags, required_manufacturer, "
        "min_price_inclusive, and max_price_exclusive. Price phrases such as 'under $17' are strict: price < 17.\n"
        "Soft preferences should guide selection after hard constraints are satisfied: preferred_manufacturer and "
        "affordable/low price. If a preferred manufacturer has valid candidates, prefer it before global lowest price.\n\n"
        "Use these rules:\n"
        "- Do not invent product IDs, prices, tags, or manufacturers.\n"
        "- Do not directly answer with a product ID before calling tools.\n"
        "- If information is missing and multiple product types remain plausible, call ask_clarification.\n"
        "- If constraints conflict or no valid product exists, call decline_purchase or ask_clarification.\n"
        "- Use check_constraints when the request may be incomplete or contradictory.\n"
        "- Use search_products before rank_candidates.\n"
        "- Use select_product after observing ranked candidates.\n"
        "- The local verifier can reject an invalid selection; if rejected, choose another valid candidate or decline.\n\n"
        f"Available canonical vocabulary JSON:\n{json.dumps(vocab, ensure_ascii=False)}"
    )
