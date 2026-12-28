from pathlib import Path

import httpx
import respx

from app.scrapers.http import ScraperHttpClient
from app.scrapers.normalizer import score_offer_match
from app.scrapers.registry import build_default_registry
from app.scrapers.stores.inthebox import InTheBoxConnector
from app.scrapers.stores.nuancielo import NuancieloConnector

FIXTURES = Path(__file__).parent / "fixtures"


@respx.mock
async def test_nuancielo_pix_vs_installments_and_clone_matching() -> None:
    search_html = (FIXTURES / "nuancielo_search.html").read_text(encoding="utf-8")
    product_html = (FIXTURES / "nuancielo_product.html").read_text(encoding="utf-8")

    respx.get("https://www.nuancielo.com.br/busca").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.nuancielo.com.br/wild-inspirado-em-sauvage-100ml").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = NuancieloConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Wild")
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 15990
    assert offers[0].max_installments == 3
    assert offers[0].price_installment_cents == 17490
    assert offers[0].attributes.is_clone_mention is True

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 15990
    assert quote.max_installments == 3
    assert quote.in_stock is True

    score_as_original = score_offer_match(
        offers[0].raw_title,
        brand_name="Dior",
        perfume_name="Sauvage",
        concentration="EDP",
        volume_ml=100,
        offer_store_slug="nuancielo",
    )
    score_as_clone = score_offer_match(
        offers[0].raw_title,
        brand_name="Nuancielo",
        perfume_name="Wild",
        concentration="EDP",
        volume_ml=100,
        offer_store_slug="nuancielo",
    )
    assert score_as_original < 0.25
    assert score_as_clone >= 0.70


@respx.mock
async def test_inthebox_pix_vs_installments_and_default_registry() -> None:
    search_html = (FIXTURES / "inthebox_search.html").read_text(encoding="utf-8")
    product_html = (FIXTURES / "inthebox_product.html").read_text(encoding="utf-8")

    respx.get("https://www.intheboxperfumes.com.br/search/").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.intheboxperfumes.com.br/produtos/envoy-100ml/").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = InTheBoxConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Envoy")
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 16990
    assert offers[0].max_installments == 6
    assert offers[0].price_installment_cents == 18990
    assert offers[0].attributes.volume_ml == 100

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 16990
    assert quote.in_stock is True

    registry = build_default_registry()
    assert set(registry.list_slugs()) == {
        "amazon-br",
        "granado",
        "inthebox",
        "mercadolivre",
        "natura",
        "nuancielo",
        "oboticario",
    }
    assert (
        registry.resolve_slug_for_url("https://www.intheboxperfumes.com.br/produtos/envoy-100ml/")
        == "inthebox"
    )
