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
    from storeshelf import __version__
    assert run(go()).startswith(f"storeshelf/{__version__} (+https://github.com/gvdb-dev/storeshelf)")


# Task 4: readers

from storeshelf import shopify
from storeshelf.models import PasswordProtected

from fixtures import CHALLENGE_HTML

D = "example-store.com"


def page(n, count, start=1):
    return httpx.Response(200, json={"products": [shopify_product(start + i) for i in range(count)]},
                          headers={"ETag": f'W/"p{n}"'})


def pj(n):
    return f"/products.json?limit=250&page={n}"


def test_catalogue_two_pages():
    routes = {pj(1): page(1, 250), pj(2): page(2, 3, start=251)}
    sink = {}

    async def go():
        async with router(routes) as c:
            return await shopify.catalogue(D, c, etag_sink=sink)

    products = run(go())
    assert len(products) == 253
    assert sink == {1: 'W/"p1"', 2: 'W/"p2"'}


def test_catalogue_page_cap_keeps_products():
    routes = {pj(1): page(1, 250), pj(2): httpx.Response(404)}

    async def go():
        async with router(routes) as c:
            return await shopify.catalogue(D, c)

    assert len(run(go())) == 250


def test_catalogue_first_page_404_raises():
    async def go():
        async with router({pj(1): httpx.Response(404)}) as c:
            return await shopify.catalogue(D, c)

    with pytest.raises(FetchError) as e:
        run(go())
    assert e.value.status == 404


def test_catalogue_password_protected():
    async def go():
        async with router({pj(1): httpx.Response(200, text=PASSWORD_SPLASH)}) as c:
            return await shopify.catalogue(D, c)

    with pytest.raises(PasswordProtected):
        run(go())


def test_catalogue_html_challenge_is_empty():
    async def go():
        async with router({pj(1): httpx.Response(200, text=CHALLENGE_HTML)}) as c:
            return await shopify.catalogue(D, c)

    assert run(go()) == []


def test_catalogue_limits():
    routes = {pj(1): page(1, 250), pj(2): page(2, 250, start=251), pj(3): page(3, 5, start=501)}

    async def go(**kw):
        async with router(routes) as c:
            return await shopify.catalogue(D, c, **kw)

    assert len(run(go(max_products=10))) == 10
    assert len(run(go(max_pages=2))) == 500


def test_product_merges_json_and_page():
    item = shopify_product(7, "red-shirt")
    routes = {
        "/products/red-shirt.json": httpx.Response(200, json={"product": item}),
        "/products/red-shirt": httpx.Response(200, text=SHOPIFY_PAGE),
    }

    async def go():
        async with router(routes) as c:
            return await shopify.product(f"{D}/products/red-shirt?variant=70", c)

    p = run(go())
    assert p.handle == "red-shirt" and p.source == "shopify_page"
    assert p.variants[0].barcode == "9300000000073"
    assert p.collection == "Shirts"


def test_product_page_missing_still_returns_json():
    item = shopify_product(7, "red-shirt")

    async def go():
        async with router({"/products/red-shirt.json": httpx.Response(200, json={"product": item})}) as c:
            return await shopify.product(f"https://{D}/products/red-shirt", c)

    p = run(go())
    assert p.source == "shopify_json" and p.id == "7"


def test_parse_product_url():
    assert shopify.parse_product_url("example-store.com/products/red-shirt?variant=1") == (D, "red-shirt")
    assert shopify.parse_product_url("https://www.example-store.com/collections/x/products/red-shirt") == (
        "www.example-store.com", "red-shirt")
    with pytest.raises(ValueError):
        shopify.parse_product_url("https://example-store.com/pages/about")


SITEMAP_INDEX = """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://example-store.com/sitemap_products_1.xml?from=1&amp;to=9</loc></sitemap>
<sitemap><loc>https://example-store.com/sitemap_products_2.xml?from=10&amp;to=19</loc></sitemap>
<sitemap><loc>https://example-store.com/sitemap_collections_1.xml</loc></sitemap>
<sitemap><loc>https://example-store.com/sitemap_pages_1.xml</loc></sitemap>
</sitemapindex>"""

SITEMAP_P1 = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://example-store.com/</loc></url>
<url><loc>https://example-store.com/products/red-shirt</loc></url>
<url><loc>https://example-store.com/products/red-shirt?variant=70</loc></url>
<url><loc>https://example-store.com/products/blue-shirt</loc></url></urlset>"""

SITEMAP_P2 = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://example-store.com/products/green-shirt</loc></url></urlset>"""

SITEMAP_COLLECTIONS = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://example-store.com/collections/shirts</loc></url>
<url><loc>https://example-store.com/collections/all</loc></url></urlset>"""


def sitemap_routes():
    return {
        "/sitemap.xml": httpx.Response(200, text=SITEMAP_INDEX),
        "/sitemap_products_1.xml": httpx.Response(200, text=SITEMAP_P1),
        "/sitemap_products_2.xml": httpx.Response(200, text=SITEMAP_P2),
        "/sitemap_collections_1.xml": httpx.Response(200, text=SITEMAP_COLLECTIONS),
    }


def test_sitemap_product_urls():
    async def go():
        async with router(sitemap_routes()) as c:
            return await shopify.sitemap_product_urls(D, c)

    assert run(go()) == [
        "https://example-store.com/products/red-shirt",
        "https://example-store.com/products/blue-shirt",
        "https://example-store.com/products/green-shirt",
    ]


def test_sitemap_password_protected():
    async def go():
        async with router({"/sitemap.xml": httpx.Response(200, text=PASSWORD_SPLASH)}) as c:
            return await shopify.sitemap_product_urls(D, c)

    with pytest.raises(PasswordProtected):
        run(go())


def test_catalogue_from_sitemap():
    routes = sitemap_routes()
    for i, h in enumerate(["red-shirt", "blue-shirt", "green-shirt"]):
        routes[f"/products/{h}.json"] = httpx.Response(200, json={"product": shopify_product(i + 1, h)})

    async def go():
        async with router(routes) as c:
            return await shopify.catalogue_from_sitemap(D, c)

    assert [p.handle for p in run(go())] == ["red-shirt", "blue-shirt", "green-shirt"]


def test_collections():
    routes = sitemap_routes()
    routes["/collections.json?limit=250&page=1"] = httpx.Response(200, json={"collections": [
        {"id": 1, "handle": "shirts", "title": "Shirts &amp; Tops", "products_count": 2, "image": {"src": "s.jpg"}},
        {"id": 2, "handle": "old-sale", "title": "Old sale", "products_count": 40},
    ]})
    routes["/collections/shirts/products.json?limit=250&page=1"] = httpx.Response(
        200, json={"products": [{"id": 11}, {"id": 12}]})

    async def go():
        async with router(routes) as c:
            return await shopify.collections(D, c)

    cols = {c.handle: c for c in run(go())}
    assert cols["shirts"].public and cols["shirts"].product_ids == ["11", "12"]
    assert cols["shirts"].title == "Shirts & Tops"
    assert not cols["old-sale"].public and cols["old-sale"].product_ids == []
