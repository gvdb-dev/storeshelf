"""Shopify product JSON and product page details."""

from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from ..models import Product, Variant
from ..text import clean, decode_entities, gender, parse_availability, parse_price
from . import jsonld
from .barcodes import find_barcodes
from .ratings import extract_rating

_INLINE_PRODUCT = re.compile(r'=\s*(\{[^;]{100,}?"variants"\s*:\s*\[.+?\]\s*\})', re.DOTALL)


def looks_password_protected(body: str) -> bool:
    """True when a Shopify store shows its password page instead of the shop.

    Needs the /password form plus a second sign (the storefront_password token,
    or the words "password protected"), so a plain link to /password is not enough.
    """
    if not body or "/password" not in body:
        return False
    if "storefront_password" in body:
        return True
    has_form = 'action="/password"' in body or "action='/password'" in body
    return has_form and "password protected" in body.lower()


def page_meta(html: str, variant_ids: set[str] | None = None) -> dict:
    """What a Shopify product page adds to the JSON: brand, rating, breadcrumbs, barcodes, stock.

    Keys: brand, gender, collection, availability, rating, gtin, breadcrumbs,
    variant_extras ({variant id: {"barcode", "inventory_qty", "inventory_policy"}}).
    Missing keys mean the page did not say.
    """
    soup = BeautifulSoup(html, "html.parser")
    meta: dict = {}

    node = jsonld.find_product_node(soup)
    if node:
        brand = node.get("brand")
        if isinstance(brand, dict):
            brand = brand.get("name")
        if isinstance(brand, str) and brand:
            meta["brand"] = decode_entities(brand)
        offers = node.get("offers")
        first = offers[0] if isinstance(offers, list) and offers else offers
        if isinstance(first, dict):
            status = parse_availability(first.get("availability"))
            if status:
                meta["availability"] = status
        gtin = jsonld.gtin_of(node)
        if gtin:
            meta["gtin"] = gtin

    rating = extract_rating(soup)
    if rating:
        meta["rating"] = rating

    for tag in soup.find_all("meta"):
        prop = tag.get("property") or tag.get("name") or ""
        content = tag.get("content") or ""
        if not content:
            continue
        if prop in ("product:gender", "og:product:gender"):
            meta["gender"] = gender(content)
        elif prop in ("product:category", "og:product:category"):
            meta.setdefault("collection", content)
        elif prop in ("product:brand", "og:product:brand"):
            meta.setdefault("brand", content)

    crumb = jsonld.breadcrumb(soup)
    if crumb:
        meta["breadcrumbs"] = crumb
        meta.setdefault("collection", crumb)

    extras = _variant_extras(soup)
    if variant_ids:
        for vid, barcode in find_barcodes(html, variant_ids).items():
            extras.setdefault(vid, {}).setdefault("barcode", barcode)
    if extras:
        meta["variant_extras"] = extras
    return meta


def product_from_json(domain: str, p: dict, page: dict | None = None) -> Product:
    """A Product from one item of /products.json or /products/{handle}.json.

    With `page` (from page_meta), barcodes, stock counts, brand, rating and
    breadcrumbs from the product page are added and source is "shopify_page".
    Shopify's JSON does not say the currency, so currency stays None.
    """
    page = page or {}
    extras = page.get("variant_extras", {})
    option_names = [o.get("name", "") for o in p.get("options", []) if isinstance(o, dict)]

    variants = []
    for v in p.get("variants", []):
        vid = str(v.get("id")) if v.get("id") is not None else None
        extra = extras.get(vid, {}) if vid else {}
        values = [v.get("option1"), v.get("option2"), v.get("option3")]
        options = {
            name: str(val) for name, val in zip(option_names, values)
            if name and val is not None and not (name == "Title" and val == "Default Title")
        }
        compare = parse_price(v.get("compare_at_price"))
        variants.append(Variant(
            id=vid,
            title=decode_entities(v.get("title")),
            sku=v.get("sku") or None,
            barcode=extra.get("barcode") or v.get("barcode") or None,
            price=parse_price(v.get("price")),
            compare_at_price=compare if compare else None,
            available=v.get("available"),
            inventory_qty=extra.get("inventory_qty"),
            options=options,
            url=f"https://{domain}/products/{p.get('handle', '')}?variant={vid}" if vid else None,
        ))

    raw_tags = p.get("tags", [])
    if isinstance(raw_tags, str):
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    else:
        tags = [str(t) for t in raw_tags or []]

    images = p.get("images") or []
    image = images[0].get("src") if images and isinstance(images[0], dict) else None
    if image is None and isinstance(p.get("image"), dict):
        image = p["image"].get("src")

    handle = clean(p.get("handle") or "")
    vendor = decode_entities(clean(p.get("vendor")))
    extra_info = {k: page[k] for k in ("breadcrumbs",) if k in page}

    return Product(
        url=f"https://{domain}/products/{handle}",
        title=decode_entities(clean(p.get("title") or "")),
        id=str(p["id"]) if p.get("id") is not None else None,
        handle=handle or None,
        brand=page.get("brand") or vendor,
        vendor=vendor,
        description=clean(p.get("body_html")),
        product_type=p.get("product_type") or None,
        tags=tags,
        image_url=image,
        gtin=page.get("gtin"),
        gender=page.get("gender"),
        collection=page.get("collection"),
        availability=page.get("availability"),
        rating=page.get("rating"),
        option_names=[n for n in option_names if n != "Title"],
        variants=variants,
        source="shopify_page" if page else "shopify_json",
        extra=extra_info,
    )


def _variant_extras(soup: BeautifulSoup) -> dict[str, dict]:
    """Stock counts and barcodes from product JSON that many themes embed in the page."""
    extras: dict[str, dict] = {}
    for script in soup.find_all("script", type="application/json"):
        _from_json_text(script.string, extras)
    for script in soup.find_all("script"):
        if script.get("type"):
            continue
        text = script.string or ""
        if "variants" not in text or "barcode" not in text.lower():
            continue
        for m in _INLINE_PRODUCT.finditer(text):
            _from_json_text(m.group(1), extras)
    return extras


def _from_json_text(raw: str | None, extras: dict[str, dict]) -> None:
    if not raw:
        return
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return
    _walk(data, extras, 0)


def _walk(obj, extras: dict[str, dict], depth: int) -> None:
    if depth > 5:
        return
    if isinstance(obj, dict):
        variants = obj.get("variants")
        if isinstance(variants, list) and variants and isinstance(variants[0], dict) and (
            "inventory_quantity" in variants[0] or "barcode" in variants[0]
        ):
            for v in variants:
                _add_extra(v, extras)
            return
        for val in obj.values():
            _walk(val, extras, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _walk(item, extras, depth + 1)


def _add_extra(v, extras: dict[str, dict]) -> None:
    if not isinstance(v, dict) or v.get("id") is None:
        return
    extra: dict = {}
    qty = v.get("inventory_quantity")
    if isinstance(qty, (int, float)) or (isinstance(qty, str) and qty.lstrip("-").isdigit()):
        extra["inventory_qty"] = int(qty)
    barcode = str(v.get("barcode") or "").strip()
    if barcode:
        extra["barcode"] = barcode
    if v.get("inventory_policy"):
        extra["inventory_policy"] = v["inventory_policy"]
    if extra:
        extras[str(v["id"])] = extra
