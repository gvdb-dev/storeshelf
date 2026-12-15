"""The two entry points most people need: one product, or a whole catalogue."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from . import fetch, generic, shopify, sitemap
from .models import FetchError, PasswordProtected, Product

logger = logging.getLogger("storeshelf")


def host_of(domain_or_url: str) -> str:
    """example-store.com from "https://example-store.com/", "example-store.com" or "www.example-store.com/x"."""
    text = domain_or_url.strip()
    if "://" not in text:
        text = f"https://{text}"
    return (urlparse(text).hostname or "").lower()


@asynccontextmanager
async def _client(client):
    if client is not None:
        yield client
        return
    own = fetch.default_client()
    try:
        yield own
    finally:
        await own.aclose()


async def read_product(url: str, client=None) -> Product | None:
    """One product from its page URL, on any platform. None when no product is found."""
    if "://" not in url:
        url = f"https://{url}"
    async with _client(client) as c:
        if "/products/" in urlparse(url).path:
            try:
                return await shopify.product(url, c)
            except PasswordProtected:
                raise
            except (FetchError, ValueError):
                pass
        return await generic.product(url, c)


async def read_catalogue(
    domain: str,
    client=None,
    *,
    limit: int | None = None,
    pages: bool = False,
    delay: float = 0.5,
) -> list[Product]:
    """Every product in a store, or the first `limit`.

    Shopify stores are read through /products.json (fast). With pages=True each
    product's page is read too, for barcodes, stock and ratings (slow). When the
    JSON is closed, Shopify stores are read through their sitemap; other stores
    always are, one page per product.

    Raises PasswordProtected when the store is locked.
    """
    host = host_of(domain)
    async with _client(client) as c:
        try:
            products = await shopify.catalogue(host, c, delay=delay, max_products=limit)
        except FetchError as exc:
            logger.info("%s: /products.json not available (%s)", host, exc)
            products = []
        if products:
            if pages:
                products = await shopify.enrich(host, products, c, delay=delay)
            return products

        platform = await _platform(host, c)
        if platform == "shopify":
            return await shopify.catalogue_from_sitemap(host, c, delay=delay, max_products=limit)

        found: list[Product] = []
        for i, url in enumerate(await sitemap.discover_product_urls(host, c, platform=platform)):
            if limit is not None and len(found) >= limit:
                break
            if i:
                await asyncio.sleep(delay)
            item = await generic.product(url, c, platform=platform if platform != "other" else None)
            if item is not None:
                found.append(item)
        return found


async def _platform(host: str, client) -> str | None:
    try:
        resp = await fetch.get(client, f"https://{host}/")
    except FetchError:
        return None
    if resp.status_code != 200 or not resp.text:
        return None
    return generic.detect_platform(resp.text)
