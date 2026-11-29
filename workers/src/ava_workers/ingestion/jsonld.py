"""schema.org JSON-LD: flatten blocks and pick out the entity types we care about."""

from __future__ import annotations

from typing import Any

# Bucket -> schema.org types (incl. common subtypes) collected into it.
BUCKETS: dict[str, frozenset[str]] = {
    "Organization": frozenset(
        {"Organization", "Corporation", "OnlineStore", "OnlineBusiness", "NGO"}
    ),
    "LocalBusiness": frozenset(
        {
            "LocalBusiness",
            "Store",
            "AutoDealer",
            "BikeStore",
            "BookStore",
            "ClothingStore",
            "ComputerStore",
            "ConvenienceStore",
            "DepartmentStore",
            "ElectronicsStore",
            "Florist",
            "FurnitureStore",
            "GardenStore",
            "GroceryStore",
            "HardwareStore",
            "HobbyShop",
            "HomeGoodsStore",
            "JewelryStore",
            "LiquorStore",
            "MensClothingStore",
            "MobilePhoneStore",
            "OfficeEquipmentStore",
            "OutletStore",
            "PetStore",
            "ShoeStore",
            "SportingGoodsStore",
            "ToyStore",
            "Pharmacy",
            "Restaurant",
            "CafeOrCoffeeShop",
            "Bakery",
            "FoodEstablishment",
        }
    ),
    "Product": frozenset({"Product", "ProductGroup", "IndividualProduct", "ProductModel"}),
    "Offer": frozenset({"Offer", "AggregateOffer"}),
    "AggregateRating": frozenset({"AggregateRating"}),
    "FAQPage": frozenset({"FAQPage"}),
}
MAX_PER_BUCKET = 50


def _type_names(node: dict[str, Any]) -> list[str]:
    raw = node.get("@type", [])
    names = raw if isinstance(raw, list) else [raw]
    out = []
    for name in names:
        if isinstance(name, str):
            out.append(name.rsplit("/", 1)[-1].removeprefix("schema:"))
    return out


def bucket_of(node: dict[str, Any]) -> str | None:
    for name in _type_names(node):
        for bucket, types in BUCKETS.items():
            if name in types:
                return bucket
    return None


def extract_entities(blocks: list[Any]) -> dict[str, list[dict[str, Any]]]:
    """Walk all JSON-LD blocks (incl. @graph and nested values) and bucket entities."""
    found: dict[str, list[dict[str, Any]]] = {}

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
            return
        if not isinstance(node, dict) or node.get("_invalid"):
            return
        bucket = bucket_of(node)
        if bucket and len(found.setdefault(bucket, [])) < MAX_PER_BUCKET:
            found[bucket].append(node)
        for key, value in node.items():
            if key != "@context":
                walk(value, depth + 1)

    walk(blocks)
    return found


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def summarise(entities: dict[str, list[dict[str, Any]]], limit: int = 6) -> str:
    """Compact human-readable digest used as LLM evidence (facts that may not be in the text)."""
    lines: list[str] = []
    for org in entities.get("Organization", [])[:1]:
        lines.append(f"Organization: {org.get('name')} {org.get('url') or ''}".strip())
    for product in entities.get("Product", [])[:limit]:
        offer = _first(product.get("offers")) or {}
        rating = product.get("aggregateRating") or {}
        bits = [f"Product: {product.get('name')}"]
        if isinstance(offer, dict) and (offer.get("price") or offer.get("lowPrice")):
            price = offer.get("price") or offer.get("lowPrice")
            bits.append(f"price {price} {offer.get('priceCurrency', '')}".strip())
        if isinstance(rating, dict) and rating.get("ratingValue"):
            count = rating.get("reviewCount") or rating.get("ratingCount") or "?"
            bits.append(f"rating {rating.get('ratingValue')} ({count} reviews)")
        lines.append(", ".join(bits))
    for biz in entities.get("LocalBusiness", [])[:limit]:
        address = biz.get("address") or {}
        locality = address.get("addressLocality") if isinstance(address, dict) else address
        lines.append(f"LocalBusiness: {biz.get('name')} {locality or ''}".strip())
    for faq in entities.get("FAQPage", [])[:1]:
        questions = [q.get("name") for q in (faq.get("mainEntity") or []) if isinstance(q, dict)]
        if questions:
            lines.append("FAQ questions: " + "; ".join(str(q) for q in questions[:limit]))
    return "\n".join(lines)
