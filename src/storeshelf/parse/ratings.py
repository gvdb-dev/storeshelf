"""Star ratings from product pages.

Tried in order: schema.org JSON-LD, Judge.me, Stamped, Yotpo, rating meta tags,
then an "4.5 out of 5" label on a rating element. Values outside 0 to 5 are ignored.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from ..models import Rating
from . import jsonld


def extract_rating(html) -> Rating | None:
    soup = html if isinstance(html, BeautifulSoup) else BeautifulSoup(html, "html.parser")
    for finder in (_schema_org, _judgeme, _stamped, _yotpo, _meta, _aria_label):
        found = finder(soup)
        if found:
            return found
    return None


def _schema_org(soup):
    for node in jsonld.iter_nodes(soup):
        if jsonld.has_type(node, jsonld.PRODUCT_TYPES):
            found = jsonld.rating_of(node)
            if found:
                return found
    return None


def _from_attrs(el, value_attr: str, count_attr: str, source: str):
    if el is None:
        return None
    value = _rating(el.get(value_attr))
    if value is None:
        return None
    return Rating(value=value, count=_count(el.get(count_attr)) or 0, source=source)


def _judgeme(soup):
    el = soup.find(class_=re.compile(r"jdgm", re.I), attrs={"data-average-rating": True})
    return _from_attrs(el, "data-average-rating", "data-number-of-reviews", "judge_me")


def _stamped(soup):
    el = soup.find(class_=re.compile(r"stamped", re.I), attrs={"data-rating": True})
    return _from_attrs(el, "data-rating", "data-count", "stamped")


def _yotpo(soup):
    el = soup.find(class_=re.compile(r"yotpo", re.I), attrs={"data-average-score": True})
    return _from_attrs(el, "data-average-score", "data-number-of-reviews", "yotpo")


def _meta(soup):
    tag = soup.find("meta", attrs={"property": "og:rating"}) or soup.find("meta", attrs={"name": "rating"})
    if not tag:
        return None
    value = _rating(tag.get("content"))
    if value is None:
        return None
    count_tag = soup.find("meta", attrs={"property": "og:rating_count"})
    count = _count(count_tag.get("content")) if count_tag else None
    return Rating(value=value, count=count or 0, source="meta")


def _aria_label(soup):
    el = soup.find(class_=re.compile(r"star-rating|product-rating|review-rating", re.I))
    if not el:
        return None
    m = re.search(r"([\d.]+)\s*(?:out of|/)\s*5", el.get("aria-label", ""))
    if not m:
        return None
    value = _rating(m.group(1))
    if value is None:
        return None
    count_el = el.find_next(class_=re.compile(r"count|total|num", re.I))
    count = _count(count_el.get_text()) if count_el else None
    return Rating(value=value, count=count or 0, source="css_pattern")


def _rating(val) -> float | None:
    try:
        f = float(str(val).strip())
    except (TypeError, ValueError):
        return None
    return f if 0 < f <= 5 else None


def _count(val) -> int | None:
    if val is None:
        return None
    digits = re.sub(r"[^\d]", "", str(val))
    return int(digits) if digits else None
