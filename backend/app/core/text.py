import re
import unicodedata

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_search_text(*parts: str | None) -> str:
    joined = " ".join(part.strip() for part in parts if part and part.strip())
    lowered = strip_accents(joined).lower()
    return _NON_ALNUM_RE.sub(" ", lowered).strip()


def slugify(value: str) -> str:
    lowered = strip_accents(value).lower()
    return _NON_ALNUM_RE.sub("-", lowered).strip("-")
