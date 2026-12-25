from datetime import timedelta
from math import atan2, cos, radians, sin, sqrt
from typing import Any

from fastapi import HTTPException

from app.schemas.trip import TripRequest
from app.services.attractions import get_attractions, resolve_destination_key
from app.services.scoring import rank_attractions

PACE_ACTIVITY_LIMIT = {"relaxed": 1, "moderate": 2, "fast": 3}
SIGHTSEEING_DEFAULT_MINUTES = 360
INTEREST_TERMS = {
    "heritage": {"heritage", "history", "historical", "fort", "palace", "temple"},
    "museum": {"museum", "museums", "gallery", "art"},
    "food": {"food", "restaurant", "restaurants", "streetfood", "cuisine"},
    "cafes": {"cafe", "cafes", "coffee"},
    "shopping": {"shopping", "market", "markets", "crafts"},
    "nature": {"nature", "outdoors", "outdoor", "garden", "park"},
    "adventure": {"adventure", "hiking", "trek", "trekking", "sport"},
    "beach": {"beach", "coast", "coastal"},
    "culture": {"culture", "cultural", "architecture", "religious"},
    "relax": {"relax", "relaxed", "quiet", "slow"},
    "photography": {"photography", "photo", "photos"},
}


def _extract_interests(preferences: str) -> list[str]:
    words = set("".join(char.lower() if char.isalnum() else " " for char in preferences).split())
    joined = " ".join(preferences.lower().split())
    return [
        category
        for category, terms in INTEREST_TERMS.items()
        if words & terms or any(term in joined for term in terms if " " in term)
    ]


def _extract_excluded_interests(preferences: str) -> list[str]:
    lowered = preferences.lower()
    excluded = set()
    negative_markers = ("avoid ", "no ", "without ", "exclude ")
    for category, terms in INTEREST_TERMS.items():
        if any(marker + term in lowered for marker in negative_markers for term in terms):
            excluded.add(category)
    return sorted(excluded)


def _name_matches(candidate: str, names: list[str]) -> bool:
    normalized_candidate = " ".join(candidate.lower().split())
    return any(
        normalized_name == normalized_candidate
        or len(normalized_name) >= 3 and normalized_name in normalized_candidate
        for name in names
        if (normalized_name := " ".join(str(name).lower().split()))
    )


def _selection_reasons(
    attraction: dict[str, Any],
    preferences: dict[str, Any],
    score_components: dict[str, float],
) -> list[str]:
    reasons = []
    tags = set(attraction.get("interests") or [])
    matching_interests = sorted(tags & set(preferences["interests"]))
    if matching_interests and score_components.get("interest", 0) > 0:
        reasons.append(f"Matches your interests: {', '.join(matching_interests)}.")
    if _name_matches(attraction["name"], preferences["must_visit"]):
        reasons.append("Included because you marked it as a must-visit.")
    if score_components.get("pace", 0) > 0:
        reasons.append(f"Fits your {preferences['pace_preference']} pace preference.")
    if score_components.get("cost", 0) > 0:
        reasons.append("Has a known estimated entry cost that fits the cost preference.")
    if not reasons:
        reasons.append("Ranked among the available catalogue options; no stronger supplied preference match was available.")
    return reasons


def _trip_preferences(trip: TripRequest, available_activity_budget: float | None) -> dict[str, Any]:
    preferences_text = (trip.travelPreferences or "").strip()
    pace = trip.travelPace
    lowered = preferences_text.lower()
    if "relaxed pace" in lowered or "slow pace" in lowered:
        pace = "relaxed"
    elif "fast pace" in lowered or "packed pace" in lowered:
        pace = "fast"

    crowd_preference = None
    if any(term in lowered for term in ("avoid crowds", "quiet places", "less crowded")):
        crowd_preference = "quiet"
    elif "lively" in lowered:
        crowd_preference = "lively"

    excluded_interests = _extract_excluded_interests(preferences_text)
    interests = [
        interest for interest in _extract_interests(preferences_text)
        if interest not in excluded_interests
    ]
    return {
        "interests": interests,
        "must_visit": list(trip.mustVisitAttractions),
        "excluded": list(trip.excludedAttractions),
        "excluded_interests": _extract_excluded_interests(preferences_text),
        "budget": (
            available_activity_budget / trip.travellers
            if available_activity_budget is not None
            else None
        ),
        "strict_budget": trip.budget is not None,
        "crowd_preference": crowd_preference,
        "pace_preference": pace,
    }


def _activity_budget_limit(
    trip: TripRequest,
    days: int,
    *,
    non_activity_cost: float,
) -> float:
    default_allowance = 700 * trip.travellers * days
    if trip.budget is None:
        return float(default_allowance)
    return max(0.0, trip.budget / 1.1 - non_activity_cost)


def _is_must_visit(attraction: dict[str, Any], must_visits: list[str]) -> bool:
    if not must_visits:
        return False
    return _name_matches(attraction.get("name", ""), must_visits) or str(attraction.get("id", "")) in {
        str(item).strip().lower() for item in must_visits
    }


def _coordinate_distance_km(first: list[float], second: list[float]) -> float:
    latitude_a, longitude_a = map(radians, first)
    latitude_b, longitude_b = map(radians, second)
    delta_latitude = latitude_b - latitude_a
    delta_longitude = longitude_b - longitude_a
    value = sin(delta_latitude / 2) ** 2 + cos(latitude_a) * cos(latitude_b) * sin(delta_longitude / 2) ** 2
    return 6371.0088 * 2 * atan2(sqrt(value), sqrt(max(0.0, 1 - value)))


def _order_day_by_proximity(attractions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Put coordinate-backed stops in a short deterministic nearest-neighbour sequence."""
    located = [
        item for item in attractions
        if isinstance(item.get("coordinates"), (list, tuple)) and len(item["coordinates"]) == 2
    ]
    unlocated = [item for item in attractions if item not in located]
    if len(located) < 2:
        return attractions

    first = min(located, key=lambda item: (-float(item.get("score") or 0), str(item.get("name") or "")))
    ordered = [first]
    remaining = [item for item in located if item is not first]
    while remaining:
        previous = ordered[-1]
        next_stop = min(
            remaining,
            key=lambda item: (
                _coordinate_distance_km(previous["coordinates"], item["coordinates"]),
                str(item.get("name") or ""),
            ),
        )
        ordered.append(next_stop)
        remaining.remove(next_stop)
    return ordered + unlocated


def _assign_days(
    ranked: list[dict[str, Any]],
    trip: TripRequest,
    total_days: int,
    activity_budget_limit: float,
) -> tuple[list[list[dict[str, Any]]], list[str]]:
    day_plans: list[list[dict[str, Any]]] = [[] for _ in range(total_days)]
    day_minutes = [0 for _ in range(total_days)]
    day_unknown_duration = [False for _ in range(total_days)]
    max_activities = PACE_ACTIVITY_LIMIT[trip.travelPace]
    estimated_cost_total = 0.0
    omissions: list[str] = []
    preferences = _trip_preferences(trip, activity_budget_limit)
    preferred_days = {
        " ".join(assignment.attractionName.lower().split()): assignment.day
        for assignment in trip.preferredAttractionDays
    }

    must_ranked = [
        attraction for attraction in ranked
        if _is_must_visit(attraction, trip.mustVisitAttractions)
    ]
    regular_ranked = [
        attraction for attraction in ranked
        if not _is_must_visit(attraction, trip.mustVisitAttractions)
    ]

    for attraction in must_ranked + regular_ranked:
        cost = attraction.get("estimated_cost_per_person")
        duration = attraction.get("estimated_duration_minutes")
        cost_total = float(cost) * trip.travellers if cost is not None else 0.0
        if cost is not None and estimated_cost_total + cost_total > activity_budget_limit:
            omissions.append(
                f"{attraction['name']} was not selected because its known group cost exceeds the available attraction-cost limit."
            )
            continue

        requested_day = preferred_days.get(
            " ".join(str(attraction.get("name", "")).lower().split())
        )
        candidate_days = (
            [requested_day - 1]
            if requested_day is not None and 1 <= requested_day <= total_days
            else sorted(
                range(total_days),
                key=lambda day: (
                    len(day_plans[day]) / (
                        1 if day + 1 in trip.relaxedDays else max_activities
                    ),
                    len(day_plans[day]),
                    day,
                ),
            )
        )
        assigned_day = None
        for day_index in candidate_days:
            day_activity_limit = (
                1 if day_index + 1 in trip.relaxedDays else max_activities
            )
            if len(day_plans[day_index]) >= day_activity_limit:
                continue
            if duration is not None and day_minutes[day_index] + int(duration) > trip.sightseeingMinutesPerDay:
                continue
            if duration is not None and day_unknown_duration[day_index]:
                continue
            assigned_day = day_index
            break

        if assigned_day is None:
            reason = (
                f"the requested day {requested_day} has no available pace/time slot"
                if requested_day is not None
                else "the selected pace/time limits leave no validated day slot"
            )
            omissions.append(f"{attraction['name']} was omitted because {reason}.")
            continue

        attraction["selection_reasons"] = _selection_reasons(
            attraction,
            preferences,
            attraction.get("score_components", {}),
        )
        day_plans[assigned_day].append(attraction)
        if duration is None:
            day_unknown_duration[assigned_day] = True
        else:
            day_minutes[assigned_day] += int(duration)
        if cost is not None:
            estimated_cost_total += cost_total

    return day_plans, omissions


def generate_trip_plan(
    trip: TripRequest,
    budget: float,
    *,
    catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    total_days = (trip.endDate - trip.startDate).days + 1
    if total_days > 30:
        raise HTTPException(status_code=400, detail="For this demo, trips can be up to 30 days long.")
    if total_days < 1:
        raise HTTPException(status_code=400, detail="Return date must be on or after the departure date.")

    resolved_destination = resolve_destination_key(trip.destination)
    attraction_records = catalog if catalog is not None else get_attractions(trip.destination)
    imported_osm_catalog = bool(attraction_records) and all(
        str(item.get("source", "")).casefold() == "openstreetmap"
        for item in attraction_records
    )
    non_activity_cost = max(0.0, float(budget or 0.0) / 1.1 - 700 * trip.travellers * total_days)
    activity_budget_limit = _activity_budget_limit(
        trip, total_days, non_activity_cost=non_activity_cost
    )
    preferences = _trip_preferences(trip, activity_budget_limit)
    ranked = rank_attractions(attraction_records, preferences)["attractions"]

    for attraction in ranked:
        attraction["selection_reasons"] = _selection_reasons(
            attraction, preferences, attraction.get("score_components", {})
        )

    day_plans, omissions = _assign_days(
        ranked,
        trip,
        total_days,
        activity_budget_limit,
    )
    day_plans = [_order_day_by_proximity(day) for day in day_plans]
    daily_budget = round(float(budget or 0.0) / total_days, 2)
    itinerary = []
    all_selected = [attraction for day in day_plans for attraction in day]
    unavailable_must_visits = []
    must_visit_status = []
    for requested in trip.mustVisitAttractions:
        selected_match = next(
            (
                item for item in all_selected
                if _name_matches(item["name"], [requested])
                or str(item["id"]).lower() == str(requested).strip().lower()
            ),
            None,
        )
        if selected_match:
            must_visit_status.append({"name": requested, "status": "included"})
            continue

        unavailable_must_visits.append(requested)
        catalogue_match = next(
            (
                item for item in attraction_records
                if _name_matches(str(item.get("name", "")), [requested])
                or str(item.get("id", "")).lower() == str(requested).strip().lower()
            ),
            None,
        )
        if catalogue_match is None:
            reason = "not found in the destination catalogue"
        elif _name_matches(str(catalogue_match.get("name", "")), trip.excludedAttractions):
            reason = "excluded by the user"
        else:
            matching_omission = next(
                (
                    omission for omission in omissions
                    if str(catalogue_match.get("name", "")).lower() in omission.lower()
                ),
                None,
            )
            if matching_omission:
                reason = matching_omission
            else:
                reason = "not selected because the catalogue or pace/time constraints prevented a feasible slot"
        must_visit_status.append({"name": requested, "status": "unavailable", "reason": reason})
    max_activities = PACE_ACTIVITY_LIMIT[trip.travelPace]
    target_count = sum(
        1 if day + 1 in trip.relaxedDays else max_activities
        for day in range(total_days)
    )

    for day_number, attractions in enumerate(day_plans):
        current_date = trip.startDate + timedelta(days=day_number)
        details = []
        for attraction in attractions:
            details.append(
                {
                    "id": attraction.get("id"),
                    "name": attraction.get("name"),
                    "category": attraction.get("category"),
                    "description": attraction.get("description"),
                    "estimatedDurationMinutes": attraction.get("estimated_duration_minutes"),
                    "durationStatus": attraction.get("duration_status", "missing"),
                    "estimatedCostPerPerson": attraction.get("estimated_cost_per_person"),
                    "costStatus": attraction.get("cost_status", "missing"),
                    "interests": attraction.get("interests", []),
                    "score": attraction.get("score"),
                    "selectionReasons": attraction.get("selection_reasons", []),
                    "source": attraction.get("source", "unknown"),
                    "sourceUrl": attraction.get("source_url"),
                    "verificationStatus": attraction.get("verification_status", "unknown"),
                    "lastVerified": attraction.get("last_verified"),
                    "crowdLevel": attraction.get("crowd_level"),
                    "suitableTimeOfDay": attraction.get("suitable_time_of_day"),
                    "coordinates": attraction.get("coordinates"),
                }
            )
        itinerary.append(
            {
                "day": day_number + 1,
                "date": current_date.isoformat(),
                "title": f"Day {day_number + 1}: {trip.destination} discovery",
                "activities": [item["name"] for item in details],
                "attractions": details,
                "activity_source": (
                    "osm_imported_catalog" if imported_osm_catalog
                    else "static_editorial_catalog" if resolved_destination else "none"
                ),
                "dailyActivityLimit": (
                    1 if day_number + 1 in trip.relaxedDays else max_activities
                ),
                "sightseeingMinutesAvailable": trip.sightseeingMinutesPerDay,
                "estimatedDailyBudget": daily_budget,
                "estimatedExpenses": round(daily_budget * 0.9, 2),
            }
        )

    costs_complete = bool(all_selected) and all(
        item.get("estimated_cost_per_person") is not None for item in all_selected
    )
    known_selected_cost_total = (
        sum(float(item["estimated_cost_per_person"]) * trip.travellers for item in all_selected)
        if costs_complete
        else None
    )
    selected_count = len(all_selected)
    limitations = []
    if not resolved_destination:
        limitations.append(f"No attraction catalogue is available for {trip.destination}; no attractions were invented.")
    if selected_count < target_count:
        limitations.append(
            f"Only {selected_count} attractions were selected for a pace target of {target_count}; the catalogue or constraints do not support filling every preferred slot."
        )
    if unavailable_must_visits:
        for must_visit in must_visit_status:
            if must_visit["status"] == "unavailable":
                limitations.append(
                    f"Must-visit '{must_visit['name']}': {must_visit['reason']}"
                )
    if any(item.get("estimated_duration_minutes") is None for item in all_selected):
        limitations.append("Visit durations are missing for selected attractions.")
    if not costs_complete:
        limitations.append("Entrance costs are missing for one or more selected attractions; attraction-budget feasibility is unknown.")
    if preferences["crowd_preference"] and any(item.get("crowd_level") is None for item in all_selected):
        limitations.append("Crowd levels are not catalogued; crowd avoidance could not be verified.")

    generation_metadata = {
        "destinationKey": resolved_destination,
        "catalogueSource": (
            "OpenStreetMap imported place records" if imported_osm_catalog
            else "static editorial seed; not externally verified" if resolved_destination else None
        ),
        "catalogueAttractionCount": len(attraction_records),
        "selectedAttractionCount": selected_count,
        "preferredActivitySlotTarget": target_count,
        "personalizationUsed": bool(
            preferences["interests"]
            or preferences["must_visit"]
            or preferences["excluded"]
            or preferences["pace_preference"]
            or preferences["budget"] is not None
        ),
        "appliedPreferences": {
            "interests": preferences["interests"],
            "travelPace": preferences["pace_preference"],
            "mustVisit": preferences["must_visit"],
            "excluded": preferences["excluded"],
            "crowdPreference": preferences["crowd_preference"],
            "excludedInterests": preferences["excluded_interests"],
        },
        "unavailableMustVisits": unavailable_must_visits,
        "mustVisitStatus": must_visit_status,
        "omissions": omissions,
        "activityCostCoverage": "complete" if costs_complete else "incomplete",
        "selectedAttractionCostTotal": known_selected_cost_total,
        "availableActivityCostBudget": round(activity_budget_limit, 2),
        "limitations": limitations,
    }
    return {
        "itinerary": itinerary,
        "generationMetadata": generation_metadata,
        "activityCostTotal": known_selected_cost_total,
    }


def generate_itinerary(
    trip: TripRequest,
    budget: float,
    *,
    catalog: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Compatibility wrapper returning only the existing itinerary list."""
    return generate_trip_plan(trip, budget, catalog=catalog)["itinerary"]
