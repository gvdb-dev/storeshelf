"""Barcodes (GTIN, EAN, UPC) for known variant ids, found anywhere on a product page.

Themes hide barcodes in many different places. Rather than learning each theme,
this follows the data: it looks for the variant ids you already know (from
/products.json) and reads the barcode next to them. So it keeps working when a
store changes its theme.

1. Parse every script that mentions one of the ids, and walk the JSON in it.
2. For ids still missing, look for "barcode":"<digits>" close to the id in the raw page.
"""

from __future__ import annotations

import json
import re

from . import jsonld

_SCRIPT = re.compile(r"<script[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
_ASSIGN_START = re.compile(r"[=:]\s*([\[{])")
_NEAR_BARCODE = re.compile(r'"barcode"\s*:\s*"(\d{8,14})"')
_MAX_SCAN = 500_000


def find_barcodes(html: str, variant_ids: set[str]) -> dict[str, str]:
    """Return {variant id: barcode} for the ids whose barcode is on the page."""
    ids = {str(v) for v in variant_ids}
    if not ids:
        return {}
    found: dict[str, str] = {}
    for match in _SCRIPT.finditer(html):
        content = match.group(1).strip()
        if content and any(vid in content for vid in ids):
            _from_script(content, ids, found)
    if len(found) < len(ids):
        _by_proximity(html, ids, found)
    return found


def jsonld_gtin(html) -> str | None:
    """The product-level barcode from JSON-LD, if any."""
    node = jsonld.find_product_node(html)
    return jsonld.gtin_of(node) if node else None


def _from_script(content: str, ids: set[str], found: dict[str, str]) -> None:
    try:
        _walk(json.loads(content), ids, found, 0)
        return
    except (json.JSONDecodeError, TypeError):
        pass
    for m in _ASSIGN_START.finditer(content):
        blob = _balanced(content, m.start(1))
        if blob and len(blob) > 50:
            try:
                _walk(json.loads(blob), ids, found, 0)
            except (json.JSONDecodeError, TypeError):
                continue


def _balanced(text: str, start: int) -> str | None:
    """The JSON object or array that starts at text[start], respecting strings."""
    open_char = text[start]
    close_char = "}" if open_char == "{" else "]"
    depth = 0
    in_string = False
    escape = False
    for i in range(start, min(start + _MAX_SCAN, len(text))):
        c = text[i]
        if escape:
            escape = False
        elif c == "\\" and in_string:
            escape = True
        elif c == '"':
            in_string = not in_string
        elif not in_string:
            if c == open_char:
                depth += 1
            elif c == close_char:
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
    return None


def _walk(obj, ids: set[str], found: dict[str, str], depth: int) -> None:
    if depth > 10:
        return
    if isinstance(obj, dict):
        oid = str(obj.get("id", ""))
        if oid in ids:
            barcode = str(obj.get("barcode") or "").strip()
            if len(barcode) >= 8:
                found[oid] = barcode
            return
        variants = obj.get("variants")
        if isinstance(variants, list):
            for v in variants:
                _walk(v, ids, found, depth + 1)
            return
        for val in obj.values():
            if isinstance(val, (dict, list)):
                _walk(val, ids, found, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _walk(item, ids, found, depth + 1)


def _by_proximity(html: str, ids: set[str], found: dict[str, str]) -> None:
    for vid in ids:
        if vid in found:
            continue
        for m in re.finditer(r"(?<!\d)" + re.escape(vid) + r"(?!\d)", html):
            window = html[max(0, m.start() - 200):m.end() + 500]
            near = _NEAR_BARCODE.search(window)
            if near:
                found[vid] = near.group(1)
                break
