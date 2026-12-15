from storeshelf.parse import bigcommerce, jsonld, woocommerce
from storeshelf.parse.barcodes import find_barcodes, jsonld_gtin
from storeshelf.parse.ratings import extract_rating

from fixtures import (
    ARIA_HTML, BAD_RATING_HTML, BIGC_HTML, JSONLD_AGGREGATE, JSONLD_GRAPH, JSONLD_GROUP,
    JUDGEME_HTML, STAMPED_HTML, THEME_BARCODES_HTML, WOO_ARCHIVE, WOO_SIMPLE, WOO_VARIABLE,
    YOTPO_HTML,
)


def test_jsonld_graph_with_type_list():
    p = jsonld.parse_product(JSONLD_GRAPH, "https://example-shop.de/desk")
    assert p.title == "Walnut Desk & Chair"
    assert p.brand == "Oakline"
    assert p.source == "jsonld"
    assert p.gtin == "4000000000017"
    assert p.image_url == "https://example-shop.de/img/desk.jpg"
    assert p.description == "A solid desk."
    v = p.variants[0]
    assert v.price == 1299.0
    assert v.currency == "EUR"
    assert v.sku == "DESK-1"
    assert v.available is True
    assert v.compare_at_price is None
    assert p.rating.value == 4.6 and p.rating.count == 31


def test_jsonld_product_group():
    p = jsonld.parse_product(JSONLD_GROUP, "https://example-shop.co.uk/sock")
    assert p.title == "Trail Sock"
    assert [v.sku for v in p.variants] == ["SOCK-S", "SOCK-L"]
    assert [v.price for v in p.variants] == [12.5, 12.5]
    assert [v.available for v in p.variants] == [True, False]
    assert p.variants[0].barcode == "9300000000028"
    assert p.variants[0].options == {"size": "S"}


def test_jsonld_aggregate_offer_without_currency():
    p = jsonld.parse_product(JSONLD_AGGREGATE, "https://example-store.com/gift")
    assert len(p.variants) == 1
    assert p.variants[0].price == 10.0
    assert p.variants[0].currency is None


def test_jsonld_none_without_product():
    assert jsonld.parse_product("<html><p>hello</p></html>", "u") is None


def test_ratings_each_source():
    assert extract_rating(JUDGEME_HTML).source == "judge_me"
    r = extract_rating(YOTPO_HTML)
    assert (r.value, r.count, r.source) == (4.2, 1204, "yotpo")
    assert extract_rating(STAMPED_HTML).source == "stamped"
    r = extract_rating(ARIA_HTML)
    assert (r.value, r.count, r.source) == (4.5, 88, "css_pattern")
    assert extract_rating(JSONLD_GRAPH).source == "schema_org"


def test_rating_out_of_range_ignored():
    assert extract_rating(BAD_RATING_HTML) is None


def test_find_barcodes():
    assert find_barcodes(THEME_BARCODES_HTML, {"111"}) == {"111": "9300000000011"}
    assert find_barcodes(THEME_BARCODES_HTML, {"999"}) == {}
    assert find_barcodes(THEME_BARCODES_HTML, set()) == {}
    assert jsonld_gtin(JSONLD_GRAPH) == "4000000000017"


def test_woocommerce_variable():
    p = woocommerce.parse_product(WOO_VARIABLE, "https://example-shop.co.uk/p/brew")
    assert p.source == "woocommerce"
    assert p.title == "Oakline – Cold Brew Coffee"
    assert p.brand == "Oakline"
    assert p.image_url == "https://example-shop.co.uk/brew.jpg"
    assert len(p.variants) == 2
    assert p.variants[0].options == {"size": "500g", "flavour": "vanilla-bean"}
    assert p.variants[0].price == 14.5
    assert p.variants[0].compare_at_price == 18.0
    assert p.variants[1].compare_at_price is None
    assert p.variants[1].available is False
    assert all(v.currency is None for v in p.variants)
    assert p.rating.source == "judge_me"


def test_woocommerce_simple_european_price():
    p = woocommerce.parse_product(WOO_SIMPLE, "https://example-shop.de/p/mug")
    assert p.variants[0].price == 1299.0


def test_woocommerce_archive_is_not_a_product():
    assert woocommerce.parse_product(WOO_ARCHIVE, "https://example-shop.co.uk/shop") is None
    assert woocommerce.is_product_page(WOO_ARCHIVE) is False


def test_bigcommerce():
    p = bigcommerce.parse_product(BIGC_HTML, "https://example-store.com/tote")
    assert p.source == "bigcommerce"
    assert p.title == "Canvas Tote"
    assert p.brand == "Fieldwork"
    assert p.variants[0].price == 49.95
    assert p.variants[0].currency is None
    assert p.image_url == "https://example-store.com/tote.jpg"
