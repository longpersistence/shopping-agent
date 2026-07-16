from __future__ import annotations

from typing import Any


def deepseek_tool_schemas() -> list[dict[str, Any]]:
    """Tool schemas exposed to DeepSeek's OpenAI-compatible Tool Calls API."""
    nullable_string = {"type": ["string", "null"]}
    nullable_number = {"type": ["number", "null"]}

    constraints_properties: dict[str, Any] = {
        "item_type": {
            "type": ["string", "null"],
            "description": "Canonical product type, usually shirt or mug. Null if unknown.",
        },
        "required_tags": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Mandatory product tags such as Barn, Nature, Person.",
        },
        "required_manufacturer": {
            **nullable_string,
            "description": "Hard manufacturer constraint from wording like 'from X'.",
        },
        "preferred_manufacturer": {
            **nullable_string,
            "description": "Soft manufacturer preference from wording like 'prefer X if available'.",
        },
        "max_price_exclusive": {
            **nullable_number,
            "description": "Strict upper price bound. 'under $17' means 17.",
        },
        "min_price_inclusive": {
            **nullable_number,
            "description": "Inclusive lower price bound, if the user requested one.",
        },
        "prefer_lowest_price": {
            "type": "boolean",
            "description": "True when the user asks for affordable or cheap products.",
        },
    }

    constraints_required = [
        "item_type",
        "required_tags",
        "required_manufacturer",
        "preferred_manufacturer",
        "max_price_exclusive",
        "min_price_inclusive",
        "prefer_lowest_price",
    ]

    return [
        {
            "type": "function",
            "function": {
                "name": "check_constraints",
                "description": "Check whether the current shopping constraints are executable or need clarification.",
                "parameters": {
                    "type": "object",
                    "properties": constraints_properties,
                    "required": constraints_required,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_products",
                "description": "Search the local catalog using mandatory constraints. This tool returns real products only.",
                "parameters": {
                    "type": "object",
                    "properties": constraints_properties,
                    "required": constraints_required,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "rank_candidates",
                "description": "Rank valid candidates using preferred manufacturer, price, and product_id tie break.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "candidate_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Candidate product IDs from search_products. Use an empty list to rank all current candidates.",
                        },
                        "preferred_manufacturer": {
                            **nullable_string,
                            "description": "Soft preferred manufacturer.",
                        },
                        "prefer_lowest_price": {
                            "type": "boolean",
                            "description": "Whether low price should be considered after mandatory constraints and preferred manufacturer.",
                        },
                    },
                    "required": ["candidate_ids", "preferred_manufacturer", "prefer_lowest_price"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_product_details",
                "description": "Read details for candidate product IDs before comparing or explaining a decision.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "product_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Product IDs to inspect.",
                        }
                    },
                    "required": ["product_ids"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "select_product",
                "description": "Select one candidate product. The local verifier will approve or reject it.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "product_id": {"type": ["string", "null"]},
                        "reason": {
                            "type": "string",
                            "description": "Short reason based only on tool observations.",
                        },
                        "considered_candidate_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "confidence": {"type": ["number", "null"]},
                    },
                    "required": ["product_id", "reason", "considered_candidate_ids", "confidence"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "decline_purchase",
                "description": "Use when no product can satisfy the mandatory constraints.",
                "parameters": {
                    "type": "object",
                    "properties": {"reason": {"type": "string"}},
                    "required": ["reason"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "ask_clarification",
                "description": "Ask the user a concise clarification question when the request is missing required information or has conflicts.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string"},
                        "missing_fields": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": ["question", "missing_fields"],
                },
            },
        },
    ]
