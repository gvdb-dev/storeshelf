"""Reading Shopify stores through their public endpoints.

- /products.json gives the whole catalogue, 250 products a page.
- /products/{handle}.json plus the product page add barcodes, stock and ratings.
- /sitemap.xml lists every product when /products.json is closed.
- /collections.json lists collections; the sitemap says which ones shoppers can see.
"""

from __future__ import annotations

import asyncio
import logging
import time
from urllib.parse import urlparse
from xml.etree import ElementTree

from . import fetch
from .models import Collection, FetchError, PasswordProtected, Product
from .parse.shopify import looks_password_protected, page_meta, product_from_json
from .text import decode_entities

logger = logging.getLogger("storeshelf")

PAGE_SIZE = 250


async def catalogue(
    domain: str,
    client,
    *,
    delay: float = 0.5,
    max_pages: int | None = None,
    max_products: int | None = None,
    deadline_s: float | None = None,
    etag_sink: dict[int, str] | None = None,
) -> list[Product]:
    """Every product from /products.json.

    Shopify stops serving pages after an undocumented limit (often 50 to 100
    pages), answering 400 or 404. After the first page that ends the catalogue
    and keeps what was read; on the first page it raises FetchError.

    A password page raises PasswordProtected. Any other non-JSON answer (a bot
    check, or a store that is not Shopify) returns what was read so far, often [],
    so callers can try the sitemap instead.

    etag_sink, when given, receives {page number: ETag} for use with
    changes.catalogue_unchanged next time.
    """
    products: list[Product] = []
    start = time.monotonic()
    page = 1
    while True:
        if max_pages is not None and page > max_pages:
            break
        if deadline_s is not None and time.monotonic() - start >= deadline_s:
            break
        url = f"https://{domain}/products.json?limit={PAGE_SIZE}&page={page}"
        resp = await fetch.get(client, url)
        status = resp.status_code
        if status >= 400:
            if looks_password_protected(resp.text or ""):
                raise PasswordProtected(domain)
            if products:
                # 400/404: Shopify's page limit. Anything else (blocked, rate limited,
                # server error): keep what was read rather than lose it all.
                logger.info("%s: HTTP %d at page %d, keeping %d products", domain, status, page, len(products))
                break
            raise FetchError(status, url)
        try:
            data = resp.json()
        except ValueError:
            if looks_password_protected(resp.text or ""):
                raise PasswordProtected(domain) from None
            logger.warning("%s: /products.json page %d is not JSON, stopping", domain, page)
            break
        items = data.get("products") if isinstance(data, dict) else None
        if not items:
            break
        if etag_sink is not None:
            etag = resp.headers.get("etag")
            if etag:
                etag_sink[page] = etag
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                products.append(product_from_json(domain, item))
            except Exception:  # noqa: BLE001, one odd product must not end the catalogue
                logger.warning("%s: skipped a product that could not be read", domain, exc_info=True)
        if max_products is not None and len(products) >= max_products:
            return products[:max_products]
        if len(items) < PAGE_SIZE:
            break
        page += 1
        await asyncio.sleep(delay)
    return products


def parse_product_url(url: str) -> tuple[str, str]:
    """(domain, handle) from a product URL, with or without https:// and query."""
    if "://" not in url:
        url = f"https://{url}"
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if "products" not in parts or parts.index("products") + 1 >= len(parts):
        raise ValueError(f"not a product URL: {url}")
    handle = parts[parts.index("products") + 1]
    if handle.endswith(".json"):
        handle = handle[:-5]
    return parsed.hostname or "", handle


async def product(url: str, client) -> Product:
    """One product, from /products/{handle}.json and its page.

    The JSON is required (FetchError otherwise). The page is best effort: when
    it fails the product comes back from the JSON alone.
    """
    domain, handle = parse_product_url(url)
    json_url = f"https://{domain}/products/{handle}.json"
    html_url = f"https://{domain}/products/{handle}"

    async def _page() -> str | None:
        try:
            resp = await fetch.get(client, html_url)
        except FetchError:
            return None
        return resp.text if resp.status_code == 200 else None

    html_task = asyncio.ensure_future(_page())
    try:
        json_resp = await fetch.get(client, json_url)
    except BaseException:
        html_task.cancel()
        raise
    if json_resp.status_code != 200:
        html_task.cancel()
        if looks_password_protected(json_resp.text or ""):
            raise PasswordProtected(domain)
        raise FetchError(json_resp.status_code, json_url)
    try:
        item = json_resp.json().get("product")
    except (ValueError, AttributeError):
        item = None
    if not isinstance(item, dict):
        html_task.cancel()
        if looks_password_protected(json_resp.text or ""):
            raise PasswordProtected(domain)
        raise FetchError(json_resp.status_code, json_url, "not product JSON")
    html = await html_task
    meta = None
    if html:
        ids = {str(v.get("id")) for v in item.get("variants") or [] if isinstance(v, dict) and v.get("id") is not None}
        meta = page_meta(html, ids)
    return product_from_json(domain, item, meta)


async def enrich(domain: str, products: list[Product], client, *, delay: float = 0.5) -> list[Product]:
    """Read each product's own JSON and page for barcodes, stock and ratings.

    One extra request pair per product, so slow on big stores. A product whose
    page fails keeps the data it came with.
    """
    out = []
    for i, base in enumerate(products):
        if i:
            await asyncio.sleep(delay)
        if not base.handle:
            out.append(base)
            continue
        try:
            out.append(await product(f"https://{domain}/products/{base.handle}", client))
        except PasswordProtected:
            raise
        except Exception:  # noqa: BLE001, keep the product as it came
            logger.debug("%s: could not enrich %s", domain, base.handle, exc_info=True)
            out.append(base)
    return out


def _locs(xml_text: str, parent: str) -> list[str]:
    """<loc> values under <sitemap> or <url> elements, whatever the namespace."""
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        return []
    found = []
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] != parent:
            continue
        for child in el:
            if child.tag.rsplit("}", 1)[-1] == "loc" and child.text:
                found.append(child.text.strip())
    return found


async def _sitemaps(domain: str, client, kind: str) -> list[str]:
    url = f"https://{domain}/sitemap.xml"
    try:
        resp = await fetch.get(client, url)
    except FetchError:
        return []
    if resp.status_code != 200:
        return []
    if looks_password_protected(resp.text or ""):
        raise PasswordProtected(domain)
    return [loc for loc in _locs(resp.text, "sitemap") if f"sitemap_{kind}" in loc]


async def sitemap_product_urls(domain: str, client) -> list[str]:
    """Every product page URL in the store's sitemap, without ?variant= duplicates."""
    urls: list[str] = []
    seen: set[str] = set()
    for sitemap in await _sitemaps(domain, client, "products"):
        try:
            resp = await fetch.get(client, sitemap)
        except FetchError:
            continue
        if resp.status_code != 200:
            continue
        for loc in _locs(resp.text, "url"):
            url = loc.split("?")[0]
            if "/products/" in url and url not in seen:
                seen.add(url)
                urls.append(url)
    return urls


async def catalogue_from_sitemap(
    domain: str, client, *, delay: float = 0.5, max_products: int | None = None,
) -> list[Product]:
    """The catalogue through the sitemap, one product at a time.

    Slower than catalogue() (two requests per product rather than one per 250)
    but works when /products.json is closed, and gives barcodes and ratings.
    Gives up when more than 10 products fail and failures outnumber successes.
    """
    urls = await sitemap_product_urls(domain, client)
    if max_products is not None:
        urls = urls[:max_products]
    products: list[Product] = []
    failed = 0
    for i, url in enumerate(urls):
        if i:
            await asyncio.sleep(delay)
        try:
            products.append(await product(url, client))
        except PasswordProtected:
            raise
        except Exception:  # noqa: BLE001, one bad product must not end the read
            logger.debug("%s: could not read %s", domain, url, exc_info=True)
            failed += 1
            if failed > 10 and failed > len(products):
                logger.warning("%s: stopping, %d failures against %d products", domain, failed, len(products))
                break
    return products


async def collections(
    domain: str,
    client,
    *,
    delay: float = 0.5,
    product_lists: bool = True,
    max_collections: int | None = 200,
    deadline_s: float | None = 600,
    concurrency: int = 4,
) -> list[Collection]:
    """Every collection from /collections.json, and the product ids in the visible ones.

    A collection is `public` when the sitemap lists it. Without a collections
    sitemap, the 100 largest non-empty collections count as public. Product
    lists are read for public collections only, largest first, up to
    max_collections and within deadline_s (a soft limit: requests already
    running finish).
    """
    cols: list[Collection] = []
    page = 1
    while True:
        url = f"https://{domain}/collections.json?limit={PAGE_SIZE}&page={page}"
        try:
            resp = await fetch.get(client, url)
        except FetchError:
            break
        if resp.status_code != 200:
            break
        try:
            items = resp.json().get("collections") or []
        except (ValueError, AttributeError):
            break
        if not items:
            break
        for c in items:
            image = c.get("image")
            cols.append(Collection(
                id=str(c.get("id")),
                handle=c.get("handle") or "",
                title=decode_entities(c.get("title") or ""),
                description=c.get("body_html"),
                image_url=image.get("src") if isinstance(image, dict) else None,
                sort_order=c.get("sort_order"),
                products_count=c.get("products_count"),
            ))
        if len(items) < PAGE_SIZE:
            break
        page += 1
        await asyncio.sleep(delay)
    if not cols:
        return cols

    visible = await _public_collection_handles(domain, client)
    if visible:
        for c in cols:
            c.public = c.handle in visible
    else:
        for c in sorted(cols, key=lambda c: c.products_count or 0, reverse=True)[:100]:
            c.public = (c.products_count or 0) > 0

    if not product_lists:
        return cols

    todo = sorted((c for c in cols if c.public), key=lambda c: c.products_count or 0, reverse=True)
    if max_collections is not None:
        todo = todo[:max_collections]
    sem = asyncio.Semaphore(concurrency)
    start = time.monotonic()

    async def read_one(col: Collection) -> None:
        async with sem:
            if deadline_s is not None and time.monotonic() - start >= deadline_s:
                return
            ids: list[str] = []
            n = 1
            while True:
                url = f"https://{domain}/collections/{col.handle}/products.json?limit={PAGE_SIZE}&page={n}"
                try:
                    resp = await fetch.get(client, url)
                    items = resp.json().get("products") if resp.status_code == 200 else None
                except (FetchError, ValueError, AttributeError):
                    items = None
                if not items:
                    break
                ids.extend(str(p["id"]) for p in items if isinstance(p, dict) and "id" in p)
                if len(items) < PAGE_SIZE:
                    break
                n += 1
                await asyncio.sleep(delay)
            col.product_ids = ids
            await asyncio.sleep(delay)

    await asyncio.gather(*(read_one(c) for c in todo))
    return cols


async def _public_collection_handles(domain: str, client) -> set[str]:
    handles: set[str] = set()
    try:
        sitemaps = await _sitemaps(domain, client, "collections")
    except PasswordProtected:
        return handles
    for sitemap in sitemaps:
        try:
            resp = await fetch.get(client, sitemap)
        except FetchError:
            continue
        if resp.status_code != 200:
            continue
        for loc in _locs(resp.text, "url"):
            parts = loc.rstrip("/").split("/collections/")
            if len(parts) == 2:
                handle = parts[1].split("?")[0].split("/")[0]
                if handle and handle != "all":
                    handles.add(handle)
    return handles
