from __future__ import annotations

from typing import Any

from shopping_agent.catalog import ProductCatalog
from shopping_agent.models import ShoppingConstraints
from shopping_agent.utils import normalize_text


def search_products(catalog: ProductCatalog, constraints: ShoppingConstraints) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    required_tags = {normalize_text(tag) for tag in constraints.required_tags}
    for product in catalog.products:
        if constraints.item_type and product["item_type"] != constraints.item_type:
            continue
        if constraints.required_manufacturer and product["manufacturer"] != constraints.required_manufacturer:
            continue
        if constraints.max_price_exclusive is not None and product["price"] >= constraints.max_price_exclusive:
            continue
        if constraints.min_price_inclusive is not None and product["price"] < constraints.min_price_inclusive:
            continue
        product_tags = {normalize_text(tag) for tag in product["tags"]}
        if required_tags and not required_tags.issubset(product_tags):
            continue
        candidates.append(product)
    return candidates


def rank_candidates(candidates: list[dict[str, Any]], constraints: ShoppingConstraints) -> list[dict[str, Any]]:
    preferred = constraints.preferred_manufacturer
    preferred_available = bool(preferred and any(p["manufacturer"] == preferred for p in candidates))

    def key(product: dict[str, Any]) -> tuple[int, float, str]:
        preferred_penalty = 0
        if preferred_available:
            preferred_penalty = 0 if product["manufacturer"] == preferred else 1
        return (preferred_penalty, float(product["price"]), product["product_id"])

    return sorted(candidates, key=key)


def validate_product(product: dict[str, Any], constraints: ShoppingConstraints) -> list[str]:
    violations: list[str] = []
    if constraints.item_type and product["item_type"] != constraints.item_type:
        violations.append(f"item_type must be {constraints.item_type}")
    if constraints.required_manufacturer and product["manufacturer"] != constraints.required_manufacturer:
        violations.append(f"manufacturer must be {constraints.required_manufacturer}")
    if constraints.max_price_exclusive is not None and product["price"] >= constraints.max_price_exclusive:
        violations.append(f"price must be < {constraints.max_price_exclusive}")
    if constraints.min_price_inclusive is not None and product["price"] < constraints.min_price_inclusive:
        violations.append(f"price must be >= {constraints.min_price_inclusive}")
    product_tags = {normalize_text(tag) for tag in product["tags"]}
    for tag in constraints.required_tags:
        if normalize_text(tag) not in product_tags:
            violations.append(f"missing required tag {tag}")
    return violations
