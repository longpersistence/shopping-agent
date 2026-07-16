from __future__ import annotations

from shopping_agent.catalog import ProductCatalog
from shopping_agent.models import ShoppingConstraints
from shopping_agent.tools import rank_candidates, search_products


def test_preferred_manufacturer_wins_when_available(data_dir):
    catalog = ProductCatalog(data_dir / "products.jsonl")
    constraints = ShoppingConstraints(
        item_type="mug",
        required_tags=["Nature"],
        preferred_manufacturer="OHara-Group",
    )
    ranked = rank_candidates(search_products(catalog, constraints), constraints)
    assert ranked[0]["manufacturer"] == "OHara-Group"
    assert ranked[0]["product_id"] == "P0047"


def test_lowest_price_then_product_id_without_preference(data_dir):
    catalog = ProductCatalog(data_dir / "products.jsonl")
    constraints = ShoppingConstraints(item_type="mug", required_tags=["Person"], max_price_exclusive=24)
    ranked = rank_candidates(search_products(catalog, constraints), constraints)
    assert ranked[0]["product_id"] == "P0019"
    assert ranked[0]["price"] == 9.99
