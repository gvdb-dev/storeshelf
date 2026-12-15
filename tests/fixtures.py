"""Invented pages and JSON for the tests. No real store is copied here."""

import json

JSONLD_GRAPH = """<html><head>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"WebSite","name":"Example Shop"},
 {"@type":["Product"],"name":"Walnut Desk &amp; Chair","brand":{"@type":"Brand","name":"Oakline"},
  "image":["https://example-shop.de/img/desk.jpg"],"description":"<p>A solid  desk.</p>",
  "gtin13":"4000000000017",
  "aggregateRating":{"@type":"AggregateRating","ratingValue":"4.6","reviewCount":"31"},
  "offers":[{"@type":"Offer","sku":"DESK-1","price":"1.299,00","priceCurrency":"EUR",
             "priceValidUntil":"2027-12-31","availability":"https://schema.org/InStock"}]}
]}</script></head><body></body></html>"""

JSONLD_GROUP = """<script type="application/ld+json">{"@type":"ProductGroup","name":"Trail Sock",
"productGroupID":"SOCK","variesBy":["https://schema.org/size"],
"hasVariant":[
 {"@type":"Product","name":"Trail Sock S","sku":"SOCK-S","gtin":"9300000000028","size":"S",
  "offers":{"@type":"Offer","price":12.5,"priceCurrency":"GBP","availability":"InStock"}},
 {"@type":"Product","name":"Trail Sock L","sku":"SOCK-L","size":"L",
  "offers":{"@type":"Offer","price":"12.50","priceCurrency":"GBP","availability":"OutOfStock"}}
]}</script>"""

JSONLD_AGGREGATE = """<script type="application/ld+json">{"@type":"Product","name":"Gift Card",
"offers":{"@type":"AggregateOffer","lowPrice":"10","highPrice":"100"}}</script>"""

JUDGEME_HTML = '<div class="jdgm-widget jdgm-preview-badge" data-average-rating="4.80" data-number-of-reviews="125"></div>'
YOTPO_HTML = '<div class="yotpo bottomLine" data-average-score="4.2" data-number-of-reviews="1,204"></div>'
STAMPED_HTML = '<span class="stamped-badge" data-rating="3.9" data-count="12"></span>'
ARIA_HTML = '<div class="product-rating" aria-label="4.5 out of 5 stars"></div><span class="count">(88)</span>'
BAD_RATING_HTML = """<script type="application/ld+json">{"@type":"Product","name":"X",
"aggregateRating":{"ratingValue":"7","reviewCount":"3"}}</script>"""

THEME_BARCODES_HTML = """<html><body><script>
var meta = {"product":{"id":555,"title":"Red Shirt","variants":[{"id":111,"name":"Red Shirt - M","barcode":"9300000000011","public_title":"M"},{"id":112,"barcode":""}]}};
</script></body></html>"""

WOO_VARIABLE = """<html><body class="product-template-default single-product woocommerce">
<h1 class="product_title entry-title">Oakline &#8211; Cold Brew Coffee</h1>
<img class="wp-post-image" data-large_image="https://example-shop.co.uk/brew.jpg" src="x.jpg">
<form class="variations_form cart" data-product_variations='""" + json.dumps([
    {"attributes": {"attribute_pa_size": "500g", "attribute_pa_flavour": "vanilla-bean"},
     "display_price": 14.5, "display_regular_price": 18, "sku": "CB-500", "is_in_stock": True},
    {"attributes": {"attribute_pa_size": "1kg", "attribute_pa_flavour": "vanilla-bean"},
     "display_price": 24, "display_regular_price": 24, "sku": "CB-1K", "is_in_stock": False},
]) + """'></form>
<div class="jdgm-prev-badge" data-average-rating="4.5" data-number-of-reviews="9"></div>
</body></html>"""

WOO_SIMPLE = """<html><head><meta name="generator" content="WooCommerce 9.1"></head>
<body class="single-product woocommerce"><h1 class="product_title">Stoneware Mug</h1>
<p class="price"><span class="woocommerce-Price-amount"><bdi>1.299,00&nbsp;&euro;</bdi></span></p>
<form class="cart"></form></body></html>"""

WOO_ARCHIVE = """<html><body class="archive post-type-archive-product woocommerce">
<h1>Shop</h1><a class="add_to_cart_button" href="?add-to-cart=1">Add</a></body></html>"""

BIGC_HTML = """<html><head><script src="https://cdn11.bigcommerce.com/s-abc/stencil.js"></script></head><body>
<h1 class="productView-title">Canvas Tote</h1>
<div class="productView-brand"><a>Fieldwork</a></div>
<div class="productView-price"><span class="price price--withoutTax">$49.95</span></div>
<img class="productView-image--default" data-zoom-image="https://example-store.com/tote.jpg" src="t.jpg">
</body></html>"""


def shopify_product(pid, handle=None, *, variants=2, tags="summer, linen"):
    """An invented product as /products.json and /products/{handle}.json return it."""
    handle = handle or f"product-{pid}"
    return {
        "id": pid,
        "title": f"Linen Shirt {pid} &amp; Co",
        "handle": handle,
        "body_html": "<p>Soft linen.</p>",
        "vendor": "Fieldwork",
        "product_type": "Shirts",
        "tags": tags,
        "options": [{"name": "Colour"}, {"name": "Size"}],
        "images": [{"src": f"https://cdn.example-store.com/{handle}.jpg"}],
        "variants": [
            {"id": pid * 10 + i, "title": f"Red / {s}", "sku": f"LS-{pid}-{s}", "option1": "Red",
             "option2": s, "option3": None, "price": "49.00", "compare_at_price": "59.00" if i == 0 else None,
             "available": i == 0}
            for i, s in enumerate(["M", "L"][:variants])
        ],
    }


SHOPIFY_PAGE = """<html><head>
<script type="application/ld+json">{"@type":"Product","name":"Linen Shirt","brand":{"name":"Fieldwork Studio"},
"aggregateRating":{"ratingValue":"4.9","reviewCount":"14"},
"offers":{"@type":"Offer","price":"49.00","availability":"https://schema.org/InStock"}}</script>
<script type="application/ld+json">{"@type":"BreadcrumbList","itemListElement":[
 {"@type":"ListItem","position":1,"name":"Home"},{"@type":"ListItem","position":2,"name":"Shirts"},
 {"@type":"ListItem","position":3,"name":"Linen Shirt"}]}</script>
<meta property="product:gender" content="Men">
</head><body><script type="application/json" id="product-json">
{"id":7,"variants":[{"id":70,"barcode":"9300000000073","inventory_quantity":4},{"id":71,"barcode":"9300000000080"}]}
</script></body></html>"""

PASSWORD_SPLASH = """<html><body><form method="post" action="/password" id="login_form">
<input type="hidden" name="form_type" value="storefront_password"></form></body></html>"""

PASSWORD_SPLASH_DEV = """<html><body><p>This store is password protected.</p>
<form action="/password" method="post"><input type="password" name="password"></form></body></html>"""

LINKS_TO_PASSWORD = '<html><body><a href="/account/password">Reset</a></body></html>'

CHALLENGE_HTML = "<html><body>Checking your browser before you continue.</body></html>"
