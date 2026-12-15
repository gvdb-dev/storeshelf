"""The records storeshelf returns, and its errors."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


class StoreshelfError(Exception):
    """Base class for every error storeshelf raises on purpose."""


class PasswordProtected(StoreshelfError):
    """The store shows a password page instead of its products.

    This lasts until the owner opens the store, so retrying soon will not help.
    """

    def __init__(self, domain: str):
        self.domain = domain
        super().__init__(f"{domain} is password protected, so its products are not public")


class FetchError(StoreshelfError):
    """A request failed: a network error (status None) or an HTTP error status."""

    def __init__(self, status: int | None, url: str, message: str = ""):
        self.status = status
        self.url = url
        self.message = message
        text = f"HTTP {status}" if status is not None else "network error"
        super().__init__(f"{text} fetching {url}" + (f": {message}" if message else ""))

    def __reduce__(self):
        return (self.__class__, (self.status, self.url, self.message))


@dataclass
class Variant:
    """One buyable version of a product (a size, a colour, a pack)."""

    id: str | None = None
    title: str | None = None
    sku: str | None = None
    barcode: str | None = None
    price: float | None = None
    compare_at_price: float | None = None
    currency: str | None = None
    available: bool | None = None
    inventory_qty: int | None = None
    options: dict[str, str] = field(default_factory=dict)
    url: str | None = None


@dataclass
class Rating:
    """Average rating out of 5, the number of reviews, and where it was read."""

    value: float
    count: int
    source: str


@dataclass
class Product:
    """A product read from a store, in the same shape whatever the platform."""

    url: str
    title: str
    id: str | None = None
    handle: str | None = None
    brand: str | None = None
    vendor: str | None = None
    description: str | None = None
    product_type: str | None = None
    tags: list[str] = field(default_factory=list)
    image_url: str | None = None
    gtin: str | None = None
    gender: str | None = None
    collection: str | None = None
    availability: str | None = None
    rating: Rating | None = None
    option_names: list[str] = field(default_factory=list)
    variants: list[Variant] = field(default_factory=list)
    source: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def has_price(self) -> bool:
        return any(v.price is not None and v.price > 0 for v in self.variants)

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Collection:
    """A Shopify collection, and the ids of its products when they were read."""

    id: str
    handle: str
    title: str
    description: str | None = None
    image_url: str | None = None
    sort_order: str | None = None
    products_count: int | None = None
    public: bool = False
    product_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)
