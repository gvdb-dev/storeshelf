"""Read an online store's products into one clean record."""

__version__ = "0.1.0"

from .models import Collection, FetchError, PasswordProtected, Product, Rating, StoreshelfError, Variant  # noqa: E402
from .api import read_catalogue, read_product  # noqa: E402
from .changes import EtagStore, MemoryEtagStore, catalogue_unchanged  # noqa: E402
from .parse.barcodes import find_barcodes  # noqa: E402
from .parse.ratings import extract_rating  # noqa: E402

__all__ = [
    "Collection", "EtagStore", "FetchError", "MemoryEtagStore", "PasswordProtected", "Product",
    "Rating", "StoreshelfError", "Variant", "__version__", "catalogue_unchanged", "extract_rating",
    "find_barcodes", "read_catalogue", "read_product",
]
