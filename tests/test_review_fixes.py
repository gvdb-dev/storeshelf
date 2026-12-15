"""Inputs found in review: error answers mid-catalogue, malformed store data, odd prices."""

import time

import httpx
import pytest

import storeshelf
from storeshelf import shopify
from storeshelf.models import PasswordProtected
from storeshelf.parse import bigcommerce, jsonld
from storeshelf.parse import shopify as sp
from storeshelf.parse import woocommerce
from storeshelf.parse.barcodes import find_barcodes
from storeshelf.text import parse_price

from fixtures import PASSWORD_SPLASH, shopify_product
from test_shopify import no_sleep, router, run  # noqa: F401

D = "example-store.com"
PJ1 = "/products.json?limit=250&page=1"
PJ2 = "/products.json?limit=250&page=2"


def full_page():
    return httpx.Response(200, json={"products": [shopify_product(i) for i in range(1, 251)]})


# I1
def test_password_page_with_401_status():
    async def go():
        async with router({PJ1: httpx.Response(401, text=PASSWORD_SPLASH)}) as c:
            return await storeshelf.read_catalogue(D, c)

    with pytest.raises(PasswordProtected):
        run(go())


def test_password_page_with_401_on_product():
    async def go():
        async with router({"/products/x.json": httpx.Response(401, text=PASSWORD_SPLASH)}) as c:
            return await shopify.product(f"{D}/products/x", c)

    with pytest.raises(PasswordProtected):
        run(go())


# I2
@pytest.mark.parametrize("status", [403, 429, 503])
def test_later_page_error_keeps_products(status):
    async def go():
        async with router({PJ1: full_page(), PJ2: httpx.Response(status)}) as c:
            return await storeshelf.read_catalogue(D, c)

    assert len(run(go())) == 250


# I3
def test_empty_barcode_does_not_borrow_neighbours():
    html = """<script>var p = {"product":{"variants":[
      {"id":1111111,"barcode":""},{"id":2222222,"barcode":"5012345678900"}]}};</script>"""
    assert find_barcodes(html, {"1111111", "2222222"}) == {"2222222": "5012345678900"}
    meta = sp.page_meta(html, {"1111111", "2222222"})
    assert "1111111" not in meta.get("variant_extras", {})


def test_proximity_window_stops_at_next_id():
    html = '<div data-x=\'{"id":1111111,"title":"S"},{"id":2222222,"barcode":"5012345678900"}\'></div>'
    assert find_barcodes(html, {"1111111"}) == {}


# I4
def test_breadcrumb_list_as_single_object():
    html = """<script type="application/ld+json">{"@type":"BreadcrumbList",
      "itemListElement":{"@type":"ListItem","name":"Home"}}</script>"""
    assert jsonld.breadcrumb(html) is None
    sp.page_meta(html)


def test_product_group_with_odd_offers():
    html = """<script type="application/ld+json">{"@type":"ProductGroup","name":"G",
      "hasVariant":[{"@type":"Product","name":"A","offers":["x"]},"y"]}</script>"""
    p = jsonld.parse_product(html, "u")
    assert len(p.variants) == 1


def test_null_product_json():
    async def go():
        async with router({"/products/x.json": httpx.Response(200, json={"product": None})}) as c:
            return await storeshelf.read_product(f"https://{D}/products/x", c)

    assert run(go()) is None


def test_catalogue_item_with_nulls():
    bad = {"id": 1, "title": "Odd", "handle": "odd", "variants": None, "options": None, "tags": None,
           "images": None}
    strange = {"id": 2, "title": "Strange", "handle": "strange", "variants": ["v"], "options": ["o"]}
    p = sp.product_from_json(D, bad)
    assert p.variants == [] and p.option_names == []
    assert sp.product_from_json(D, strange).variants == []


def test_woocommerce_attributes_as_list():
    html = """<body class="single-product"><h1 class="product_title">Mug</h1>
    <form class="variations_form cart" data-product_variations='[{"attributes":["x"],"display_price":5}]'></form></body>"""
    p = woocommerce.parse_product(html, "u")
    assert p.variants[0].price == 5.0 and p.variants[0].options == {}


def test_sitemap_catalogue_survives_one_bad_product():
    from test_shopify import sitemap_routes
    routes = sitemap_routes()
    routes["/products/red-shirt.json"] = httpx.Response(200, json={"product": None})
    routes["/products/blue-shirt.json"] = httpx.Response(200, json={"product": shopify_product(2, "blue-shirt")})
    routes["/products/green-shirt.json"] = httpx.Response(200, json={"product": shopify_product(3, "green-shirt")})

    async def go():
        async with router(routes) as c:
            return await shopify.catalogue_from_sitemap(D, c)

    assert [p.handle for p in run(go())] == ["blue-shirt", "green-shirt"]


# I5
def test_bigcommerce_skips_msrp_and_was_price():
    html = """<h1 class="productView-title">Tote</h1><div class="productView-price">
    <div class="price-section price-section--withoutTax rrp-price--withoutTax" style="display: none;">MSRP: <span class="price price--rrp"></span></div>
    <div class="price-section price-section--withoutTax non-sale-price--withoutTax">Was: <span class="price price--non-sale">$30.00</span></div>
    <div class="price-section price-section--withoutTax"><span class="price price--withoutTax">$20.00</span></div></div>"""
    p = bigcommerce.parse_product(html, "u")
    assert p.variants[0].price == 20.0
    assert p.variants[0].compare_at_price == 30.0


# M1, promoted: two prices side by side, one-digit decimals
@pytest.mark.parametrize("raw, expected", [
    ("19.99 15.99", 19.99), ("19.99 159.99", 19.99), ("1 299 999", 1299999.0), ("12,5 €", 12.5), ("1 299,00 €", 1299.0), ("12 345", 12345.0),
    ("$1,299.00", 1299.0), ("1.299,00 €", 1299.0),
])
def test_more_price_formats(raw, expected):
    assert parse_price(raw) == expected


# M3, promoted: big inline theme scripts stay fast
def test_big_inline_script_is_fast():
    body = ('x = {"variants_list": "' + "a" * 40 + '", ') * 8000 + '"barcode": 1'
    html = "<script>" + body + "</script>"
    start = time.monotonic()
    sp.page_meta(html, {"123"})
    assert time.monotonic() - start < 1.5


def test_product_json_larger_than_one_slice_is_still_read():
    big = "d" * 300_000
    html = ('<script>window.meta = {"product":{"description":"' + big +
            '","variants":[{"id":4444444,"barcode":"5012345678917"}]}};</script>')
    assert find_barcodes(html, {"4444444"}) == {"4444444": "5012345678917"}
