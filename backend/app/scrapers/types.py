from typing import Literal

from pydantic import BaseModel, Field

PackagingType = Literal["regular", "tester", "decant", "refill", "coffret"]


class ScraperError(Exception):
    """Base error for store connectors and parsing failures."""


class ConnectorTimeoutError(ScraperError):
    """Raised when a store request exceeds the configured timeout."""


class ConnectorBlockedError(ScraperError):
    """Raised when a store blocks automated access (HTTP 403/429 or CAPTCHA)."""


class ListingNotFoundError(ScraperError):
    """Raised when a product listing URL no longer exists (HTTP 404)."""


class ParseError(ScraperError):
    """Raised when a connector cannot extract expected data from a response."""


class ParsedPrice(BaseModel):
    price_cash_cents: int | None = None
    price_installment_cents: int | None = None
    max_installments: int | None = None


class ParsedPerfumeAttributes(BaseModel):
    concentration: str | None = None
    volume_ml: int | None = None
    packaging_type: PackagingType = "regular"
    is_clone_mention: bool = False


class RawOffer(BaseModel):
    store_slug: str
    url: str
    raw_title: str
    price_cash_cents: int | None = None
    price_installment_cents: int | None = None
    max_installments: int | None = None
    in_stock: bool = True
    external_sku: str | None = None
    image_url: str | None = None
    attributes: ParsedPerfumeAttributes = Field(default_factory=ParsedPerfumeAttributes)


class RawPriceQuote(BaseModel):
    store_slug: str
    url: str
    raw_title: str
    price_cash_cents: int | None = None
    price_installment_cents: int | None = None
    max_installments: int | None = None
    in_stock: bool = True
    external_sku: str | None = None
