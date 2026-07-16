from __future__ import annotations

from shopping_agent.catalog import ProductCatalog


def test_catalog_loads_products(data_dir):
    catalog = ProductCatalog(data_dir / "products.jsonl")
    assert len(catalog.products) == 96
    assert len(catalog.by_id) == 96
    assert set(catalog.item_types) == {"mug", "shirt"}


def test_catalog_canonicalizes_values(data_dir):
    catalog = ProductCatalog(data_dir / "products.jsonl")
    assert catalog.canonical_item_type("SHIRT") == "shirt"
    assert catalog.canonical_tag("barn") == "Barn"
    assert catalog.canonical_manufacturer("konopelski-inc") == "Konopelski-Inc"
