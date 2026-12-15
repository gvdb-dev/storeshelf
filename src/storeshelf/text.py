"""Small helpers for cleaning text and numbers read from store pages."""

from __future__ import annotations

import html
import re

_NUMBER = re.compile(r"\d[\d.,']*(?:[\s\u00a0\u202f]\d{3}(?![\d])[\d.,']*)*")


def decode_entities(value):
    """Turn `&amp;` and friends back into characters. Use on names and titles only.

    Descriptions keep their HTML, where entities mean something. Values that are
    not strings come back unchanged.
    """
    if isinstance(value, str):
        return html.unescape(value)
    return value


def clean(value):
    """Remove NUL characters, which many databases refuse."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    return value


def parse_price(value) -> float | None:
    """Read a price from a number or from text such as "$1,299.00" or "1.299,00 €".

    When both "." and "," appear, the last one is the decimal mark. A lone ","
    followed by one or two digits is a decimal mark; otherwise it separates
    thousands. A space joins digits only as a thousands group ("1 299,00"), so
    "19.99 15.99" reads as 19.99. Returns None when there is no number.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUMBER.search(str(value))
    if not match:
        return None
    parts = re.split(r"[\s\u00a0\u202f]+", match.group(0).strip())
    num = parts[0]
    for part in parts[1:]:
        if "." in num or "," in num:
            break
        num += part
    num = num.replace("'", "").rstrip(".,")
    if "." in num and "," in num:
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        head, _, tail = num.rpartition(",")
        if len(tail) in (1, 2) and "," not in head:
            num = f"{head}.{tail}"
        else:
            num = num.replace(",", "")
    elif num.count(".") > 1:
        num = num.replace(".", "")
    try:
        return float(num)
    except ValueError:
        return None


def parse_availability(value) -> str | None:
    """Turn a schema.org availability value into in_stock, out_of_stock, preorder or limited."""
    if not value:
        return None
    s = str(value).lower()
    if "outofstock" in s or "out_of_stock" in s or "soldout" in s or "discontinued" in s:
        return "out_of_stock"
    if "preorder" in s or "presale" in s or "backorder" in s:
        return "preorder"
    if "limited" in s:
        return "limited"
    if "instock" in s or "in_stock" in s or "onlineonly" in s or "instoreonly" in s:
        return "in_stock"
    return None


def gender(raw: str) -> str:
    """Normalise a gender label to mens, womens, unisex or kids where it is one of those."""
    s = raw.lower().strip()
    if s in ("male", "men", "mens", "man", "men's"):
        return "mens"
    if s in ("female", "women", "womens", "woman", "women's"):
        return "womens"
    if s == "unisex":
        return "unisex"
    if s in ("kids", "children", "child", "boys", "girls"):
        return "kids"
    return s
