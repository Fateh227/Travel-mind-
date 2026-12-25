"""Deterministic ranking for structured attraction records.

Only fields supplied by the attraction catalogue participate in a score.
Missing cost, interest, or crowd data is omitted from that item's denominator
instead of being guessed.
"""

from collections.abc import Iterable, Mapping
from typing import Any


def _terms(value: Any) -> set[str]:
    if isinstance(value, str):
        return {word.strip(".,;:!?()[]{}").lower() for word in value.split() if word.strip(".,;:!?()[]{}")}
    if isinstance(value, Iterable) and not isinstance(value, Mapping):
        return {str(item).strip().lower() for item in value if str(item).strip()}
    return set()


def _as_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _normalized(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def _matches_label(record_id: str, name: str, names: set[str]) -> bool:
    normalized_id = _normalized(record_id)
    normalized_name = _normalized(name)
    return any(
        label == normalized_id
        or label == normalized_name
        or (len(label) >= 3 and label in normalized_name)
        for label in names
    )


def rank_attractions(
    attractions: list[dict[str, Any]],
    preferences: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Rank supplied attraction records against preferences using known data.

    Supported preference keys: interests, must_visit, excluded, budget,
    strict_budget, crowd_preference (quiet/avoid or lively/any), and
    pace_preference (relaxed/moderate/fast).
    Interest overlap is Jaccard-normalized. Cost and crowd fit are normalized
    to [0, 1]. A must-visit match receives full score; exclusions are removed.
    """
    preferences = preferences or {}
    requested_interests = _terms(preferences.get("interests"))
    must_visit = _terms(preferences.get("must_visit"))
    excluded = _terms(preferences.get("excluded"))
    excluded_interests = _terms(preferences.get("excluded_interests"))
    budget = _as_number(preferences.get("budget"))
    strict_budget = bool(preferences.get("strict_budget"))
    crowd_preference = str(preferences.get("crowd_preference") or "").lower()

    weights = {
        "interest": 0.45 if requested_interests else 0.0,
        "cost": 0.30 if budget is not None or strict_budget else 0.0,
        "must_visit": 0.15 if must_visit else 0.0,
        "crowd": 0.10 if crowd_preference else 0.0,
        "pace": 0.10 if preferences.get("pace_preference") else 0.0,
    }
    active_weight_sum = sum(weights.values())
    if active_weight_sum:
        weights = {key: value / active_weight_sum for key, value in weights.items()}

    ranked: list[dict[str, Any]] = []
    for index, attraction in enumerate(attractions):
        name = str(attraction.get("name") or attraction.get("title") or "").strip()
        attraction_id = str(attraction.get("id") or name)
        name_terms = _terms(name)
        if _matches_label(attraction_id, name, excluded):
            continue

        categories = _terms(attraction.get("interests") or attraction.get("categories"))
        if excluded_interests and categories & excluded_interests:
            continue

        crowd_level = _as_number(attraction.get("crowd_level"))
        if crowd_preference in {"quiet", "avoid", "avoid_crowds"} and crowd_level is not None and crowd_level >= 4:
            continue

        components: dict[str, float] = {}

        if requested_interests and categories:
            union = requested_interests | categories
            components["interest"] = len(requested_interests & categories) / len(union) if union else 0.0

        estimated_cost = _as_number(
            attraction.get("estimated_cost")
            if attraction.get("estimated_cost") is not None
            else attraction.get("estimated_cost_per_person")
        )
        if budget is not None and estimated_cost is not None:
            components["cost"] = max(0.0, 1.0 - estimated_cost / max(budget, 1.0))
        elif strict_budget and estimated_cost == 0:
            components["cost"] = 1.0

        if must_visit:
            must_match = _matches_label(attraction_id, name, must_visit) or bool(name_terms & must_visit)
            components["must_visit"] = 1.0 if must_match else 0.0

        crowd_level = _as_number(attraction.get("crowd_level"))
        if crowd_preference in {"quiet", "avoid", "avoid_crowds"} and crowd_level is not None:
            components["crowd"] = max(0.0, min(1.0, (5.0 - crowd_level) / 4.0))
        elif crowd_preference in {"lively", "any"} and crowd_level is not None:
            components["crowd"] = max(0.0, min(1.0, (crowd_level - 1.0) / 4.0))

        requested_pace = str(preferences.get("pace_preference") or "").lower()
        attraction_pace = str(attraction.get("pace_level") or "").lower()
        pace_values = {"relaxed": 0, "moderate": 1, "fast": 2}
        if requested_pace in pace_values and attraction_pace in pace_values:
            components["pace"] = 1.0 - abs(
                pace_values[requested_pace] - pace_values[attraction_pace]
            ) / 2.0

        applicable_weights = {key: weights[key] for key in components if weights[key] > 0}
        denominator = sum(applicable_weights.values())
        score = (
            sum(components[key] * applicable_weights[key] for key in components) / denominator
            if denominator
            else 0.0
        )
        if components.get("must_visit") == 1.0:
            score = 1.0
        ranked.append(
            {
                **attraction,
                "score": round(score, 6),
                "score_components": {key: round(value, 6) for key, value in components.items()},
                "_catalog_order": index,
            }
        )

    ranked.sort(key=lambda item: (-item["score"], item["_catalog_order"]))
    for item in ranked:
        item.pop("_catalog_order", None)

    return {
        "attractions": ranked,
        "weights": weights,
        "data_policy": "Only provided structured fields are scored; missing attributes are not inferred.",
    }


def score_plan(plan: dict | None = None) -> dict:
    """Retain the plan-level summary API without claiming attraction ranking."""
    if not plan:
        return {
            "score": 0.0,
            "summary": "No trip plan submitted yet.",
            "plan": None,
        }
    return {
        "score": None,
        "summary": "Plan-level quality is not scored; use rank_attractions with structured attraction data.",
        "plan": plan,
    }
