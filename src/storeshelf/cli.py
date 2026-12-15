"""storeshelf on the command line: one JSON object per line."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from urllib.parse import urlparse

from . import __version__, fetch, shopify
from .api import host_of, read_catalogue, read_product
from .models import FetchError, PasswordProtected


def _is_page(target: str) -> bool:
    text = target if "://" in target else f"https://{target}"
    return urlparse(text).path.strip("/") != ""


async def _run(args) -> list[dict]:
    if args.collections:
        async with fetch.default_client() as c:
            cols = await shopify.collections(host_of(args.target), c, delay=args.delay,
                                             max_collections=args.limit)
        return [col.as_dict() for col in cols]
    if _is_page(args.target):
        found = await read_product(args.target)
        return [found.as_dict()] if found else []
    products = await read_catalogue(args.target, limit=args.limit, pages=args.pages, delay=args.delay)
    return [p.as_dict() for p in products]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="storeshelf",
        description="Read an online store's products. Give a store's domain for its catalogue, "
                    "or a product page URL for one product. Prints one JSON object per line.",
    )
    parser.add_argument("target", help="example-store.com, or https://example-store.com/products/red-shirt")
    parser.add_argument("--limit", type=int, default=None, help="stop after this many products")
    parser.add_argument("--pages", action="store_true",
                        help="Shopify: also read each product page (barcodes, stock, ratings); slow")
    parser.add_argument("--collections", action="store_true", help="Shopify: list collections instead")
    parser.add_argument("--delay", type=float, default=0.5, help="seconds between requests (default 0.5)")
    parser.add_argument("--version", action="version", version=f"storeshelf {__version__}")
    args = parser.parse_args(argv)

    try:
        rows = asyncio.run(_run(args))
    except PasswordProtected as exc:
        print(f"storeshelf: {exc}", file=sys.stderr)
        return 2
    except FetchError as exc:
        print(f"storeshelf: {exc}", file=sys.stderr)
        return 1
    if not rows:
        print("storeshelf: no products found", file=sys.stderr)
        return 1
    for row in rows:
        print(json.dumps(row, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
