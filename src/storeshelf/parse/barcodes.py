"""Barcodes (GTIN, EAN, UPC) for known variant ids, found anywhere on a product page.

Themes hide barcodes in many different places. Rather than learning each theme,
this follows the data: it looks for the variant ids you already know (from
/products.json) and reads the barcode next to them. So it keeps working when a
store changes its theme.

1. Parse every script that mentions one of the ids, and walk the JSON in it.
2. For ids not seen in any JSON, look for "barcode":"<digits>" after the id in the raw
   page, stopping at the next "id", so one variant never takes its neighbour's barcode.
"""

from __future__ import annotations

import json
import re

from . import jsonld

_SCRIPT = re.compile(r"<script[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
_ASSIGN_START = re.compile(r"[=:]\s*([\[{])")
_NEAR_BARCODE = re.compile(r'"barcode"\s*:\s*"(\d{8,14})"')
_NEXT_ID = re.compile(r'"id"\s*:')
_DECODER = json.JSONDecoder()
_CHUNK = 256_000
_FULL_TRIES = 3


def find_barcodes(html: str, variant_ids: set[str]) -> dict[str, str]:
    """Return {variant id: barcode} for the ids whose barcode is on the page."""
    ids = {str(v) for v in variant_ids}
    if not ids:
        return {}
    found: dict[str, str] = {}
    seen: set[str] = set()
    for match in _SCRIPT.finditer(html):
        content = match.group(1).strip()
        if content and any(vid in content for vid in ids):
            _from_script(content, ids, found, seen)
    missing = ids - seen - set(found)
    if missing:
        _by_proximity(html, missing, found)
    return found


def jsonld_gtin(html) -> str | None:
    """The product-level barcode from JSON-LD, if any."""
    node = jsonld.find_product_node(html)
    return jsonld.gtin_of(node) if node else None


def _from_script(content: str, ids: set[str], found: dict[str, str], seen: set[str]) -> None:
    for obj in json_objects(content):
        _walk(obj, ids, found, seen, 0)


def json_objects(text: str):
    """Every JSON object or array in `text` that follows "=" or ":", outermost first.

    Uses the C JSON decoder from each candidate start, so text that is not JSON
    fails fast, and skips past each object it decodes, so the cost stays close to
    the length of the text.
    """
    stripped = text.strip()
    if stripped[:1] in ("{", "["):
        try:
            yield json.loads(stripped)
            return
        except (json.JSONDecodeError, TypeError):
            pass
    pos = 0
    full_tries = _FULL_TRIES
    for m in _ASSIGN_START.finditer(text):
        start = m.start(1)
        if start < pos:
            continue
        # Decode from a bounded slice: a failed decode costs time in proportion to
        # what it is given, and scripts can be long with many false starts.
        chunk = text[start:start + _CHUNK]
        try:
            obj, end = _DECODER.raw_decode(chunk)
        except (json.JSONDecodeError, ValueError):
            if len(chunk) < _CHUNK or full_tries <= 0:
                continue
            full_tries -= 1
            try:
                obj, end = _DECODER.raw_decode(text, start)
            except (json.JSONDecodeError, ValueError):
                continue
            end -= start
        pos = start + end
        yield obj


def _walk(obj, ids: set[str], found: dict[str, str], seen: set[str], depth: int) -> None:
    if depth > 10:
        return
    if isinstance(obj, dict):
        oid = str(obj.get("id", ""))
        if oid in ids:
            seen.add(oid)
            barcode = str(obj.get("barcode") or "").strip()
            if len(barcode) >= 8:
                found[oid] = barcode
            return
        variants = obj.get("variants")
        if isinstance(variants, list):
            for v in variants:
                _walk(v, ids, found, seen, depth + 1)
            return
        for val in obj.values():
            if isinstance(val, (dict, list)):
                _walk(val, ids, found, seen, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _walk(item, ids, found, seen, depth + 1)


def _by_proximity(html: str, ids: set[str], found: dict[str, str]) -> None:
    for vid in ids:
        for m in re.finditer(r"(?<!\d)" + re.escape(vid) + r"(?!\d)", html):
            window = html[m.end():m.end() + 500]
            nxt = _NEXT_ID.search(window)
            if nxt:
                window = window[:nxt.start()]
            near = _NEAR_BARCODE.search(window)
            if near:
                found[vid] = near.group(1)
                break
