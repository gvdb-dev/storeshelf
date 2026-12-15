"""Reading one product page on a store that is not read through Shopify's JSON."""

from __future__ import annotations

import logging

from . import fetch
from .models import FetchError, Product
from .parse import bigcommerce, jsonld, woocommerce

logger = logging.getLogger("storeshelf")


def detect_platform(html: str) -> str:
    """woocommerce, bigcommerce, shopify or other, from cheap markers in the page.

    For a fuller answer (themes, apps, payments), see storeprint.
    """
    low = html.lower()
    if "woocommerce" in low or "wp-content/plugins/woocommerce" in low:
        return "woocommerce"
    if "cdn11.bigcommerce.com" in low or "bcdata" in low or "stencil-utils" in low:
        return "bigcommerce"
    if "cdn.shopify.com" in low or "shopify.theme" in low:
        return "shopify"
    return "other"


def parse_page(html: str, url: str, platform: str | None = None) -> Product | None:
    """A Product from a page already fetched, with the parser that fits the platform."""
    platform = platform or detect_platform(html)
    if platform == "woocommerce":
        found = woocommerce.parse_product(html, url)
        if found is not None or not woocommerce.is_product_page(html):
            return found
    if platform == "bigcommerce":
        found = bigcommerce.parse_product(html, url)
        if found is not None:
            return found
    return jsonld.parse_product(html, url)


async def product(url: str, client, *, platform: str | None = None) -> Product | None:
    """Fetch a product page and read it. None when the page is missing or has no product."""
    try:
        resp = await fetch.get(client, url)
    except FetchError:
        return None
    if resp.status_code != 200 or not resp.text:
        return None
    try:
        return parse_page(resp.text, url, platform)
    except Exception:  # noqa: BLE001, an odd page is "no product", not a crash
        logger.debug("could not read %s", url, exc_info=True)
        return None
