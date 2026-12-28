import json
from pathlib import Path

import httpx
import pytest
import respx

from app.scrapers.http import ScraperHttpClient
from app.scrapers.stores.amazon import AmazonBrazilConnector
from app.scrapers.stores.mercadolivre import MercadoLivreConnector
from app.scrapers.types import ConnectorBlockedError

FIXTURES = Path(__file__).parent / "fixtures"


@respx.mock
async def test_mercadolivre_search_and_fetch_listing() -> None:
    search_json = json.loads((FIXTURES / "mercadolivre_search.json").read_text(encoding="utf-8"))
    item_json = json.loads((FIXTURES / "mercadolivre_item.json").read_text(encoding="utf-8"))

    respx.get("https://api.mercadolibre.com/sites/MLB/search").mock(
        return_value=httpx.Response(200, json=search_json)
    )
    respx.get("https://api.mercadolibre.com/items/MLB1234567890").mock(
        return_value=httpx.Response(200, json=item_json)
    )

    connector = MercadoLivreConnector(http_client=ScraperHttpClient(max_retries=0))
    offers = await connector.search("Dior Sauvage EDP 100ml", limit=5)

    assert len(offers) == 2
    assert offers[0].price_cash_cents == 62990
    assert offers[0].max_installments == 10
    assert offers[0].price_installment_cents == 67990
    assert offers[0].in_stock is True
    assert offers[0].attributes.concentration == "EDP"
    assert offers[0].attributes.volume_ml == 100
    assert offers[1].in_stock is False

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 61990
    assert quote.in_stock is True
    assert quote.external_sku == "MLB1234567890"


@respx.mock
async def test_amazon_search_fetch_and_captcha_handling() -> None:
    search_html = (FIXTURES / "amazon_search.html").read_text(encoding="utf-8")
    product_html = (FIXTURES / "amazon_product.html").read_text(encoding="utf-8")
    captcha_html = (FIXTURES / "amazon_captcha.html").read_text(encoding="utf-8")

    respx.get("https://www.amazon.com.br/s").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.amazon.com.br/dp/B07X8Z1234").mock(
        return_value=httpx.Response(200, text=product_html)
    )
    respx.get("https://www.amazon.com.br/dp/B00CAPTCHA").mock(
        return_value=httpx.Response(200, text=captcha_html)
    )

    connector = AmazonBrazilConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Dior Sauvage")
    assert len(offers) == 2
    assert offers[0].external_sku == "B07X8Z1234"
    assert offers[0].price_cash_cents == 64990
    assert offers[0].url == "https://www.amazon.com.br/dp/B07X8Z1234"

    quote = await connector.fetch_listing(
        "https://www.amazon.com.br/Dior-Sauvage/dp/B07X8Z1234/ref=abc"
    )
    assert quote.price_cash_cents == 63990
    assert quote.max_installments == 10
    assert quote.price_installment_cents == 63990
    assert quote.in_stock is True

    with pytest.raises(ConnectorBlockedError):
        await connector.fetch_listing("https://www.amazon.com.br/dp/B00CAPTCHA")


@respx.mock
async def test_mercadolivre_403_without_token_explains_oauth_requirement() -> None:
    respx.get("https://api.mercadolibre.com/sites/MLB/search").mock(
        return_value=httpx.Response(403, json={"message": "forbidden"})
    )

    connector = MercadoLivreConnector(http_client=ScraperHttpClient(max_retries=0))
    connector._access_token = ""

    with pytest.raises(ConnectorBlockedError, match="MERCADOLIVRE_ACCESS_TOKEN"):
        await connector.search("Dior Sauvage EDP")
