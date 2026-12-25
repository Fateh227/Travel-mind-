from math import ceil

from app.schemas.trip import TripRequest


ACCOMMODATION_ORDER = ("budget", "guesthouse", "hotel", "resort", "premium")
TRAVEL_MODE_ORDER = ("bus", "train", "flight")


def get_budget_projection(trip: TripRequest, *, activity_cost_total: float | None = None):
    trip_days = (trip.endDate - trip.startDate).days + 1
    nights = max(0, trip_days - 1)

    room_rates = {
        "budget": 1800,
        "guesthouse": 2600,
        "hotel": 3600,
        "resort": 5200,
        "premium": 7500,
    }
    transport_cost = {"bus": 1400, "train": 2600, "flight": 5200}

    rooms = ceil(trip.travellers / 2)
    hotel_estimate = room_rates[trip.accommodationPreference] * nights * rooms
    outbound_transport_estimate = transport_cost[trip.travelMode] * trip.travellers
    return_transport_estimate = transport_cost[trip.travelMode] * trip.travellers
    transport_estimate = outbound_transport_estimate + return_transport_estimate
    food_estimate = 650 * trip.travellers * trip_days
    local_transport_estimate = 450 * trip.travellers * trip_days
    default_activity_allowance = 700 * trip.travellers * trip_days
    activities_estimate = (
        float(activity_cost_total)
        if activity_cost_total is not None
        else default_activity_allowance
    )
    subtotal = hotel_estimate + transport_estimate + food_estimate + local_transport_estimate + activities_estimate
    emergency_estimate = round(subtotal * 0.10, 2)
    total_estimate = round(subtotal + emergency_estimate, 2)

    # Broad planning bounds make model uncertainty visible without presenting
    # illustrative allowances as current provider prices.
    activity_low_factor, activity_high_factor = (
        (0.95, 1.2) if activity_cost_total is not None else (0.5, 1.8)
    )
    low_subtotal = (
        hotel_estimate * 0.75
        + transport_estimate * 0.6
        + food_estimate * 0.8
        + local_transport_estimate * 0.75
        + activities_estimate * activity_low_factor
    )
    high_subtotal = (
        hotel_estimate * 1.4
        + transport_estimate * 1.6
        + food_estimate * 1.25
        + local_transport_estimate * 1.35
        + activities_estimate * activity_high_factor
    )
    estimate_range = {
        "low": round(low_subtotal * 1.1, 2),
        "typical": total_estimate,
        "high": round(high_subtotal * 1.1, 2),
        "basis": "Broad category-level planning bounds; actual destination, season, and provider rates are not checked.",
        "activityCostCoverage": "source_costs" if activity_cost_total is not None else "unknown_costs_widen_range",
    }

    categories = [
        ("Accommodation", hotel_estimate, f"₹{room_rates[trip.accommodationPreference]:,} per room/night; {rooms} assumed double-occupancy room(s), {nights} night(s)"),
        ("Round-trip transport", transport_estimate, f"Illustrative round-trip fare at ₹{transport_cost[trip.travelMode]:,} per traveller per direction"),
        ("Food", food_estimate, "Illustrative per-person daily allowance"),
        ("Local Transport", local_transport_estimate, "Illustrative per-person daily allowance"),
        (
            "Activities",
            activities_estimate,
            "Known selected attraction entry-cost total; replaces the default allowance."
            if activity_cost_total is not None
            else "Illustrative per-person daily allowance; attraction entry costs are not verified.",
        ),
        ("Emergency Reserve", emergency_estimate, "10% contingency on the other included categories"),
    ]
    budget_breakdown = [
        {
            "name": name,
            "amount": round(amount, 2),
            "percentage": round(amount / total_estimate * 100, 2) if total_estimate else 0,
            "description": description,
        }
        for name, amount, description in categories
    ]
    if total_estimate:
        budget_breakdown[-1]["percentage"] = round(
            100 - sum(item["percentage"] for item in budget_breakdown[:-1]), 2
        )

    remaining_budget = None
    budget_status = "estimate_only"
    budget_warning = "Estimated using a deterministic planning model; this is not a verified provider quote."

    if trip.budget is not None:
        remaining_budget = round(trip.budget - total_estimate, 2)
        if remaining_budget > 0:
            budget_status = "within_budget"
            budget_warning = f"You are within budget by ₹{remaining_budget:,.0f}."
        elif remaining_budget == 0:
            budget_status = "at_budget"
            budget_warning = "Your planned budget matches the estimate."
        else:
            budget_status = "over_budget"
            budget_warning = f"Estimated trip cost exceeds your planned budget by ₹{abs(remaining_budget):,.0f}."

    suggested_breakdown = [
        {"name": "Hotel stay", "amount": round(hotel_estimate, 2), "description": f"{trip.accommodationPreference.title()} stay · {rooms} assumed double-occupancy room(s) · {nights} nights"},
        {"name": f"Round-trip {trip.travelMode}", "amount": round(transport_estimate, 2), "description": "Illustrative fare for the trip, including outbound and return legs"},
        {"name": "Food", "amount": round(food_estimate, 2), "description": "Meal allowance for the trip"},
        {"name": "Local transport", "amount": round(local_transport_estimate, 2), "description": "Daily local movement"},
        {
            "name": "Activities",
            "amount": round(activities_estimate, 2),
            "description": "Known selected attraction entry costs; replaces the default allowance."
            if activity_cost_total is not None
            else "Illustrative sightseeing allowance; attraction fees are unknown.",
        },
        {"name": "Emergency reserve", "amount": round(emergency_estimate, 2), "description": "10% contingency"},
    ]

    accommodation_guidance = {
        "destination": trip.destination,
        "nights": nights,
        "travellers": trip.travellers,
        "rooms": rooms,
        "tier": trip.accommodationPreference,
        "nightlyRoomAllowance": room_rates[trip.accommodationPreference],
        "totalAllocation": round(hotel_estimate, 2),
        "source": "TravelMind illustrative budget model",
        "notice": "This is an illustrative room allowance, not a named hotel's observed price, availability, or booking quote.",
    }

    return {
        "estimated_total": total_estimate,
        "estimate_range": estimate_range,
        "remaining_budget": remaining_budget,
        "budget_status": budget_status,
        "budget_warning": budget_warning,
        "budget_breakdown": budget_breakdown,
        "suggested_breakdown": suggested_breakdown,
        "accommodation_guidance": accommodation_guidance,
        "estimate_note": "Deterministic planning estimate, not a live provider quote.",
        "activity_cost_source": "known_catalogue_costs" if activity_cost_total is not None else "estimated_allowance_with_missing_attraction_fees",
        "activity_costs_complete": activity_cost_total is not None,
        "default_activity_allowance": default_activity_allowance,
        "cost_assumptions": {
            "currency": "INR",
            "accommodation": "Room-rate estimate multiplied by nights and ceil(travellers / 2) assumed double-occupancy rooms; same-day trips have zero lodging nights.",
            "transport": "Round-trip estimate includes one outbound and one return fare per traveller.",
            "food_local_transport_activities": "Per-person daily allowances.",
            "contingency": "10% of the accommodation, transport, food, local transport, and activities subtotal.",
            "excluded": ["taxes and fees", "insurance", "visa costs", "seasonality", "actual provider prices"],
        },
    }


def get_budget_assessment(
    trip: TripRequest,
    projection: dict,
    *,
    activity_cost_total: float | None = None,
) -> dict:
    """Explain the estimate against the user's illustrative budget without mutating the trip."""
    planned = trip.budget
    estimated = float(projection["estimated_total"])
    if planned is None:
        return {
            "status": "estimate_only",
            "label": "Illustrative estimate only",
            "plannedBudget": None,
            "estimatedTotal": estimated,
            "difference": None,
            "explanation": "Add a planned budget to compare it with TravelMind's illustrative trip estimate.",
            "recommendations": [],
        }

    difference = round(planned - estimated, 2)
    close_threshold = estimated * 0.15
    substantial_threshold = estimated * 0.25
    if difference >= close_threshold:
        status, label = "within_budget", "Within budget"
        explanation = "The illustrative estimate leaves a comfortable planning buffer; this is not a real-world market comparison."
    elif difference >= 0:
        status, label = "close_to_budget", "Close to budget"
        explanation = "The illustrative estimate is within budget, but leaves a small planning buffer."
    elif abs(difference) > substantial_threshold:
        status, label = "substantially_over_budget", "Substantially over budget"
        explanation = "The illustrative estimate is materially above the selected budget; no live prices or availability are being claimed."
    else:
        status, label = "over_budget", "Over budget"
        explanation = "The illustrative estimate is above the selected budget; the suggestions below are deterministic alternatives, not live offers."

    recommendations = []
    if difference < 0:
        current_accommodation = ACCOMMODATION_ORDER.index(trip.accommodationPreference)
        for tier in reversed(ACCOMMODATION_ORDER[:current_accommodation]):
            candidate = trip.model_copy(update={"accommodationPreference": tier})
            candidate_projection = get_budget_projection(candidate, activity_cost_total=activity_cost_total)
            recommendations.append(_recommendation(
                f"Use {tier} accommodation", candidate_projection, estimated, planned,
                "Changes only the illustrative accommodation assumption; it does not book a stay.",
            ))
            if len(recommendations) >= 2:
                break

        current_mode = TRAVEL_MODE_ORDER.index(trip.travelMode)
        for mode in reversed(TRAVEL_MODE_ORDER[:current_mode]):
            candidate = trip.model_copy(update={"travelMode": mode})
            candidate_projection = get_budget_projection(candidate, activity_cost_total=activity_cost_total)
            recommendations.append(_recommendation(
                f"Use {mode} travel", candidate_projection, estimated, planned,
                "Changes only the illustrative transport assumption; it does not check live fares.",
            ))
            if len(recommendations) >= 4:
                break

    return {
        "status": status,
        "label": label,
        "plannedBudget": float(planned),
        "estimatedTotal": estimated,
        "difference": difference,
        "explanation": explanation,
        "recommendations": recommendations,
    }


def _recommendation(
    label: str,
    projection: dict,
    original_estimate: float,
    planned: float,
    note: str,
) -> dict:
    estimated = float(projection["estimated_total"])
    remaining = round(planned - estimated, 2)
    return {
        "label": label,
        "estimatedTotal": estimated,
        "estimatedSavings": round(original_estimate - estimated, 2),
        "remainingBudget": remaining,
        "fitsBudget": remaining >= 0,
        "note": note,
    }
