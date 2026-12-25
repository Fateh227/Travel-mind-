from app.schemas.trip import TripRequest
from app.services.budget import get_budget_assessment, get_budget_projection
from app.services.feasibility import compute_feasibility, validate_itinerary
from app.services.itinerary import generate_trip_plan
from app.services.attractions import resolve_destination_key, get_attractions
from app.services.osm_catalog import get_osm_catalog


def _build_explainability(
    trip: TripRequest,
    itinerary: list[dict],
    generation_metadata: dict,
    budget_assessment: dict,
) -> tuple[dict, dict]:
    """Build deterministic, inspectable explanations from planner outputs."""
    preferences = generation_metadata.get("appliedPreferences", {})
    selected = generation_metadata.get("selectedAttractionCount", 0)
    target = generation_metadata.get("preferredActivitySlotTarget", 0)
    included_must_visits = sum(
        item.get("status") == "included"
        for item in generation_metadata.get("mustVisitStatus", [])
    )
    unavailable_must_visits = sum(
        item.get("status") == "unavailable"
        for item in generation_metadata.get("mustVisitStatus", [])
    )
    explanations = {
        "preferenceInfluences": (
            [f"Interest tags used: {', '.join(preferences.get('interests', []))}."]
            if preferences.get("interests")
            else ["No interest tags were supplied; ranking used the available catalogue order and constraints."]
        ),
        "constraintsApplied": [
            f"Travel pace: {preferences.get('travelPace', trip.travelPace)}.",
            f"Selected {selected} attraction{'s' if selected != 1 else ''} for a target of {target} preferred slot{'s' if target != 1 else ''}.",
            *([f"{included_must_visits} must-visit request(s) were included."] if included_must_visits else []),
            *([f"{unavailable_must_visits} must-visit request(s) could not be included and are reported below."] if unavailable_must_visits else []),
            *(["Excluded attractions were removed before deterministic selection."] if trip.excludedAttractions else []),
            *([f"Relaxed days: {', '.join(str(day) for day in trip.relaxedDays)}."] if trip.relaxedDays else []),
        ],
        "allocation": [
            {
                "day": day.get("day"),
                "selected": len(day.get("attractions", [])),
                "limit": day.get("dailyActivityLimit"),
            }
            for day in itinerary
        ],
        "budget": budget_assessment.get("explanation", "Budget assessment unavailable."),
        "sourceBacked": generation_metadata.get("catalogueSource") == "OpenStreetMap imported place records",
        "costNote": (
            "Selected attraction costs are source-complete."
            if generation_metadata.get("activityCostCoverage") == "complete"
            else "At least one selected attraction cost is missing; the total remains illustrative."
        ),
    }
    if explanations["sourceBacked"]:
        data_status = {"status": "source_backed", "label": "Imported place records", "detail": "Selected places came from the imported OpenStreetMap catalogue."}
    elif generation_metadata.get("catalogueSource"):
        data_status = {"status": "editorial", "label": "Editorial catalogue", "detail": "The planner used the existing editorial seed because sufficient imported records were unavailable."}
    else:
        data_status = {"status": "unavailable", "label": "Limited catalogue data", "detail": "No supported attraction catalogue was available; no attractions were invented."}
    interests = set(preferences.get("interests") or [])
    matched = any(interests.intersection(item.get("interests") or [])
                  for day in itinerary for item in day.get("attractions", []))
    intelligence = {
        "budget": {
            "status": budget_assessment.get("status", "estimate_only"),
            "label": budget_assessment.get("label", "Illustrative estimate only"),
            "detail": budget_assessment.get("explanation", "Budget assessment unavailable."),
        },
        "preferenceAlignment": {
            "status": "matched" if matched else "qualitative",
            "label": "Preference-aligned selection" if matched else "No matching interest tags recorded",
            "detail": "Interest matches are shown on each selected attraction; no predictive score is claimed.",
        },
        "scheduleBalance": {
            "status": "balanced" if selected == target else "constraint_limited",
            "label": "Within requested activity capacity" if selected == target else "Limited by catalogue or constraints",
            "detail": f"{selected} selected across {len(itinerary)} day(s); daily counts and limits are shown below.",
        },
        "dataConfidence": data_status,
    }
    return explanations, intelligence


def build_trip_response(
    trip: TripRequest,
    *,
    catalog: list[dict] | None = None,
) -> dict:
    initial_projection = get_budget_projection(trip)
    destination_key = resolve_destination_key(trip.destination)
    selected_catalog = catalog
    catalogue_source = "static editorial seed; not externally verified"
    catalogue_fallback_reason = None
    if selected_catalog is None and destination_key:
        osm_catalog = get_osm_catalog(destination_key)
        if osm_catalog:
            requested_names = {
                " ".join(str(name).casefold().split())
                for name in trip.mustVisitAttractions
            }
            osm_names = {
                " ".join(str(item.get("name", "")).casefold().split())
                for item in osm_catalog
            }
            missing_requested = sorted(requested_names - osm_names)
            if missing_requested:
                # Keep the editorial seven-destination contract when a user's
                # explicit must-visits are not represented by imported OSM.
                # This avoids silently reporting a known editorial landmark as
                # unavailable just because the imported extract is incomplete.
                selected_catalog = get_attractions(trip.destination)
                catalogue_fallback_reason = (
                    "Editorial catalogue used because requested must-visit place(s) "
                    f"are absent from imported OSM: {', '.join(missing_requested)}."
                )
            else:
                selected_catalog = osm_catalog
                catalogue_source = "OpenStreetMap imported place records"
        else:
            selected_catalog = get_attractions(trip.destination)
    generated = generate_trip_plan(trip, initial_projection["estimated_total"], catalog=selected_catalog)
    projection = get_budget_projection(
        trip,
        activity_cost_total=generated["activityCostTotal"],
    )
    budget_assessment = get_budget_assessment(
        trip,
        projection,
        activity_cost_total=generated["activityCostTotal"],
    )
    generation_metadata = generated["generationMetadata"]
    if catalogue_fallback_reason:
        generation_metadata["catalogueFallbackReason"] = catalogue_fallback_reason
    explanations, intelligence = _build_explainability(
        trip, generated["itinerary"], generation_metadata, budget_assessment
    )
    validation = validate_itinerary(
        generated["itinerary"],
        requested_days=(trip.endDate - trip.startDate).days + 1,
        sightseeing_minutes_per_day=trip.sightseeingMinutesPerDay,
        daily_activity_limit=max(
            (day["dailyActivityLimit"] for day in generated["itinerary"]),
            default=1,
        ),
        exclusions=trip.excludedAttractions,
        must_visits=trip.mustVisitAttractions,
        attraction_cost_budget=(
            generation_metadata["availableActivityCostBudget"]
            if generation_metadata["activityCostCoverage"] == "complete"
            else None
        ),
        travellers=trip.travellers,
    )
    feasibility = compute_feasibility(
        trip.budget,
        projection["estimated_total"],
        schedule_validation=validation,
    )
    trip_budget = trip.budget if trip.budget is not None else projection["estimated_total"]
    itinerary = generated["itinerary"]
    # Selection can replace the initial activity allowance with known entry costs.
    # Day allocations must use the same final estimate as the budget summary.
    daily_allocation = round(projection["estimated_total"] / len(itinerary), 2)
    for day in itinerary:
        day["estimatedDailyBudget"] = daily_allocation
        day["estimatedExpenses"] = round(daily_allocation * 0.9, 2)
    return {
        "message": "Your itinerary has been generated successfully!",
        "trip": {
            "origin": trip.origin,
            "destination": trip.destination,
            "startDate": trip.startDate.isoformat(),
            "endDate": trip.endDate.isoformat(),
            "travellers": trip.travellers,
            "budget": trip_budget,
            "travelMode": trip.travelMode,
            "travelPreferences": trip.travelPreferences,
            "travelPace": trip.travelPace,
            "mustVisitAttractions": trip.mustVisitAttractions,
            "excludedAttractions": trip.excludedAttractions,
            "sightseeingMinutesPerDay": trip.sightseeingMinutesPerDay,
            "relaxedDays": trip.relaxedDays,
            "preferredAttractionDays": [
                assignment.model_dump() for assignment in trip.preferredAttractionDays
            ],
            "accommodationPreference": trip.accommodationPreference,
            "estimatedBudget": projection["estimated_total"],
            "estimatedBudgetRange": projection["estimate_range"],
            "remainingBudget": projection["remaining_budget"],
            "budgetStatus": projection["budget_status"],
            "budgetWarning": projection["budget_warning"],
        },
        "summary": {
            "totalDays": len(itinerary),
            "travellers": trip.travellers,
            "totalBudget": projection["estimated_total"],
            "estimatedBudgetRange": projection["estimate_range"],
            "estimatedDailyBudget": daily_allocation,
            "currency": "INR",
            "plannedBudget": trip.budget,
            "remainingBudget": projection["remaining_budget"],
            "isOverBudget": projection["budget_status"] == "over_budget",
        },
        "budgetBreakdown": projection["budget_breakdown"],
        "budgetSummary": {
            "plannedBudget": trip.budget,
            "estimatedTotal": projection["estimated_total"],
            "estimateRange": projection["estimate_range"],
            "remainingBudget": projection["remaining_budget"],
            "budgetStatus": projection["budget_status"],
            "warning": projection["budget_warning"],
        },
        "budgetAssessment": budget_assessment,
        "intelligence": intelligence,
        "itineraryExplanation": explanations,
        "suggestedBudget": {
            "total": projection["estimated_total"],
            "range": projection["estimate_range"],
            "breakdown": projection["suggested_breakdown"],
            "currency": "INR",
        },
        "accommodationGuidance": projection["accommodation_guidance"],
        "feasibility": feasibility,
        "scheduleValidation": validation,
        "generationMetadata": generation_metadata,
        "planningMetadata": {
            "destinationData": catalogue_source,
            "scheduleStatus": validation["status"],
            "arrivalDepartureTimesUsed": False,
            "activityDurationsUsed": any(
                attraction["estimatedDurationMinutes"] is not None
                for day in itinerary
                for attraction in day["attractions"]
            ),
            "routeDistancesUsed": False,
            "openingHoursOrAvailabilityChecked": False,
            "notice": (
                "Suggestions are based on imported OpenStreetMap place records when available. "
                "Missing cost, duration, crowd, route, opening hours, and availability data are not inferred."
                if catalogue_source == "OpenStreetMap imported place records"
                else "Suggestions are based only on static editorial seed records. Missing cost, duration, crowd, coordinates, route, opening hours, and availability data are not inferred."
            ),
        },
        "itinerary": itinerary,
        "status": "success",
    }
