import pytest

from app.scrapers.normalizer import (
    extract_perfume_attributes,
    parse_brl_price_to_cents,
    parse_installments,
    parse_price_text,
    score_offer_match,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("R$ 489,90", 48990),
        ("1.249,00", 124900),
        ("R$ 1.299", 129900),
        ("489.90", 48990),
        ("489,9", 48990),
        (489.9, 48990),
        (150, 15000),
        ("0,00", None),
        ("", None),
        ("indisponível", None),
        (None, None),
        (True, None),
    ],
)
def test_parse_brl_price_to_cents(raw: object, expected: int | None) -> None:
    assert parse_brl_price_to_cents(raw) == expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "expected_cash", "expected_inst", "expected_n"),
    [
        ("De R$ 599,00 por R$ 489,90 no PIX ou 10x de R$ 54,90", 48990, 54900, 10),
        ("R$ 189,90 à vista ou em até 6x de R$ 34,90 sem juros", 18990, 20940, 6),
        ("PIX: R$ 159,90", 15990, None, None),
        ("R$ 299,00", 29900, None, None),
        ("10x de R$ 65,00", 65000, 65000, 10),
        ("Produto esgotado", None, None, None),
    ],
)
def test_parse_price_text(
    text: str,
    expected_cash: int | None,
    expected_inst: int | None,
    expected_n: int | None,
) -> None:
    parsed = parse_price_text(text)
    assert parsed.price_cash_cents == expected_cash
    assert parsed.price_installment_cents == expected_inst
    assert parsed.max_installments == expected_n


def test_parse_installments_directly() -> None:
    assert parse_installments("em até 12x de R$ 49,90") == (12, 59880)
    assert parse_installments("sem parcelas") == (None, None)


@pytest.mark.parametrize(
    ("title", "conc", "vol", "pkg", "is_clone"),
    [
        ("Sauvage Dior Eau de Parfum 100 ml", "EDP", 100, "regular", False),
        ("Dior Sauvage EDT 60ml Original", "EDT", 60, "regular", False),
        ("Malbec Deo Colônia 100ml", "Deo Colônia", 100, "regular", False),
        ("Body Splash Tododia Macadâmia 200ml", "Body Splash", 200, "regular", False),
        ("Creed Aventus 100ml Tester", None, 100, "tester", False),
        ("Decant Bleu de Chanel EDP 15ml", "EDP", 15, "decant", False),
        ("Refil Essencial Oud 100ml", None, 100, "refill", False),
        ("Kit Coffret Malbec 100ml + Shower Gel", None, 100, "coffret", False),
        ("Baccarat Rouge 540 Extrait de Parfum 70ml", "Extrait", 70, "regular", False),
        ("Acqua di Giò Parfum 125ml", "Parfum", 125, "regular", False),
        ("Wild EDP 100ml - Inspirado em Sauvage", "EDP", 100, "regular", True),
        ("In The Box Envoy Eau de Parfum 100ml", "EDP", 100, "regular", True),
    ],
)
def test_extract_perfume_attributes(
    title: str,
    conc: str | None,
    vol: int | None,
    pkg: str,
    is_clone: bool,
) -> None:
    attrs = extract_perfume_attributes(title)
    assert attrs.concentration == conc
    assert attrs.volume_ml == vol
    assert attrs.packaging_type == pkg
    assert attrs.is_clone_mention is is_clone


def test_score_offer_match_protects_variant_integrity() -> None:
    exact = score_offer_match(
        "Dior Sauvage Eau de Parfum 100ml Original",
        brand_name="Dior",
        perfume_name="Sauvage",
        concentration="EDP",
        volume_ml=100,
    )
    wrong_vol = score_offer_match(
        "Dior Sauvage Eau de Parfum 60ml",
        brand_name="Dior",
        perfume_name="Sauvage",
        concentration="EDP",
        volume_ml=100,
    )
    wrong_conc = score_offer_match(
        "Dior Sauvage Eau de Toilette 100ml",
        brand_name="Dior",
        perfume_name="Sauvage",
        concentration="EDP",
        volume_ml=100,
    )
    tester = score_offer_match(
        "Dior Sauvage Eau de Parfum 100ml Tester",
        brand_name="Dior",
        perfume_name="Sauvage",
        concentration="EDP",
        volume_ml=100,
    )
    clone_for_original = score_offer_match(
        "Nuancielo Wild - Inspirado em Dior Sauvage EDP 100ml",
        brand_name="Dior",
        perfume_name="Sauvage",
        concentration="EDP",
        volume_ml=100,
        offer_store_slug="nuancielo",
    )
    clone_for_clone = score_offer_match(
        "Nuancielo Wild Eau de Parfum 100ml - Inspirado em Sauvage",
        brand_name="Nuancielo",
        perfume_name="Wild",
        concentration="EDP",
        volume_ml=100,
        offer_store_slug="nuancielo",
    )

    assert exact >= 0.85
    assert wrong_vol < 0.45
    assert wrong_conc < 0.55
    assert tester < 0.30
    assert clone_for_original < 0.25
    assert clone_for_clone >= 0.70
