from __future__ import annotations

from shopping_agent.catalog import ProductCatalog
from shopping_agent.models import ShoppingConstraints
from shopping_agent.tools import search_products, validate_product


def test_search_filters_hard_constraints(data_dir):
    catalog = ProductCatalog(data_dir / "products.jsonl")
    constraints = ShoppingConstraints(
        item_type="shirt",
        required_tags=["Barn"],
        required_manufacturer="Konopelski-Inc",
        max_price_exclusive=17,
    )
    products = search_products(catalog, constraints)
    assert [p["product_id"] for p in products] == ["P0000"]
    assert validate_product(products[0], constraints) == []


def test_price_upper_bound_is_exclusive(data_dir):
    catalog = ProductCatalog(data_dir / "products.jsonl")
    constraints = ShoppingConstraints(item_type="shirt", required_tags=["Barn"], max_price_exclusive=10.99)
    assert search_products(catalog, constraints) == []
