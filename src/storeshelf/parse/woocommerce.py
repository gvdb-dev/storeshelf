"""WooCommerce product pages.

JSON-LD comes first when it carries a price. Otherwise the variations are read
from the data-product_variations attribute on the add-to-cart form, and a simple
product's price from the price block. Category, tag and shop pages return None.
"""

from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from ..models import Product, Variant
from ..text import decode_entities, parse_price
from . import jsonld
from .ratings import extract_rating

# Paths of listing pages (categories, tags, brands), never a single product.
NON_PRODUCT_PATH = re.compile(
    r"/(?:product-category|product_cat|product-tag|product_tag|product[-_]brand"
    r"|pa_[\w-]+|brand|brands|category|categories|collections?|product-tags?)/",
    re.I,
)
_BRAND_IN_TITLE = re.compile(r"^(.+?)\s+[\u2013\u2014-]\s+")


def is_product_page(html) -> bool:
    """True only for a single product page, not a shop, category or brand listing."""
    soup = html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, "html.parser")
    body = soup.find("body")
    if body and "single-product" in (body.get("class") or []):
        return True
    if soup.find("form", class_=re.compile(r"\bcart\b")) is not None:
        return True
    if soup.find("form", class_="variations_form") is not None:
        return True
    return soup.find(class_=re.compile(r"single_add_to_cart_button")) is not None


def parse_product(html: str, url: str) -> Product | None:
    soup = BeautifulSoup(html, "html.parser")
    if not is_product_page(soup):
        return None

    product = jsonld.parse_product(soup, url)
    if product and product.has_price:
        product.source = "woocommerce"
        if product.rating is None:
            product.rating = extract_rating(soup)
        return product

    title_el = soup.find("h1", class_=re.compile(r"product.title|entry-title", re.I)) or soup.find("h1")
    title = decode_entities(title_el.get_text(strip=True)) if title_el else None
    if not title:
        return None

    image = None
    img = soup.find("img", class_=re.compile(r"wp-post-image|woocommerce-product-gallery", re.I))
    if img:
        image = img.get("data-large_image") or img.get("data-src") or img.get("src")

    brand = None
    brand_link = soup.find("a", href=re.compile(r"/pa_brand/|/brand/"))
    if brand_link:
        brand = brand_link.get_text(strip=True) or None
    if not brand:
        m = _BRAND_IN_TITLE.match(title)
        if m:
            brand = m.group(1).strip()

    variants = _variations(soup, url)
    if not variants:
        price = None
        price_el = soup.find(class_="price")
        if price_el:
            amount = price_el.find("ins") or price_el
            amount = amount.find("bdi") or amount
            price = parse_price(amount.get_text(" ", strip=True))
        out_of_stock = soup.find(class_=re.compile(r"out-of-stock", re.I)) is not None
        variants = [Variant(price=price, available=not out_of_stock, url=url)]

    return Product(
        url=url,
        title=title,
        brand=brand,
        image_url=image,
        rating=extract_rating(soup),
        variants=variants,
        source="woocommerce",
    )


def _variations(soup: BeautifulSoup, url: str) -> list[Variant]:
    form = soup.find("form", class_="variations_form")
    raw = form.get("data-product_variations") if form else None
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(items, list):
        return []
    variants = []
    for v in items:
        if not isinstance(v, dict):
            continue
        options = {}
        attributes = v.get("attributes")
        for key, val in (attributes.items() if isinstance(attributes, dict) else ()):
            name = re.sub(r"^(attribute_)?(pa_)?", "", key)
            if val:
                options[name] = str(val)
        price = parse_price(v.get("display_price"))
        regular = parse_price(v.get("display_regular_price"))
        variants.append(Variant(
            id=str(v["variation_id"]) if v.get("variation_id") else None,
            sku=v.get("sku") or None,
            barcode=v.get("barcode") or v.get("gtin") or None,
            price=price,
            compare_at_price=regular if regular and price is not None and regular > price else None,
            available=bool(v.get("is_in_stock", True)),
            options=options,
            url=url,
        ))
    return variants
