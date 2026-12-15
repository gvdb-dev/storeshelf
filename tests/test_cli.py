import json

import httpx
import pytest

import storeshelf
from storeshelf import cli, fetch

from fixtures import PASSWORD_SPLASH, WOO_VARIABLE, shopify_product
from test_shopify import no_sleep, router, run  # noqa: F401


def shop_routes():
    return {"/products.json?limit=250&page=1": httpx.Response(
        200, json={"products": [shopify_product(i) for i in range(1, 6)]})}


@pytest.fixture
def client_from(monkeypatch):
    seen = []

    def use(routes):
        def make(*_a, **_k):
            return router(routes, log=seen)
        monkeypatch.setattr(fetch, "default_client", make)
        return seen
    return use


def test_cli_limit(client_from, capsys):
    client_from(shop_routes())
    assert cli.main(["example-store.com", "--limit", "2"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["title"] == "Linen Shirt 1 & Co"


def test_cli_password(client_from, capsys):
    client_from({"/products.json?limit=250&page=1": httpx.Response(200, text=PASSWORD_SPLASH)})
    assert cli.main(["example-store.com"]) == 2
    assert "password" in capsys.readouterr().err


def test_cli_single_product(client_from, capsys):
    client_from({"/product/cold-brew/": httpx.Response(200, text=WOO_VARIABLE)})
    assert cli.main(["https://www.example-shop.co.uk/product/cold-brew/"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["source"] == "woocommerce"


def test_read_catalogue_normalises_host(client_from):
    seen = client_from(shop_routes())
    products = run(storeshelf.read_catalogue("https://www.example-store.com/", limit=3))
    assert len(products) == 3
    assert products[0].url.startswith("https://www.example-store.com/products/")


def test_read_catalogue_falls_back_to_sitemap_for_other_stores(client_from):
    from test_generic import yoast_routes
    routes = yoast_routes()
    routes["/products.json?limit=250&page=1"] = httpx.Response(404)
    routes["/"] = httpx.Response(200, text='<html><meta name="generator" content="WooCommerce 9"></html>')
    for slug in ("cold-brew", "stoneware-mug", "tea-tin"):
        routes[f"/product/{slug}/"] = httpx.Response(200, text=WOO_VARIABLE)
    client_from(routes)
    products = run(storeshelf.read_catalogue("example-shop.co.uk", limit=2))
    assert [p.source for p in products] == ["woocommerce", "woocommerce"]


def test_public_names():
    for name in ("Product", "Variant", "Rating", "Collection", "PasswordProtected", "FetchError",
                 "StoreshelfError", "read_product", "read_catalogue", "catalogue_unchanged",
                 "MemoryEtagStore", "extract_rating", "find_barcodes", "__version__"):
        assert hasattr(storeshelf, name), name
