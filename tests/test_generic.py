import asyncio

import httpx
import pytest

from storeshelf import generic, sitemap

from fixtures import BIGC_HTML, JSONLD_GRAPH, WOO_SIMPLE, WOO_VARIABLE
from test_shopify import no_sleep, router, run  # noqa: F401

D = "example-shop.co.uk"

YOAST_INDEX = """<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://www.example-shop.co.uk/product-sitemap.xml</loc></sitemap>
<sitemap><loc>https://www.example-shop.co.uk/product-sitemap2.xml</loc></sitemap>
<sitemap><loc>https://www.example-shop.co.uk/product_cat-sitemap.xml</loc></sitemap>
<sitemap><loc>https://www.example-shop.co.uk/page-sitemap.xml</loc></sitemap>
</sitemapindex>"""

PRODUCT_SM = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.example-shop.co.uk/shop/</loc></url>
<url><loc>https://www.example-shop.co.uk/product/cold-brew/</loc></url>
<url><loc>https://www.example-shop.co.uk/product-category/coffee/</loc></url>
<url><loc>https://www.example-shop.co.uk/wp-content/uploads/brew.jpg</loc></url>
<url><loc>https://www.example-shop.co.uk/product/stoneware-mug/</loc></url></urlset>"""

PRODUCT_SM2 = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.example-shop.co.uk/product/cold-brew/</loc></url>
<url><loc>https://www.example-shop.co.uk/product/tea-tin/</loc></url></urlset>"""

PAGE_SM = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.example-shop.co.uk/about/</loc></url></urlset>"""


def yoast_routes():
    return {
        "/sitemap_index.xml": httpx.Response(200, text=YOAST_INDEX),
        "/product-sitemap.xml": httpx.Response(200, text=PRODUCT_SM),
        "/product-sitemap2.xml": httpx.Response(200, text=PRODUCT_SM2),
        "/product_cat-sitemap.xml": httpx.Response(200, text=PRODUCT_SM),
        "/page-sitemap.xml": httpx.Response(200, text=PAGE_SM),
    }


def test_discover_woocommerce_urls():
    async def go():
        async with router(yoast_routes()) as c:
            return await sitemap.discover_product_urls(D, c, platform="woocommerce")

    assert run(go()) == [
        "https://www.example-shop.co.uk/product/cold-brew/",
        "https://www.example-shop.co.uk/product/stoneware-mug/",
        "https://www.example-shop.co.uk/product/tea-tin/",
    ]


def test_discover_generic_follows_all_but_taxonomy():
    async def go():
        async with router(yoast_routes()) as c:
            return await sitemap.discover_product_urls(D, c)

    urls = run(go())
    assert "https://www.example-shop.co.uk/about/" in urls
    assert not any("product-category" in u or u.endswith(".jpg") for u in urls)


def test_discover_falls_back_to_sitemap_xml():
    routes = {"/sitemap.xml": httpx.Response(200, text=PRODUCT_SM2)}

    async def go():
        async with router(routes) as c:
            return await sitemap.discover_product_urls(D, c)

    assert len(run(go())) == 2


def test_discover_nothing():
    async def go():
        async with router({}) as c:
            return await sitemap.discover_product_urls(D, c)

    assert run(go()) == []


def test_detect_platform():
    assert generic.detect_platform(WOO_SIMPLE) == "woocommerce"
    assert generic.detect_platform(BIGC_HTML) == "bigcommerce"
    assert generic.detect_platform('<script src="https://cdn.shopify.com/s/x.js"></script>') == "shopify"
    assert generic.detect_platform(JSONLD_GRAPH) == "other"


def test_generic_product_picks_parser():
    routes = {
        "/product/cold-brew/": httpx.Response(200, text=WOO_VARIABLE),
        "/tote": httpx.Response(200, text=BIGC_HTML),
        "/desk": httpx.Response(200, text=JSONLD_GRAPH),
    }

    async def go(path):
        async with router(routes) as c:
            return await generic.product(f"https://www.example-shop.co.uk{path}", c)

    assert run(go("/product/cold-brew/")).source == "woocommerce"
    assert run(go("/tote")).source == "bigcommerce"
    assert run(go("/desk")).source == "jsonld"
    assert run(go("/missing")) is None
