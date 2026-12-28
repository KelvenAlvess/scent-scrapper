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
async def test_nuancielo_produtos_route_discount_vs_price_and_clone_matching() -> None:
    search_html = """
    <div class="product-card">
      <a href="/wild-inspirado-em-sauvage-100ml">
        <div class="product-title">Nuancielo Wild - Inspirado em Sauvage EDP 100ml</div>
        <div class="product-card-price m-final">
          <div class="final">
            <div class="discount">R$ 249,90</div>
            <div class="price">R$ 159,90</div>
          </div>
        </div>
      </a>
    </div>
    """
    product_html = (FIXTURES / "nuancielo_product.html").read_text(encoding="utf-8")

    respx.get("https://www.nuancielo.com.br/produtos").mock(
        return_value=httpx.Response(200, text=search_html)
    )
    respx.get("https://www.nuancielo.com.br/wild-inspirado-em-sauvage-100ml").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = NuancieloConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("Nuancielo Wild EDP 100ml")
    assert len(offers) == 1
    assert offers[0].price_cash_cents == 15990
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
async def test_inthebox_shopify_suggest_and_product_js_plus_html_fallback() -> None:
    suggest_json = {
        "resources": {
            "results": {
                "products": [
                    {
                        "id": 15409651515643,
                        "title": "Makathén - 100ml",
                        "handle": "makathen-100ml",
                        "url": "/products/makathen-100ml?_pos=1&_ss=e",
                        "price": "199.90",
                        "price_min": "199.90",
                        "available": True,
                        "image": "https://cdn.shopify.com/makathen.jpg",
                    }
                ]
            }
        }
    }
    product_js = {
        "id": 15409651515643,
        "title": "Makathén - 100ml",
        "price": 19990,
        "available": True,
        "url": "/products/makathen-100ml",
    }
    product_html = (FIXTURES / "inthebox_product.html").read_text(encoding="utf-8")

    suggest_route = respx.get("https://intheboxperfumes.com.br/search/suggest.json").mock(
        side_effect=[
            httpx.Response(200, json={"resources": {"results": {"products": []}}}),
            httpx.Response(200, json=suggest_json),
        ]
    )
    respx.get("https://intheboxperfumes.com.br/products/makathen-100ml.js").mock(
        return_value=httpx.Response(200, json=product_js)
    )
    respx.get("https://intheboxperfumes.com.br/item-legado/envoy-100ml/").mock(
        return_value=httpx.Response(200, text=product_html)
    )

    connector = InTheBoxConnector(http_client=ScraperHttpClient(max_retries=0))
    connector.min_request_interval = 0.0

    offers = await connector.search("In The Box Makathén EDP 100ml")
    assert suggest_route.call_count == 2
    assert len(offers) == 1
    assert offers[0].url == "https://intheboxperfumes.com.br/products/makathen-100ml"
    assert offers[0].price_cash_cents == 19990
    assert offers[0].external_sku == "15409651515643"
    assert offers[0].attributes.volume_ml == 100

    quote = await connector.fetch_listing(offers[0].url)
    assert quote.price_cash_cents == 19990
    assert quote.in_stock is True
    assert quote.external_sku == "15409651515643"

    fallback_quote = await connector.fetch_listing(
        "https://intheboxperfumes.com.br/item-legado/envoy-100ml/"
    )
    assert fallback_quote.price_cash_cents == 16990
    assert fallback_quote.in_stock is True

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
        registry.resolve_slug_for_url("https://www.intheboxperfumes.com.br/products/makathen-100ml")
        == "inthebox"
    )
