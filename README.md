# storeshelf

[![PyPI](https://img.shields.io/pypi/v/storeshelf)](https://pypi.org/project/storeshelf/)

Read an online store's products into one clean record: Shopify catalogues through their public JSON, and WooCommerce, BigCommerce or any page with schema.org product data through the store's sitemap. Each product comes with its variants, prices, stock, barcodes (GTIN, EAN, UPC) and star rating where the store shows them. There's also a cheap check for whether a Shopify catalogue changed since you last read it.

```bash
pip install storeshelf
storeshelf example-store.com --limit 2
```

```
{"url": "https://example-store.com/products/linen-shirt", "title": "Linen Shirt", "id": "7301", "brand": "Fieldwork", "variants": [{"sku": "LS-RED-M", "price": 49.0, "compare_at_price": 59.0, "available": true, "options": {"Colour": "Red", "Size": "M"}, ...}], "source": "shopify_json", ...}
{"url": "https://example-store.com/products/canvas-tote", "title": "Canvas Tote", ...}
```

```python
import asyncio
from storeshelf import read_catalogue, read_product

products = asyncio.run(read_catalogue('example-store.com'))
products[0].title                       # 'Linen Shirt'
products[0].variants[0].price           # 49.0
products[0].as_dict()                   # everything, JSON-ready

one = asyncio.run(read_product('https://example-shop.co.uk/product/cold-brew/'))
one.source                              # 'woocommerce'
one.rating                              # Rating(value=4.5, count=9, source='judge_me')
```

## Status

Beta. The parsers have been used in production against live stores; the package around them is new.

## What it reads

| Source | How | What you get |
| --- | --- | --- |
| Shopify catalogue | `/products.json`, 250 products a request | Every product and variant: price, compare-at price, availability, SKU, options, tags, vendor, type, images |
| Shopify product page | `/products/{handle}.json` plus the page (`--pages`) | Adds barcodes, stock counts where the theme shows them, rating, brand, breadcrumb collection |
| Shopify sitemap | `/sitemap.xml`, when `/products.json` is closed | The same as a product page, one product at a time |
| Shopify collections | `/collections.json` plus the sitemap (`--collections`) | Every collection, which ones shoppers can see, and the product ids in those |
| WooCommerce | Sitemap, then each product page | Variations from the add-to-cart form, or schema.org data |
| BigCommerce | Sitemap, then each product page | schema.org data, or the standard theme's markup |
| Any other store | Sitemap, then each product page | schema.org `Product` and `ProductGroup` data in JSON-LD |
| Ratings | Any page | schema.org, Judge.me, Stamped, Yotpo, rating meta tags |

Every product has the same fields whatever the platform, and `source` says where it came from.

## Details that matter

- **Shopify's page limit.** `/products.json` stops answering after an undocumented number of pages (often 50 to 100). storeshelf keeps what it has read and stops, rather than failing the whole read.
- **Locked stores are named.** A store behind its password page raises `PasswordProtected` instead of a confusing JSON error, so you know not to retry soon.
- **Barcodes follow the data, not the theme.** Themes hide barcodes in different scripts. storeshelf looks for the variant ids it already knows and reads the barcode beside them, so it keeps working when a store changes theme (`find_barcodes`).
- **Did the catalogue change?** Shopify answers `304 Not Modified` to a page you send its ETag back for. Keep the ETags from one read, and next time `catalogue_unchanged` asks each page with them. Only when every page is unchanged and no page was added does it say so, so you never miss a removed product. If a page came without an ETag it says "changed", and it waits half a second between requests (`delay`).

```python
from storeshelf import MemoryEtagStore, catalogue_unchanged
from storeshelf.fetch import default_client
from storeshelf.shopify import catalogue

store = MemoryEtagStore()            # or your own, kept in Redis or a database

async def refresh(domain):
    async with default_client() as client:
        if await catalogue_unchanged(domain, client, store):
            return None              # nothing changed, nothing downloaded
        etags = {}
        products = await catalogue(domain, client, etag_sink=etags)
        await store.save(domain, etags)
        return products
```

- **Prices in the usual formats.** `$1,299.00`, `1.299,00 €`, `1 299,00 €` and `£12` all read correctly, and a "was" price beside a sale price is not run together with it. Currency comes from the page or stays empty; it is never guessed.

## Bring your own client

storeshelf sends an honest User-Agent and waits half a second between requests (`--delay`). It has no proxy logic and doesn't pretend to be a browser. Every function takes a `client`: pass any `httpx.AsyncClient` (or anything with the same `get`) to set your own headers, timeouts or proxy.

```python
import httpx
from storeshelf import read_catalogue

async with httpx.AsyncClient(proxy='http://my-proxy:8080', follow_redirects=True) as client:
    products = await read_catalogue('example-store.com', client)
```

Read only what stores make public, keep the delay, and respect each site's terms.

## Also from gvdb

To find out what a store runs on first (platform, theme, apps, payments), see [storeprint](https://github.com/gvdb-dev/storeprint).

More open source from gvdb: [gvdb.dev/open-source](https://gvdb.dev/open-source/).

## Licence

Apache 2.0. See `LICENSE` and `NOTICE`.
