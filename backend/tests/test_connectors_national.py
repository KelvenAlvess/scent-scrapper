import json
from pathlib import Path

import httpx
import respx

from app.scrapers.http import ScraperHttpClient
from app.scrapers.stores.boticario import BoticarioConnector
from app.scrapers.stores.granado import GranadoConnector
from app.scrapers.stores.natura import NaturaConnector

FIXTURES = Path(__file__).parent / "fixtures"


@respx.mock
async def test_natura_search_and_fetch() -> None:
    search_html = (FIXTURES / "natura_search.html").read_text(encoding="utf-8")
    product_html = (FIXTURES / "natura_product.html").read_text(encoding="utf-8")

    respx.get("https://www.natura.com.br/s/produtos").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.natura.com.br/p/essencial-oud-masculino-100ml/81234").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = NaturaConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Essencial Oud")
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 19990
    assert offers[0].max_installments == 6
    assert offers[0].external_sku == "NAT-81234"
    assert offers[0].attributes.volume_ml == 100

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 18990
    assert quote.max_installments == 6
    assert quote.in_stock is True
    assert quote.external_sku == "NAT-81234"


@respx.mock
async def test_boticario_vtex_search_and_fetch() -> None:
    search_json = json.loads((FIXTURES / "boticario_search.json").read_text(encoding="utf-8"))
    product_html = (FIXTURES / "boticario_product.html").read_text(encoding="utf-8")

    respx.get("https://www.boticario.com.br/api/catalog_system/pub/products/search").mock(
        return_value=httpx.Response(200, json=search_json)
    )
    respx.get("https://www.boticario.com.br/malbec-desodorante-colonia-100ml/").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = BoticarioConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Malbec")
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 18990
    assert offers[0].max_installments == 10
    assert offers[0].price_installment_cents == 20990
    assert offers[0].in_stock is True
    assert offers[0].external_sku == "B75309"

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 17990
    assert quote.in_stock is True


@respx.mock
async def test_granado_search_and_out_of_stock_fetch() -> None:
    search_html = (FIXTURES / "granado_search.html").read_text(encoding="utf-8")
    product_html = (FIXTURES / "granado_product.html").read_text(encoding="utf-8")

    respx.get("https://www.granado.com.br/catalogsearch/result/").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.granado.com.br/boemia-edp-75ml").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = GranadoConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Boemia")
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 29500
    assert offers[0].attributes.volume_ml == 75
    assert offers[0].attributes.concentration == "EDP"
    assert offers[0].external_sku == "GRN-501"

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 29500
    assert quote.in_stock is False
