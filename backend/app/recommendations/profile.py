from collections.abc import Sequence

import numpy as np

from app.core.text import normalize_search_text
from app.models.catalog import Perfume


def _entry_weight(status: str, rating: int | None) -> float:
    if status == "disliked":
        if rating is not None and rating <= 1:
            return -1.0
        return -0.75
    if status == "owned":
        if rating is None:
            return 1.0
        if rating <= 2:
            return -0.4
        return {3: 0.4, 4: 0.9, 5: 1.3}.get(rating, 1.0)
    if status == "wishlist":
        return 1.1
    if status == "tested":
        if rating is None:
            return 0.3
        return {1: -0.9, 2: -0.5, 3: 0.1, 4: 0.65, 5: 1.1}.get(rating, 0.3)
    return 0.0


def compute_user_profile_vector(
    entries: Sequence[tuple[list[float], str, int | None]],
) -> list[float] | None:
    if not entries:
        return None

    acc: np.ndarray | None = None
    for embedding, status, rating in entries:
        weight = _entry_weight(status, rating)
        if weight == 0.0:
            continue
        vec = np.asarray(embedding, dtype=np.float32)
        acc = weight * vec if acc is None else acc + (weight * vec)

    if acc is None:
        return None
    norm = float(np.linalg.norm(acc))
    if norm <= 1e-12:
        return None
    return (acc / norm).astype(np.float32).tolist()


def compute_price_opportunity_score(
    *,
    current_price_cents: int | None,
    avg_90d_cents: int | None,
    is_all_time_low: bool,
) -> float:
    if current_price_cents is None:
        return 0.0
    if is_all_time_low:
        return 1.0
    if avg_90d_cents is None or avg_90d_cents <= 0:
        return 0.25

    discount_ratio = (avg_90d_cents - current_price_cents) / avg_90d_cents
    # discount_ratio == 0.25 -> ~0.90; == 0.0 -> 0.35; <= -0.25 -> 0.0
    if discount_ratio >= 0:
        return round(min(0.90, 0.35 + (discount_ratio / 0.25) * 0.55), 4)
    return round(max(0.0, 0.35 + (discount_ratio / 0.25) * 0.35), 4)


def compute_composite_score(
    *,
    olfactory_similarity: float,
    price_opportunity: float,
    preferred_note_matches: int,
    avoided_note_matches: int,
    preferred_weight: float = 1.0,
    avoided_weight: float = 1.0,
) -> float:
    pref_bonus = min(0.10, 0.05 * preferred_note_matches * preferred_weight)
    avoid_penalty = min(0.60, 0.30 * avoided_note_matches * avoided_weight)
    raw = (0.65 * olfactory_similarity) + (0.25 * price_opportunity) + pref_bonus - avoid_penalty
    return round(max(0.0, min(1.0, raw)), 4)


def extract_perfume_note_tokens(perfume: Perfume) -> dict[str, str]:
    """Return mapping of normalized_note -> original display name across all pyramid layers."""
    tokens: dict[str, str] = {}
    notes = perfume.notes or {}
    for layer in ("top", "heart", "base"):
        for raw in notes.get(layer, []):
            norm = normalize_search_text(str(raw))
            if norm and norm not in tokens:
                tokens[norm] = str(raw).strip()
    for accord in perfume.accords or []:
        norm = normalize_search_text(str(accord))
        if norm and norm not in tokens:
            tokens[norm] = str(accord).strip()
    return tokens


def build_recommendation_reasons(
    *,
    similarity_score: float,
    shared_notes: list[str],
    is_all_time_low: bool,
    delta_vs_avg_90d_pct: float | None,
    is_clone_alternative: bool = False,
    avoided_matches: list[str] | None = None,
) -> list[str]:
    reasons: list[str] = [f"{round(similarity_score * 100)}% de afinidade olfativa"]
    if is_clone_alternative:
        reasons.append("Alternativa contratipo inspirada neste perfume")
    if shared_notes:
        sample = ", ".join(shared_notes[:3])
        reasons.append(f"Compartilha notas: {sample}")
    if is_all_time_low:
        reasons.append("Menor preço histórico registrado")
    elif delta_vs_avg_90d_pct is not None and delta_vs_avg_90d_pct <= -5.0:
        reasons.append(f"{abs(round(delta_vs_avg_90d_pct))}% abaixo da média dos últimos 90 dias")
    if avoided_matches:
        reasons.append(f"Contém nota evitada: {', '.join(avoided_matches[:2])}")
    return reasons
