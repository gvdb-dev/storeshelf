"""Checking whether a Shopify catalogue changed, without downloading it again.

Shopify's /products.json sends an ETag for each page and answers 304 Not
Modified (with an empty body) when you send that ETag back in If-None-Match.
So after a full read you keep the ETags (catalogue(..., etag_sink=...)), and
next time ask each page again with its ETag. If every page answers 304 and no
new page has appeared, nothing changed and you can skip the full read.

The check is all or nothing on purpose. If you reused only the unchanged pages,
products on them would look like they disappeared from the new read.
"""

from __future__ import annotations

import asyncio
from typing import Protocol

from . import fetch
from .models import FetchError
from .shopify import PAGE_SIZE


class EtagStore(Protocol):
    async def load(self, domain: str) -> dict[int, str]: ...

    async def save(self, domain: str, etags: dict[int, str]) -> None: ...


class MemoryEtagStore:
    """Keeps ETags in memory. Write your own EtagStore to keep them in Redis or a database."""

    def __init__(self) -> None:
        self._data: dict[str, dict[int, str]] = {}

    async def load(self, domain: str) -> dict[int, str]:
        return dict(self._data.get(domain, {}))

    async def save(self, domain: str, etags: dict[int, str]) -> None:
        self._data[domain] = {int(k): v for k, v in etags.items() if v}


def _url(domain: str, page: int) -> str:
    return f"https://{domain}/products.json?limit={PAGE_SIZE}&page={page}"


async def catalogue_unchanged(domain: str, client, store: EtagStore, *, delay: float = 0.5) -> bool:
    """True only if every stored page answers 304 and there is no new page after them.

    Anything else (a changed page, an error, a block, nothing stored, a page that
    came without an ETag) is False, meaning "read the catalogue again".

    Waits `delay` seconds between requests.
    """
    stored = await store.load(domain)
    if not stored:
        return False
    pages = sorted(stored)
    if pages != list(range(1, len(pages) + 1)):
        return False  # a page came without an ETag, so a change on it would go unseen
    for n in pages:
        try:
            resp = await fetch.get(client, _url(domain, n), headers={"If-None-Match": stored[n]})
        except FetchError:
            return False
        if resp.status_code != 304:
            return False
        await asyncio.sleep(delay)
    try:
        resp = await fetch.get(client, _url(domain, pages[-1] + 1))
    except FetchError:
        return False
    if resp.status_code in (400, 404):
        return True
    if resp.status_code != 200:
        return False
    try:
        return not resp.json().get("products")
    except (ValueError, AttributeError):
        return False
