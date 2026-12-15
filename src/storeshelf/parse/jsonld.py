"""schema.org product data in JSON-LD, which most stores put on product pages."""

from __future__ import annotations

import json
import re
from typing import Iterator

from bs4 import BeautifulSoup

from ..models import Product, Rating, Variant
from ..text import decode_entities, parse_availability, parse_price

PRODUCT_TYPES = {"Product", "ProductGroup"}
GTIN_KEYS = ("gtin", "gtin13", "gtin12", "gtin14", "gtin8", "isbn")
# Variant properties that schema.org pages use for what a variant varies by.
OPTION_KEYS = ("size", "color", "colour", "material", "pattern", "flavor", "flavour")


def _soup(html) -> BeautifulSoup:
    return html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, "html.parser")


def iter_nodes(html) -> Iterator[dict]:
    """Every top-level JSON-LD object on the page, with lists and @graph opened up."""
    for script in _soup(html).find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        for item in stack:
            if not isinstance(item, dict):
                continue
            yield item
            graph = item.get("@graph")
            if isinstance(graph, list):
                yield from (g for g in graph if isinstance(g, dict))


def has_type(node: dict, names: set[str] | str) -> bool:
    names = {names} if isinstance(names, str) else names
    t = node.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.split("/")[-1] in names for x in types)


def find_product_node(html) -> dict | None:
    """The first Product or ProductGroup object on the page."""
    for node in iter_nodes(html):
        if has_type(node, PRODUCT_TYPES):
            return node
    return None


def gtin_of(node: dict) -> str | None:
    """A barcode from a Product, or from its offers. Shorter than 8 characters is ignored."""
    if not isinstance(node, dict):
        return None
    for key in GTIN_KEYS:
        val = node.get(key)
        if val and len(str(val).strip()) >= 8:
            return str(val).strip()
    for offer in _as_list(node.get("offers")):
        if isinstance(offer, dict):
            for key in GTIN_KEYS:
                val = offer.get(key)
                if val and len(str(val).strip()) >= 8:
                    return str(val).strip()
    return None


def rating_of(node: dict) -> Rating | None:
    agg = node.get("aggregateRating") if isinstance(node, dict) else None
    if not isinstance(agg, dict):
        return None
    try:
        value = float(str(agg.get("ratingValue")).strip())
    except (TypeError, ValueError):
        return None
    if not 0 < value <= 5:
        return None
    count = _int(agg.get("reviewCount") or agg.get("ratingCount")) or 0
    return Rating(value=value, count=count, source="schema_org")


def breadcrumb(html) -> str | None:
    """The collection a product sits in, from its breadcrumbs (the item before the product)."""
    soup = _soup(html)
    for node in iter_nodes(soup):
        if has_type(node, "BreadcrumbList"):
            items = node.get("itemListElement")
            if isinstance(items, list) and len(items) >= 2 and isinstance(items[-2], dict):
                item = items[-2]
                inner = item.get("item")
                name = item.get("name") or (inner.get("name") if isinstance(inner, dict) else None)
                if name:
                    return decode_entities(name)
    nav = soup.find("nav", attrs={"aria-label": re.compile(r"breadcrumb", re.I)})
    if nav:
        links = nav.find_all("a")
        if len(links) >= 2:
            return links[-1].get_text(strip=True) or None
    return None


def parse_product(html, url: str) -> Product | None:
    """A Product from the page's JSON-LD, or None when there is no product data."""
    node = find_product_node(html)
    if node is None:
        return None

    variants: list[Variant] = []
    if has_type(node, "ProductGroup") and isinstance(node.get("hasVariant"), list):
        for child in node["hasVariant"]:
            if isinstance(child, dict):
                offers = [o for o in _as_list(child.get("offers")) if isinstance(o, dict)]
                v = _offer_to_variant(offers[0] if offers else {}, child.get("url") or url)
                v.sku = v.sku or child.get("sku")
                v.barcode = v.barcode or gtin_of(child)
                v.title = decode_entities(child.get("name"))
                v.options = {k: str(child[k]) for k in OPTION_KEYS if isinstance(child.get(k), (str, int, float))}
                variants.append(v)
    else:
        for offer in _as_list(node.get("offers")):
            if not isinstance(offer, dict):
                continue
            if has_type(offer, "AggregateOffer"):
                variants.append(Variant(
                    price=parse_price(offer.get("lowPrice") or offer.get("price")),
                    currency=offer.get("priceCurrency") or None,
                    available=_available(offer.get("availability")),
                    url=url,
                ))
            else:
                variants.append(_offer_to_variant(offer, url))
    if not variants:
        variants.append(Variant(url=url))

    brand = node.get("brand")
    if isinstance(brand, dict):
        brand = brand.get("name")
    elif isinstance(brand, list):
        brand = brand[0].get("name") if brand and isinstance(brand[0], dict) else None

    image = node.get("image")
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get("url") or image.get("contentUrl")

    availability = None
    offers = _as_list(node.get("offers"))
    if offers and isinstance(offers[0], dict):
        availability = parse_availability(offers[0].get("availability"))

    return Product(
        url=url,
        title=decode_entities(node.get("name") or ""),
        id=str(node["productGroupID"]) if node.get("productGroupID") else None,
        brand=decode_entities(brand) if isinstance(brand, str) else None,
        description=_plain(node.get("description")),
        image_url=image if isinstance(image, str) else None,
        gtin=gtin_of(node),
        availability=availability,
        rating=rating_of(node),
        variants=variants,
        source="jsonld",
    )


def _offer_to_variant(offer: dict, url: str) -> Variant:
    return Variant(
        sku=offer.get("sku"),
        barcode=gtin_of(offer) if any(offer.get(k) for k in GTIN_KEYS) else None,
        price=parse_price(offer.get("price")),
        currency=offer.get("priceCurrency") or None,
        available=_available(offer.get("availability")),
        url=offer.get("url") or url,
    )


def _available(value) -> bool | None:
    status = parse_availability(value)
    if status is None:
        return None
    return status != "out_of_stock"


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _plain(desc) -> str | None:
    if not desc:
        return None
    if isinstance(desc, list):
        desc = " ".join(str(d) for d in desc)
    text = re.sub(r"<[^>]+>", " ", decode_entities(str(desc)))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:500] or None


def _int(value) -> int | None:
    if value is None:
        return None
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None
