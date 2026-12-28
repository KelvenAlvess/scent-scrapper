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
async def test_granado_deco_search_and_out_of_stock_fetch() -> None:
    search_html = """
    <div
      id="product-card-501"
      class="group flex flex-col w-full h-full"
      data-deco="view-product"
      data-product-sku="GRN-501"
    >
      <a href="/granado/perfume-boemia-75ml-granado">
        <span class="line-clamp-2">Perfume Granado Boemia EDP 75ml</span>
      </a>
      <div class="flex-col grow pt-4">
        <div>R$&nbsp;295,00</div>
        <p>ou 10x de R$&nbsp;29,50 sem juros</p>
      </div>
    </div>
    """
    product_html = (FIXTURES / "granado_product.html").read_text(encoding="utf-8")

    route = respx.get("https://www.granado.com.br/granado/catalogsearch/result").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.granado.com.br/granado/perfume-boemia-75ml-granado").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = GranadoConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Granado Boemia EDP 75ml")
    assert route.call_count == 1
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 29500
    assert offers[0].max_installments == 10
    assert offers[0].attributes.volume_ml == 75
    assert offers[0].attributes.concentration == "EDP"
    assert offers[0].external_sku == "GRN-501"

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 29500
    assert quote.in_stock is False
