"""Fetching, kept polite and plain.

storeshelf sends an honest User-Agent and waits between requests. It does not
pretend to be a browser and has no proxy logic. To route requests your own way,
pass any client with an httpx-like `async get(url, **kwargs)`; the response needs
`status_code`, `text`, `headers` and `json()`.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

import httpx

from . import __version__
from .models import FetchError

logger = logging.getLogger("storeshelf")

USER_AGENT = f"storeshelf/{__version__} (+https://github.com/gvdb-dev/storeshelf)"
MAX_WAIT_S = 30


class Client(Protocol):
    async def get(self, url: str, **kwargs: Any) -> Any: ...


def default_client(timeout: float = 15.0) -> httpx.AsyncClient:
    """An httpx client that follows redirects and says who it is."""
    return httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.8"},
    )


async def get(client: Client, url: str, *, retries: int = 2, **kwargs: Any):
    """GET a URL. On 429, wait (Retry-After, at most 30 s) and try again up to `retries` times.

    Returns the response whatever its status, so callers decide what a 404 means.
    Network failures raise FetchError with status None.
    """
    resp = None
    for attempt in range(retries + 1):
        try:
            resp = await client.get(url, **kwargs)
        except FetchError:
            raise
        except Exception as exc:  # noqa: BLE001, any transport error from any client
            raise FetchError(None, url, str(exc) or type(exc).__name__) from exc
        if getattr(resp, "status_code", 200) != 429 or attempt == retries:
            return resp
        wait = _retry_after(resp.headers.get("Retry-After"), attempt)
        logger.info("429 from %s, waiting %ss", url, wait)
        await asyncio.sleep(wait)
    return resp


def _retry_after(value, attempt: int) -> float:
    try:
        return max(0.0, min(float(value), MAX_WAIT_S))
    except (TypeError, ValueError):
        return min(5 * (attempt + 1), MAX_WAIT_S)
