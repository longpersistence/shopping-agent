from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from shopping_agent.models import ShoppingConstraints
from shopping_agent.utils import normalize_text, read_jsonl


REQUIRED_PRODUCT_KEYS = {
    "product_id",
    "name",
    "item_type",
    "manufacturer",
    "price",
    "tags",
    "description",
}


class ProductCatalog:
    def __init__(self, products_path: Path):
        self.products_path = products_path
        self.products = self._load_products(products_path)
        self.by_id = {p["product_id"]: p for p in self.products}
        if len(self.by_id) != len(self.products):
            raise ValueError("Duplicate product_id values found in products.jsonl.")
        self.item_types = sorted({p["item_type"] for p in self.products})
        self.manufacturers = sorted({p["manufacturer"] for p in self.products})
        self.tags = sorted({tag for p in self.products for tag in p["tags"]})
        self.item_type_map = {normalize_text(x): x for x in self.item_types}
        self.manufacturer_map = {normalize_text(x): x for x in self.manufacturers}
        self.tag_map = {normalize_text(x): x for x in self.tags}
        self.vocab_hash = self._vocab_hash()

    @staticmethod
    def _load_products(path: Path) -> list[dict[str, Any]]:
        products = read_jsonl(path)
        for index, product in enumerate(products):
            missing = REQUIRED_PRODUCT_KEYS - set(product)
            if missing:
                raise ValueError(f"Product row {index} missing keys: {sorted(missing)}")
            if not isinstance(product["tags"], list):
                raise ValueError(f"Product {product.get('product_id')} has non-list tags.")
            product["price"] = float(product["price"])
        return products

    def _vocab_hash(self) -> str:
        payload = {
            "item_types": self.item_types,
            "manufacturers": self.manufacturers,
            "tags": self.tags,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]

    def get_product_by_id(self, product_id: str) -> dict[str, Any] | None:
        return self.by_id.get(product_id)

    def canonical_item_type(self, value: str | None) -> str | None:
        if value is None:
            return None
        return self.item_type_map.get(normalize_text(value))

    def canonical_manufacturer(self, value: str | None) -> str | None:
        if value is None:
            return None
        return self.manufacturer_map.get(normalize_text(value), value.strip())

    def canonical_tag(self, value: str | None) -> str | None:
        if value is None:
            return None
        return self.tag_map.get(normalize_text(value), value.strip())

    def normalize_constraints(self, constraints: ShoppingConstraints) -> ShoppingConstraints:
        normalized = ShoppingConstraints.from_dict(constraints.to_dict())
        normalized.item_type = self.canonical_item_type(normalized.item_type)
        normalized.required_manufacturer = self.canonical_manufacturer(normalized.required_manufacturer)
        normalized.preferred_manufacturer = self.canonical_manufacturer(normalized.preferred_manufacturer)
        normalized.required_tags = [
            tag for tag in (self.canonical_tag(tag) for tag in normalized.required_tags) if tag
        ]

        if constraints.item_type and not normalized.item_type:
            normalized.conflicts.append(f"Unsupported item_type: {constraints.item_type}")
            normalized.can_execute = False
        return normalized

    def compact_vocab(self) -> dict[str, list[str]]:
        return {
            "item_types": self.item_types,
            "manufacturers": self.manufacturers,
            "tags": self.tags,
        }
