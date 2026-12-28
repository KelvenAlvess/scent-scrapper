import re
from decimal import Decimal, InvalidOperation

from rapidfuzz import fuzz

from app.core.text import normalize_search_text
from app.scrapers.types import PackagingType, ParsedPerfumeAttributes, ParsedPrice

CLONE_HOUSES = frozenset(
    {
        "nuancielo",
        "in the box",
        "inthebox",
        "thera",
        "thera cosmeticos",
        "par fun",
        "sacratu",
        "azha",
        "ja essence",
        "maison viegas",
        "primacial",
    }
)

CLONE_STORE_SLUGS = frozenset({"nuancielo", "inthebox"})

_CONCENTRATION_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bextrait(?:\s+de\s+parfum)?\b", re.IGNORECASE), "Extrait"),
    (re.compile(r"\beau\s+de\s+parfum\b|\bedp\b", re.IGNORECASE), "EDP"),
    (re.compile(r"\beau\s+de\s+toilette\b|\bedt\b", re.IGNORECASE), "EDT"),
    (re.compile(r"\beau\s+de\s+cologne\b|\bedc\b", re.IGNORECASE), "EDC"),
    (re.compile(r"\b(?:deo\s+)?col[oô]nia\b", re.IGNORECASE), "Deo Colônia"),
    (re.compile(r"\bbody\s*splash\b", re.IGNORECASE), "Body Splash"),
    (re.compile(r"\bparfum\b", re.IGNORECASE), "Parfum"),
]

_VOLUME_RE = re.compile(r"\b(\d{2,4})\s*ml\b", re.IGNORECASE)

_PACKAGING_RULES: list[tuple[re.Pattern[str], PackagingType]] = [
    (re.compile(r"\b(?:decant|fracionad[oa]|amostra|flaconete)\b", re.IGNORECASE), "decant"),
    (re.compile(r"\b(?:tester|provador)\b", re.IGNORECASE), "tester"),
    (re.compile(r"\b(?:refil|refill|recarga)\b", re.IGNORECASE), "refill"),
    (re.compile(r"\b(?:kit|coffret|conjunto|gift\s*set)\b", re.IGNORECASE), "coffret"),
]

_CLONE_PHRASE_RE = re.compile(
    r"\b(?:"
    r"inspirad[oa]\s+(?:em|no|na)|"
    r"contratipo|"
    r"similar\s+(?:ao|a)|"
    r"refer[eê]ncia\s+olfativa|"
    r"ref\.?\s*olfativa|"
    r"dupe|"
    r"nuancielo|"
    r"in\s+the\s+box|"
    r"thera\s+cosm[eé]ticos|"
    r"par\s+fun|"
    r"sacratu"
    r")\b",
    re.IGNORECASE,
)

_STRIKETHROUGH_RE = re.compile(
    r"\bde\s*:?\s*r\$\s*\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?",
    re.IGNORECASE,
)
_INSTALLMENT_RE = re.compile(
    r"(?:(?:em\s+at[eé]|at[eé])\s+)?(\d{1,2})\s*x\s*(?:de\s*)?r\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)",
    re.IGNORECASE,
)
_PIX_PRICE_RE = re.compile(
    r"r\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    r"\s*(?:no\s+pix|[àa]\s+vista|com\s+desconto\s+no\s+pix|via\s+pix)",
    re.IGNORECASE,
)
_PIX_PREFIX_RE = re.compile(
    r"(?:pix|[àa]\s+vista)\s*:?\s*r\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)",
    re.IGNORECASE,
)
_ANY_BRL_RE = re.compile(
    r"r\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)",
    re.IGNORECASE,
)
_MONEY_CLEAN_RE = re.compile(r"[^\d.,-]")


def parse_brl_price_to_cents(raw: str | int | float | Decimal | None) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw * 100 if raw > 0 else None
    if isinstance(raw, (float, Decimal)):
        try:
            dec = Decimal(str(raw))
        except InvalidOperation:
            return None
        if dec <= 0:
            return None
        return int((dec * 100).quantize(Decimal("1")))

    cleaned = _MONEY_CLEAN_RE.sub("", str(raw).strip())
    if not cleaned:
        return None

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            normalized = cleaned.replace(".", "").replace(",", ".")
        else:
            normalized = cleaned.replace(",", "")
    elif "," in cleaned:
        normalized = cleaned.replace(",", ".")
    elif "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            normalized = cleaned.replace(".", "")
        else:
            normalized = cleaned
    else:
        normalized = cleaned

    try:
        dec = Decimal(normalized)
    except InvalidOperation:
        return None
    if dec <= 0:
        return None
    return int((dec * 100).quantize(Decimal("1")))


def parse_installments(text: str) -> tuple[int | None, int | None]:
    if not text:
        return None, None
    match = _INSTALLMENT_RE.search(text)
    if not match:
        return None, None
    count = int(match.group(1))
    each_cents = parse_brl_price_to_cents(match.group(2))
    if count <= 0 or each_cents is None:
        return None, None
    return count, count * each_cents


def parse_price_text(text: str) -> ParsedPrice:
    if not text or not text.strip():
        return ParsedPrice()

    max_installments, total_installment_cents = parse_installments(text)
    without_installments = _INSTALLMENT_RE.sub(" ", text)
    working = _STRIKETHROUGH_RE.sub(" ", without_installments)

    price_cash_cents: int | None = None
    pix_match = _PIX_PRICE_RE.search(working) or _PIX_PREFIX_RE.search(working)
    if pix_match:
        price_cash_cents = parse_brl_price_to_cents(pix_match.group(1))

    if price_cash_cents is None:
        any_match = _ANY_BRL_RE.search(working)
        if any_match:
            price_cash_cents = parse_brl_price_to_cents(any_match.group(1))
        elif total_installment_cents is not None:
            price_cash_cents = total_installment_cents

    return ParsedPrice(
        price_cash_cents=price_cash_cents,
        price_installment_cents=total_installment_cents,
        max_installments=max_installments,
    )


def extract_perfume_attributes(title: str) -> ParsedPerfumeAttributes:
    if not title:
        return ParsedPerfumeAttributes()

    concentration: str | None = None
    for pattern, canonical in _CONCENTRATION_RULES:
        if pattern.search(title):
            concentration = canonical
            break

    volume_ml: int | None = None
    vol_match = _VOLUME_RE.search(title)
    if vol_match:
        candidate = int(vol_match.group(1))
        if 5 <= candidate <= 1000:
            volume_ml = candidate

    packaging_type: PackagingType = "regular"
    for pattern, pkg in _PACKAGING_RULES:
        if pattern.search(title):
            packaging_type = pkg
            break

    is_clone_mention = bool(_CLONE_PHRASE_RE.search(title))

    return ParsedPerfumeAttributes(
        concentration=concentration,
        volume_ml=volume_ml,
        packaging_type=packaging_type,
        is_clone_mention=is_clone_mention,
    )


def _normalize_concentration(value: str | None) -> str | None:
    if not value:
        return None
    attrs = extract_perfume_attributes(value)
    return attrs.concentration or value.strip()


def score_offer_match(
    raw_title: str,
    *,
    brand_name: str,
    perfume_name: str,
    concentration: str | None = None,
    volume_ml: int | None = None,
    packaging_type: PackagingType = "regular",
    offer_store_slug: str | None = None,
) -> float:
    norm_offer = normalize_search_text(raw_title)
    norm_brand_text = normalize_search_text(brand_name)
    norm_perfume_text = normalize_search_text(perfume_name)
    if norm_brand_text and norm_perfume_text.startswith(norm_brand_text):
        norm_target = norm_perfume_text
    else:
        norm_target = normalize_search_text(brand_name, perfume_name)
    if not norm_offer or not norm_target:
        return 0.0

    set_score = fuzz.token_set_ratio(norm_target, norm_offer) / 100.0
    sort_score = fuzz.token_sort_ratio(norm_target, norm_offer) / 100.0
    score = (0.65 * set_score) + (0.35 * sort_score)

    offer_attrs = extract_perfume_attributes(raw_title)

    # Reward exact attribute matches first, then apply hard mismatch penalties.
    if volume_ml is not None and offer_attrs.volume_ml == volume_ml:
        score = min(1.0, score + 0.08)

    target_conc = _normalize_concentration(concentration)
    if (
        target_conc
        and offer_attrs.concentration
        and offer_attrs.concentration.lower() == target_conc.lower()
    ):
        score = min(1.0, score + 0.05)

    # Protect against mixing regular bottles with testers, decants, refills, or coffrets.
    if offer_attrs.packaging_type != packaging_type:
        score *= 0.25

    # Protect against mixing volumes (e.g. 50ml vs 100ml).
    if (
        volume_ml is not None
        and offer_attrs.volume_ml is not None
        and offer_attrs.volume_ml != volume_ml
    ):
        score *= 0.35

    # Protect against mixing concentrations (e.g. EDT vs EDP).
    if (
        target_conc
        and offer_attrs.concentration
        and offer_attrs.concentration.lower() != target_conc.lower()
    ):
        score *= 0.45

    # Protect designer/niche targets from matching inspired-by clones.
    norm_brand = normalize_search_text(brand_name)
    target_is_clone_house = norm_brand in CLONE_HOUSES
    offer_from_clone_store = (offer_store_slug or "").lower() in CLONE_STORE_SLUGS
    if not target_is_clone_house and (offer_attrs.is_clone_mention or offer_from_clone_store):
        score *= 0.15

    return round(max(0.0, min(1.0, score)), 4)
