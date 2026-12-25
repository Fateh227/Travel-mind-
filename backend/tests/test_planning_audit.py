from datetime import date, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from pytest import approx

from app.api.routes import assistant as assistant_route
from app.main import app
from app.schemas.trip import TripRequest
from app.services.budget import get_budget_projection
from app.services.feasibility import compute_feasibility, validate_itinerary
from app.services.itinerary import generate_itinerary, generate_trip_plan
from app.services.scoring import rank_attractions


client = TestClient(app)


@pytest.fixture(autouse=True)
def keep_legacy_planner_fixtures_editorial(monkeypatch):
    monkeypatch.setattr("app.services.planning.get_osm_catalog", lambda *args, **kwargs: [])


def future_dates(start_offset=30, duration_days=4):
    start = date.today() + timedelta(days=start_offset)
    return start, start + timedelta(days=duration_days)


ATTRACTIONS = [
    {
        "id": "fort",
        "name": "City Fort Museum",
        "interests": ["heritage", "museum", "culture"],
        "estimated_cost": 500,
        "crowd_level": 5,
        "pace_level": "relaxed",
    },
    {
        "id": "cafe",
        "name": "Old Town Cafe",
        "interests": ["cafes", "food", "shopping"],
        "estimated_cost": 120,
        "crowd_level": 2,
        "pace_level": "moderate",
    },
    {
        "id": "nature",
        "name": "Forest Trail",
        "interests": ["nature", "adventure"],
        "estimated_cost": 0,
        "crowd_level": 1,
        "pace_level": "fast",
    },
    {
        "id": "market",
        "name": "Local Market",
        "interests": ["food", "shopping"],
        "estimated_cost": 0,
        "crowd_level": 3,
        "pace_level": "moderate",
    },
    {"id": "unknown", "name": "Unclassified stop"},
]


def test_attraction_ranking_responds_to_interests_and_crowd():
    profiles = [
        ({"interests": ["heritage", "museum"], "pace_preference": "relaxed"}, "fort"),
        ({"interests": ["cafes", "food", "shopping"]}, "cafe"),
        ({"interests": ["nature", "adventure"]}, "nature"),
        ({"interests": ["nature"], "crowd_preference": "quiet"}, "nature"),
    ]
    for preferences, expected_top in profiles:
        result = rank_attractions(ATTRACTIONS, preferences)
        assert result["attractions"][0]["id"] == expected_top
        assert abs(sum(result["weights"].values()) - 1.0) < 1e-9


def test_budget_ranking_prefers_free_options_and_missing_fields_are_not_guessed():
    result = rank_attractions(
        ATTRACTIONS,
        {"interests": ["food", "shopping"], "budget": 100, "strict_budget": True},
    )
    assert result["attractions"][0]["id"] == "market"
    unknown = next(item for item in result["attractions"] if item["id"] == "unknown")
    assert "cost" not in unknown["score_components"]
    assert "crowd" not in unknown["score_components"]
    assert "estimated_cost" not in unknown


def test_must_visit_and_exclusions_are_applied_deterministically():
    preferences = {"interests": ["nature"], "must_visit": ["fort"], "excluded": ["market"]}
    first = rank_attractions(ATTRACTIONS, preferences)
    second = rank_attractions(ATTRACTIONS, preferences)
    assert first == second
    assert first["attractions"][0]["id"] == "fort"
    assert all(item["id"] != "market" for item in first["attractions"])


def make_trip(start: date, end: date, **overrides) -> TripRequest:
    values = {
        "origin": "Delhi",
        "destination": "Jaipur",
        "startDate": start,
        "endDate": end,
        "travellers": 2,
        "budget": None,
        "travelMode": "train",
        "travelPreferences": "heritage",
        "accommodationPreference": "hotel",
    }
    values.update(overrides)
    return TripRequest(**values)


def test_itinerary_uses_trip_dates_without_repeating_catalogue_days():
    for days in (1, 3, 5):
        start = (date.today() + timedelta(days=30))
        itinerary = generate_itinerary(
            make_trip(start, date.fromordinal(start.toordinal() + days - 1)),
            30000,
        )
        assert len(itinerary) == days
        assert [item["date"] for item in itinerary] == [
            date.fromordinal(start.toordinal() + offset).isoformat()
            for offset in range(days)
        ]
        assert len({tuple(item["activities"]) for item in itinerary}) == days
        assert all(
            item["activity_source"] == "static_editorial_catalog"
            for item in itinerary
        )
        assert any(item["activities"] for item in itinerary)


@pytest.mark.parametrize("entry_cost", [100, None])
def test_daily_allocations_follow_final_selected_attraction_costs(monkeypatch, entry_cost):
    from app.services.attractions import get_attractions
    from app.services.planning import build_trip_response

    catalog = [dict(item, estimated_cost_per_person=entry_cost) for item in get_attractions("Jaipur")]
    monkeypatch.setattr("app.services.planning.get_attractions", lambda _: catalog)
    start = date.today() + timedelta(days=30)
    trip = make_trip(start, start + timedelta(days=2))
    initial = get_budget_projection(trip)["estimated_total"]
    plan = build_trip_response(trip)
    final = plan["budgetSummary"]["estimatedTotal"]
    if entry_cost is not None:
        assert final < initial
        assert plan["generationMetadata"]["activityCostCoverage"] == "complete"
    else:
        assert final == initial
    assert sum(row["amount"] for row in plan["budgetBreakdown"]) == approx(final)
    assert sum(day["estimatedDailyBudget"] for day in plan["itinerary"]) == approx(final, abs=0.02)
    assert all(day["estimatedDailyBudget"] == plan["summary"]["estimatedDailyBudget"] for day in plan["itinerary"])


def test_unknown_destination_is_explicit_generic_fallback():
    start = (date.today() + timedelta(days=30))
    itinerary = generate_itinerary(
        make_trip(start, start, destination="Unknown place"),
        1000,
    )
    assert itinerary[0]["activity_source"] == "none"
    assert itinerary[0]["activities"] == []


def test_destination_and_preference_inputs_reveal_static_unscheduled_selection():
    start = (date.today() + timedelta(days=30))
    heritage = generate_itinerary(
        make_trip(start, start, travelPreferences="heritage, museums, relaxed pace"),
        1000,
    )
    food = generate_itinerary(
        make_trip(start, start, travelPreferences="cafes, food, shopping, fast pace"),
        1000,
    )
    goa = generate_itinerary(
        make_trip(start, start, destination="Goa", travelPreferences="nature and adventure"),
        1000,
    )

    assert heritage[0]["activities"] != food[0]["activities"]
    assert goa[0]["activities"] != heritage[0]["activities"]
    assert heritage[0]["attractions"]
    assert heritage[0]["attractions"][0]["selectionReasons"]


def test_must_visits_exclusions_and_unavailable_must_visits():
    start = (date.today() + timedelta(days=30))
    trip = make_trip(
        start,
        start,
        mustVisitAttractions=["City Palace"],
        excludedAttractions=["Amber Fort"],
    )
    result = generate_trip_plan(trip, 10000)
    selected = result["itinerary"][0]["activities"]
    assert "City Palace" in selected
    assert "Amber Fort" not in selected
    assert result["generationMetadata"]["unavailableMustVisits"] == []

    missing = generate_trip_plan(
        make_trip(start, start, mustVisitAttractions=["Unlisted Museum"]),
        10000,
    )
    assert missing["generationMetadata"]["unavailableMustVisits"] == ["Unlisted Museum"]


def test_must_visits_are_prioritized_and_days_are_balanced():
    start = (date.today() + timedelta(days=30))
    catalog = []
    for index in range(6):
        catalog.append({
            "id": f"site-{index + 1}",
            "name": f"Site {index + 1}",
            "destination": "Jaipur",
            "category": "heritage",
            "interests": ["heritage"],
            "estimated_duration_minutes": None,
            "duration_status": "missing",
            "estimated_cost_per_person": None,
            "cost_status": "missing",
            "crowd_level": None,
            "source": "test fixture",
            "source_url": None,
            "verification_status": "test",
            "last_verified": None,
        })

    trip = make_trip(
        start,
        start + timedelta(days=2),
        mustVisitAttractions=["Site 6"],
        travelPace="fast",
        relaxedDays=[2],
    )
    first = generate_trip_plan(trip, 30000, catalog=catalog)
    second = generate_trip_plan(trip, 30000, catalog=catalog)

    assert first == second
    assert "Site 6" in [
        attraction["name"]
        for day in first["itinerary"]
        for attraction in day["attractions"]
    ]
    counts = [len(day["attractions"]) for day in first["itinerary"]]
    assert counts[1] <= 1
    assert all(
        len(day["attractions"]) <= day["dailyActivityLimit"]
        for day in first["itinerary"]
    )


def test_negative_preferences_and_crowding_filter_matching_catalogue_records():
    catalog = [
        {
            "id": "museum",
            "name": "Busy Museum",
            "interests": ["museum"],
            "estimated_cost": 100,
            "crowd_level": 5,
        },
        {
            "id": "garden",
            "name": "Quiet Garden",
            "interests": ["nature", "relax"],
            "estimated_cost": 0,
            "crowd_level": 1,
        },
    ]
    result = rank_attractions(
        catalog,
        {
            "interests": ["museum", "nature"],
            "excluded_interests": ["museum"],
            "crowd_preference": "quiet",
        },
    )
    assert [item["id"] for item in result["attractions"]] == ["garden"]


def test_must_visit_feasibility_reports_exclusion_and_missing_attractions():
    start = (date.today() + timedelta(days=30))
    trip = make_trip(
        start,
        start,
        mustVisitAttractions=["Amber Fort", "Unlisted Place"],
        excludedAttractions=["Amber Fort"],
    )
    result = generate_trip_plan(trip, 10000)
    status_by_name = {
        item["name"]: item for item in result["generationMetadata"]["mustVisitStatus"]
    }
    assert status_by_name["Amber Fort"]["status"] == "unavailable"
    assert "excluded" in status_by_name["Amber Fort"]["reason"]
    assert status_by_name["Unlisted Place"]["status"] == "unavailable"
    assert "not found" in status_by_name["Unlisted Place"]["reason"]
    assert any("excluded" in item for item in result["generationMetadata"]["limitations"])


def test_known_costs_influence_selection_and_missing_costs_are_not_free():
    start = (date.today() + timedelta(days=30))
    catalog = [
        {
            "id": "costly",
            "name": "Costly Heritage Site",
            "destination": "Jaipur",
            "category": "heritage",
            "interests": ["heritage"],
            "estimated_duration_minutes": 60,
            "estimated_cost_per_person": 8000,
            "duration_status": "editorial_estimate",
            "cost_status": "editorial_estimate",
            "source": "test fixture",
            "source_url": None,
            "verification_status": "test",
            "last_verified": None,
        },
        {
            "id": "free",
            "name": "Free Heritage Walk",
            "destination": "Jaipur",
            "category": "heritage",
            "interests": ["heritage"],
            "estimated_duration_minutes": 60,
            "estimated_cost_per_person": 0,
            "duration_status": "editorial_estimate",
            "cost_status": "editorial_estimate",
            "source": "test fixture",
            "source_url": None,
            "verification_status": "test",
            "last_verified": None,
        },
    ]
    trip = make_trip(start, start, travellers=1, budget=5000)
    selected = generate_trip_plan(trip, 7700, catalog=catalog)
    assert "Free Heritage Walk" in selected["itinerary"][0]["activities"]
    assert "Costly Heritage Site" not in selected["itinerary"][0]["activities"]
    assert any("known group cost exceeds" in item for item in selected["generationMetadata"]["omissions"])

    unknown_cost = [dict(catalog[1], estimated_cost_per_person=None, cost_status="missing")]
    unknown = generate_trip_plan(trip, 7700, catalog=unknown_cost)
    assert unknown["generationMetadata"]["activityCostCoverage"] == "incomplete"
    assert unknown["activityCostTotal"] is None
    assert unknown["itinerary"][0]["attractions"][0]["estimatedCostPerPerson"] is None


def test_known_durations_fit_configured_time_and_too_long_visits_are_skipped():
    start = (date.today() + timedelta(days=30))
    catalog = [
        {
            "id": name.lower().replace(" ", "-"),
            "name": name,
            "destination": "Jaipur",
            "category": "heritage",
            "interests": ["heritage"],
            "estimated_duration_minutes": duration,
            "estimated_cost_per_person": 0,
            "duration_status": "editorial_estimate",
            "cost_status": "editorial_estimate",
            "source": "test fixture",
            "source_url": None,
            "verification_status": "test",
            "last_verified": None,
        }
        for name, duration in (
            ("Fort Visit", 120),
            ("Palace Visit", 180),
            ("All Day Trek", 420),
        )
    ]
    trip = make_trip(start, start, sightseeingMinutesPerDay=360)
    trip = trip.model_copy(update={"travelPace": "fast"})
    generated = generate_trip_plan(trip, 7700, catalog=catalog)
    day = generated["itinerary"][0]
    assert sum(item["estimatedDurationMinutes"] for item in day["attractions"]) <= 360
    assert "All Day Trek" not in day["activities"]
    assert any("time limits" in item for item in generated["generationMetadata"]["omissions"])


def test_unknown_destination_and_long_duration_are_transparent_and_deterministic():
    start = (date.today() + timedelta(days=30))
    trip = make_trip(start, (date.today() + timedelta(days=34)), destination="Unknown place")
    first = generate_trip_plan(trip, 10000)
    second = generate_trip_plan(trip, 10000)
    assert first == second
    assert first["generationMetadata"]["catalogueAttractionCount"] == 0
    assert all(not day["activities"] for day in first["itinerary"])
    assert "No attraction catalogue" in first["generationMetadata"]["limitations"][0]


def test_validator_reports_pass_fail_and_unverified_constraints():
    itinerary = [{
        "day": 1,
        "date": (date.today() + timedelta(days=30)).isoformat(),
        "dailyActivityLimit": 2,
        "activities": ["Museum"],
        "attractions": [{
            "id": "museum",
            "name": "Museum",
            "estimatedDurationMinutes": 400,
            "estimatedCostPerPerson": 100,
        }],
    }]
    result = validate_itinerary(
        itinerary,
        requested_days=1,
        sightseeing_minutes_per_day=360,
        daily_activity_limit=2,
        exclusions=[],
        must_visits=[],
        attraction_cost_budget=500,
        travellers=2,
    )
    statuses = {item["check"]: item["status"] for item in result["failedChecks"] + result["unverifiedChecks"] + result["passedChecks"]}
    assert result["status"] == "invalid"
    assert statuses["known_visit_durations"] == "failed"
    assert statuses["travel_times"] == "unverified"


def test_budget_math_handles_equality_group_size_nights_and_round_trip():
    start = (date.today() + timedelta(days=30))
    one_night = make_trip(start, (date.today() + timedelta(days=31)), travellers=1)
    two_nights = make_trip(start, (date.today() + timedelta(days=32)), travellers=3)
    one_day = make_trip(start, start, travellers=1)

    projection = get_budget_projection(one_night)
    assert sum(row["amount"] for row in projection["budget_breakdown"]) == projection["estimated_total"]
    assert sum(row["amount"] for row in projection["suggested_breakdown"]) == projection["estimated_total"]
    assert sum(row["percentage"] for row in projection["budget_breakdown"]) == approx(100)
    assert projection["budget_status"] == "estimate_only"

    same_total = make_trip(start, (date.today() + timedelta(days=31)), travellers=1, budget=projection["estimated_total"])
    assert get_budget_projection(same_total)["budget_status"] == "at_budget"
    assert get_budget_projection(
        make_trip(start, (date.today() + timedelta(days=31)), travellers=1, budget=projection["estimated_total"] - 1)
    )["budget_status"] == "over_budget"
    assert get_budget_projection(
        make_trip(start, (date.today() + timedelta(days=31)), travellers=1, budget=projection["estimated_total"] + 1)
    )["budget_status"] == "within_budget"

    group_projection = get_budget_projection(two_nights)
    assert group_projection["estimated_total"] > projection["estimated_total"]
    hotel = next(item["amount"] for item in group_projection["budget_breakdown"] if item["name"] == "Accommodation")
    assert hotel == 3600 * 2 * 2
    transport = next(item["amount"] for item in projection["budget_breakdown"] if item["name"] == "Round-trip transport")
    assert transport == 2600 * 1 * 2

    day_projection = get_budget_projection(one_day)
    assert next(item["amount"] for item in day_projection["budget_breakdown"] if item["name"] == "Accommodation") == 0

    known_activity_costs = get_budget_projection(one_day, activity_cost_total=250)
    activities = next(
        item["amount"] for item in known_activity_costs["budget_breakdown"]
        if item["name"] == "Activities"
    )
    assert activities == 250
    assert known_activity_costs["activity_costs_complete"] is True
    assert known_activity_costs["estimated_total"] == round(
        sum(item["amount"] for item in known_activity_costs["budget_breakdown"]), 2
    )


def test_feasibility_distinguishes_budget_from_schedule_and_advisory_repairs():
    feasible = compute_feasibility(1000, 900)
    assert feasible["budgetStatus"] == "within_budget"
    assert feasible["scheduleStatus"] == "unchecked"
    assert feasible["repairsApplied"] is False
    assert feasible["minimumFeasibleCost"] is None
    assert feasible["minimumCostCalculated"] is False
    assert feasible["scheduleChecked"] is False
    assert compute_feasibility(1000, 1000)["budgetStatus"] == "at_budget"

    over_budget = compute_feasibility(500, 1000)
    assert over_budget["budgetStatus"] == "over_budget"
    assert over_budget["repairs"]
    assert over_budget["repairsApplied"] is False

    invalid_schedule = compute_feasibility(
        2000, 1000, schedule_valid=False, schedule_issues=["Overlapping timed activities"]
    )
    assert invalid_schedule["status"] == "infeasible"
    assert invalid_schedule["scheduleStatus"] == "infeasible"
    assert invalid_schedule["failedConstraints"] == ["Overlapping timed activities"]

    partially_verified_over_budget = compute_feasibility(
        500,
        1000,
        schedule_validation={
            "status": "partially_verified",
            "failedChecks": [],
            "unverifiedChecks": [{"check": "travel_times"}],
        },
    )
    assert partially_verified_over_budget["status"] == "over_budget"


def planned_trip():
    start, end = future_dates()
    response = client.post(
        "/api/trips/plan",
        json={
            "origin": "Delhi",
            "destination": "Jaipur",
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "travellers": 2,
            "budget": 60000,
            "travelMode": "train",
            "travelPreferences": "cafes and shopping",
            "mustVisitAttractions": ["Albert Hall Museum"],
            "accommodationPreference": "premium",
        },
    )
    assert response.status_code == 200
    return response.json()


def test_trip_api_declares_schedule_and_source_limitations():
    plan = planned_trip()
    assert plan["planningMetadata"]["scheduleStatus"] == "partially_verified"
    assert plan["planningMetadata"]["routeDistancesUsed"] is False
    assert plan["feasibility"]["scheduleStatus"] == "partially_verified"
    assert plan["generationMetadata"]["personalizationUsed"] is True
    assert any(day["activities"] for day in plan["itinerary"])
    assert any(check["check"] == "travel_times" for check in plan["scheduleValidation"]["unverifiedChecks"])

    pace_start, pace_end = future_dates(start_offset=30, duration_days=0)
    pace_only = generate_trip_plan(
        make_trip(
            pace_start,
            pace_end,
            travelPreferences="",
            travelPace="relaxed",
        ),
        30000,
    )
    assert pace_only["generationMetadata"]["personalizationUsed"] is True


def test_trip_api_rejects_invalid_date_order_and_excess_duration():
    start, end = future_dates()
    request = {
        "origin": "Delhi",
        "destination": "Jaipur",
        "startDate": end.isoformat(),
        "endDate": start.isoformat(),
        "travellers": 2,
    }
    assert client.post("/api/trips/plan", json=request).status_code == 400

    start = date.today() + timedelta(days=30)
    request["startDate"] = start.isoformat()
    request["endDate"] = (start + timedelta(days=31)).isoformat()
    assert client.post("/api/trips/plan", json=request).status_code == 400


def test_trip_api_rejects_unsupported_destination():
    start, end = future_dates()
    response = client.post(
        "/api/trips/plan",
        json={
            "origin": "Delhi",
            "destination": "Mumbai",
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "travellers": 2,
        },
    )
    assert response.status_code == 400
    assert "planning is unavailable" in response.json()["detail"].lower()


def test_price_search_is_static_and_never_claims_live_provider_access():
    check_in, check_out = future_dates(start_offset=30, duration_days=2)
    response = client.post(
        "/api/prices/search",
        json={
            "kind": "hotel",
            "destination": "Jaipur",
            "checkIn": check_in.isoformat(),
            "checkOut": check_out.isoformat(),
            "guests": 2,
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["source"] == "illustrative_static_catalog"
    assert all(offer["demo"] is True for offer in result["offers"])
    assert "not queried a live provider" in result["notice"].lower()


def ask(plan, question):
    response = client.post(
        "/api/assistant/chat",
        json={"question": question, "plan": plan},
    )
    assert response.status_code == 200
    return response.json()


def test_assistant_applies_only_supported_structured_edits(monkeypatch):
    monkeypatch.setattr(
        assistant_route, "settings", SimpleNamespace(groq_api_key="")
    )
    plan = planned_trip()
    original_cost = plan["summary"]["totalBudget"]
    cheaper = ask(plan, "Make this trip cheaper.")
    assert cheaper["changed"] is True
    assert cheaper["updatedPlan"]["trip"]["accommodationPreference"] == "budget"
    assert cheaper["updatedPlan"]["summary"]["totalBudget"] < original_cost
    assert cheaper["recalculated"] is True

    museum = ask(plan, "Remove Albert Hall Museum.")
    assert museum["changed"] is True
    assert "Albert Hall Museum" in museum["updatedPlan"]["trip"]["excludedAttractions"]
    assert "Albert Hall Museum" not in museum["updatedPlan"]["trip"]["mustVisitAttractions"]
    assert all("Albert Hall Museum" not in activity for day in museum["updatedPlan"]["itinerary"] for activity in day["activities"])
    assert museum["validation"]["constraintsRevalidated"] is True
    assert museum["updatedPlan"]["scheduleValidation"]["status"] == "partially_verified"

    unsupported_requests = [
        "Replace the most expensive activity with a free alternative.",
        "Avoid crowded attractions.",
    ]
    for question in unsupported_requests:
        result = ask(plan, question)
        assert result["changed"] is False
        assert result["updatedPlan"] is None

    heritage = ask(plan, "Prioritize heritage sites.")
    assert heritage["changed"] is True
    assert "heritage" in heritage["updatedPlan"]["trip"]["travelPreferences"]
    assert heritage["updatedPlan"]["itinerary"] != plan["itinerary"]
    food = ask(plan, "Add cafes and food experiences.")
    assert food["changed"] is True
    assert food["updatedPlan"]["generationMetadata"]["appliedPreferences"]["interests"]
    relaxed = ask(plan, "Make the second day more relaxed.")
    assert relaxed["changed"] is True
    assert relaxed["updatedPlan"]["trip"]["relaxedDays"] == [2]
    assert relaxed["updatedPlan"]["itinerary"][1]["dailyActivityLimit"] == 1

    explanation = ask(plan, "Explain why these attractions were selected.")
    assert explanation["changed"] is False
    assert "interest tags" in explanation["answer"]
    assert explanation["source"] == "rule_based"


def test_assistant_preserves_missing_user_budget(monkeypatch):
    monkeypatch.setattr(
        assistant_route, "settings", SimpleNamespace(groq_api_key="")
    )
    start, end = future_dates(start_offset=30, duration_days=1)
    response = client.post(
        "/api/trips/plan",
        json={
            "origin": "Delhi",
            "destination": "Jaipur",
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "travellers": 2,
            "budget": None,
            "travelMode": "train",
            "travelPreferences": "heritage",
            "accommodationPreference": "premium",
        },
    )
    assert response.status_code == 200
    changed = ask(response.json(), "Make this trip cheaper.")
    assert changed["changed"] is True
    assert changed["updatedPlan"]["budgetSummary"]["plannedBudget"] is None
    assert changed["updatedPlan"]["trip"]["budget"] == changed["updatedPlan"]["summary"]["totalBudget"]
    assert changed["updatedPlan"]["trip"]["budgetStatus"] == "estimate_only"
