import asyncio
import json

import httpx
import pytest

from storeshelf import fetch
from storeshelf.models import FetchError
from storeshelf.parse import shopify as sp

from fixtures import LINKS_TO_PASSWORD, PASSWORD_SPLASH, PASSWORD_SPLASH_DEV, SHOPIFY_PAGE, shopify_product


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def _sleep(_s):
        return None
    monkeypatch.setattr(asyncio, "sleep", _sleep)


def router(routes, log=None):
    """A client whose answers come from routes: {"/path?query": Response or callable}."""
    def handler(request):
        key = request.url.raw_path.decode()
        if log is not None:
            log.append((key, dict(request.headers)))
        target = routes.get(key, routes.get(request.url.path))
        if target is None:
            return httpx.Response(404, text="not found")
        return target(request) if callable(target) else target
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://example-store.com")


def run(coro):
    return asyncio.run(coro)


# Task 3: parsing and fetching

def test_product_from_json_options_and_tags():
    p = sp.product_from_json("example-store.com", shopify_product(7))
    assert p.id == "7" and p.handle == "product-7" and p.source == "shopify_json"
    assert p.title == "Linen Shirt 7 & Co"
    assert p.url == "https://example-store.com/products/product-7"
    assert p.tags == ["summer", "linen"]
    assert p.option_names == ["Colour", "Size"]
    assert p.variants[0].options == {"Colour": "Red", "Size": "M"}
    assert p.variants[0].price == 49.0 and p.variants[0].compare_at_price == 59.0
    assert p.variants[1].available is False
    assert p.brand == "Fieldwork" and p.image_url.endswith("product-7.jpg")


def test_product_from_json_tag_list():
    assert sp.product_from_json("x.com", shopify_product(7, tags=["a", "b"])).tags == ["a", "b"]


def test_product_from_json_with_page():
    meta = sp.page_meta(SHOPIFY_PAGE)
    assert meta["brand"] == "Fieldwork Studio"
    assert meta["collection"] == "Shirts"
    assert meta["gender"] == "mens"
    assert meta["rating"].value == 4.9
    p = sp.product_from_json("example-store.com", shopify_product(7), meta)
    assert p.source == "shopify_page"
    assert p.brand == "Fieldwork Studio"
    assert p.variants[0].barcode == "9300000000073"
    assert p.variants[0].inventory_qty == 4
    assert p.variants[1].barcode == "9300000000080"
    assert p.rating.count == 14 and p.availability == "in_stock"


def test_password_pages():
    assert sp.looks_password_protected(PASSWORD_SPLASH)
    assert sp.looks_password_protected(PASSWORD_SPLASH_DEV)
    assert not sp.looks_password_protected(LINKS_TO_PASSWORD)


def test_fetch_retries_after_429():
    calls = []

    def answer(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    async def go():
        async with router({"/x": answer}) as c:
            return await fetch.get(c, "https://example-store.com/x")

    assert run(go()).status_code == 200
    assert len(calls) == 2


def test_fetch_network_error_is_fetch_error():
    def boom(request):
        raise httpx.ConnectError("refused")

    async def go():
        async with router({"/x": boom}) as c:
            await fetch.get(c, "https://example-store.com/x")

    with pytest.raises(FetchError) as e:
        run(go())
    assert e.value.status is None


def test_default_client_user_agent():
    async def go():
        async with fetch.default_client() as c:
            return c.headers["User-Agent"]
    assert run(go()).startswith("storeshelf/0.1.0 (+https://github.com/gvdb-dev/storeshelf)")
