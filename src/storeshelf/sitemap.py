"""Finding product pages on any store through its XML sitemap."""

from __future__ import annotations

from urllib.parse import urlparse

from . import fetch
from .models import FetchError
from .parse.woocommerce import NON_PRODUCT_PATH
from .shopify import _locs

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".ico", ".avif")
# Sub-sitemaps of categories, tags, brands and attributes, never single products.
TAXONOMY = ("category", "cat-", "_cat", "tag", "brand", "attr", "pa_", "shipping")
# One-segment paths that are listings, such as /shop/.
LISTING_ROOTS = {"shop", "store", "products", "catalog", "catalogue", "collections"}


async def discover_product_urls(domain: str, client, *, platform: str | None = None) -> list[str]:
    """Product page URLs from the store's sitemap.

    Tries www. and then the bare domain, each with sitemap_index.xml and then
    sitemap.xml. For WooCommerce only the product sub-sitemaps are read (the
    Yoast and WordPress pattern); otherwise every sub-sitemap except category,
    tag and brand ones. Images, listing pages and the home page are dropped.
    Some other pages can slip through; product parsers return None for them.
    """
    bare = domain.removeprefix("www.")
    for base in (f"https://www.{bare}", f"https://{bare}"):
        for name in ("sitemap_index.xml", "sitemap.xml"):
            body = await _xml(client, f"{base}/{name}")
            if body is None:
                continue
            pages = await _pages(client, body, platform)
            urls = _keep_products(pages)
            if urls:
                return urls
    return []


async def _xml(client, url: str) -> str | None:
    try:
        resp = await fetch.get(client, url)
    except FetchError:
        return None
    if resp.status_code != 200 or "<" not in (resp.text or "")[:200]:
        return None
    return resp.text


async def _pages(client, body: str, platform: str | None) -> list[str]:
    subs = _locs(body, "sitemap")
    if not subs:
        return _locs(body, "url")
    if platform == "woocommerce":
        subs = [s for s in subs if "product" in s.lower() and not any(t in s.lower() for t in TAXONOMY)]
    else:
        subs = [s for s in subs if not any(t in s.lower() for t in TAXONOMY)]
    pages: list[str] = []
    seen: set[str] = set()
    for sub in subs:
        if sub in seen:
            continue
        seen.add(sub)
        text = await _xml(client, sub)
        if text:
            pages.extend(_locs(text, "url"))
    return pages


def _keep_products(pages: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for url in pages:
        if not url or url in seen:
            continue
        path = urlparse(url).path
        segs = [s for s in path.split("/") if s]
        if not segs or path.lower().endswith(IMAGE_EXT) or NON_PRODUCT_PATH.search(path):
            continue
        if len(segs) == 1 and segs[0].lower() in LISTING_ROOTS:
            continue
        seen.add(url)
        out.append(url)
    return out
