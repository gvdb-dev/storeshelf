"""BigCommerce product pages: JSON-LD first, then the standard Stencil theme markup."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from ..models import Product, Variant
from ..text import decode_entities, parse_price
from . import jsonld
from .ratings import extract_rating


def parse_product(html: str, url: str) -> Product | None:
    soup = BeautifulSoup(html, "html.parser")

    product = jsonld.parse_product(soup, url)
    if product and product.has_price:
        product.source = "bigcommerce"
        if product.rating is None:
            product.rating = extract_rating(soup)
        return product

    title_el = soup.find("h1", class_=re.compile(r"productView-title", re.I)) or soup.find("h1")
    title = decode_entities(title_el.get_text(strip=True)) if title_el else None
    if not title:
        return None

    price = compare = None
    price_box = soup.find(class_=re.compile(r"productView-price", re.I))
    if price_box:
        shown = price_box.find(class_="price--withoutTax") or price_box.find(class_="price--withTax")
        if shown is not None:
            price = parse_price(shown.get_text(" ", strip=True))
        was = price_box.find(class_="price--non-sale")
        if was is not None:
            compare = parse_price(was.get_text(" ", strip=True))
        if compare is not None and (price is None or compare <= price):
            compare = None

    image = None
    img = soup.find("img", class_=re.compile(r"productView-image", re.I))
    if img:
        image = img.get("data-zoom-image") or img.get("src")

    brand_el = soup.find(class_=re.compile(r"productView-brand", re.I))
    brand = brand_el.get_text(strip=True) or None if brand_el else None

    return Product(
        url=url,
        title=title,
        brand=brand,
        image_url=image,
        rating=extract_rating(soup),
        variants=[Variant(price=price, compare_at_price=compare, url=url)],
        source="bigcommerce",
    )
