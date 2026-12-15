import pytest

from storeshelf.models import Product, Variant
from storeshelf.text import clean, decode_entities, gender, parse_availability, parse_price


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1.299,00 €", 1299.0),
        ("$1,299.00", 1299.0),
        ("£12", 12.0),
        (19.95, 19.95),
        (20, 20.0),
        ("12,50", 12.5),
        ("1,299", 1299.0),
        ("AU$ 39.95", 39.95),
        ("", None),
        ("free", None),
        (None, None),
        (True, None),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://schema.org/InStock", "in_stock"),
        ("http://schema.org/OutOfStock", "out_of_stock"),
        ("PreOrder", "preorder"),
        ("https://schema.org/LimitedAvailability", "limited"),
        ("", None),
        (None, None),
    ],
)
def test_parse_availability(raw, expected):
    assert parse_availability(raw) == expected


def test_has_price():
    assert Product(url="u", title="t").has_price is False
    assert Product(url="u", title="t", variants=[Variant(price=0)]).has_price is False
    assert Product(url="u", title="t", variants=[Variant(price=5)]).has_price is True


def test_as_dict():
    d = Product(url="u", title="t", variants=[Variant(price=5)]).as_dict()
    assert d["variants"][0]["price"] == 5
    assert d["rating"] is None


def test_text_helpers():
    assert clean("a\x00b") == "ab"
    assert clean(None) is None
    assert decode_entities("Tom &amp; Co") == "Tom & Co"
    assert decode_entities(None) is None
    assert gender("Men") == "mens"
    assert gender("girls") == "kids"
