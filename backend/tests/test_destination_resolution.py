from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.attractions import (
    ATTRACTION_CATALOG,
    DESTINATION_ALIASES,
    DestinationResolution,
    resolve_destination,
    resolve_destination_key,
)


client = TestClient(app)


@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("jaipur", "jaipur"),
        ("Delhi", "delhi"),
        ("AGRA", "agra"),
        ("goa", "goa"),
        ("Manali", "manali"),
        ("udaipur", "udaipur"),
        ("Varanasi", "varanasi"),
    ],
)
def test_exact_canonical_destinations_remain_supported(destination, expected):
    assert resolve_destination(destination) == DestinationResolution(
        status="resolved",
        destination_key=expected,
    )


@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("New Delhi", "delhi"),
        ("Banaras", "varanasi"),
        ("Kashi", "varanasi"),
    ],
)
def test_exact_safe_aliases_resolve(destination, expected):
    assert resolve_destination(destination).destination_key == expected


@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("  nEw   DeLhI  ", "delhi"),
        ("jaipur!", "jaipur"),
        ("plan a trip to Jaipur.", "jaipur"),
        ("please visit New-Delhi", "delhi"),
        ("NEW_DELHI", "delhi"),
    ],
)
def test_normalization_and_safe_partial_matching(destination, expected):
    assert resolve_destination(destination).destination_key == expected
    assert resolve_destination_key(destination) == expected


def test_multiple_partial_matches_are_reported_as_ambiguous():
    result = resolve_destination("Plan a trip to Jaipur and Udaipur")

    assert result.status == "ambiguous"
    assert result.destination_key is None
    assert result.candidates == ("jaipur", "udaipur")
    assert resolve_destination_key("Plan a trip to Jaipur and Udaipur") is None


def test_canonical_destination_takes_priority_over_a_colliding_partial_alias(monkeypatch):
    monkeypatch.setitem(DESTINATION_ALIASES, "udaipur", ("jaipur",))

    assert resolve_destination("JAIPUR").destination_key == "jaipur"


def test_exact_alias_collision_is_ambiguous_not_order_dependent(monkeypatch):
    monkeypatch.setitem(DESTINATION_ALIASES, "jaipur", ("shared name",))
    monkeypatch.setitem(DESTINATION_ALIASES, "udaipur", ("shared name",))

    result = resolve_destination("shared name")

    assert result.status == "ambiguous"
    assert result.candidates == ("jaipur", "udaipur")


@pytest.mark.parametrize(
    "destination",
    [
        "Mumbai",
        "Rajasthan",
        "Himachal",
        "Shimla",
        "Leh",
        "Mussoorie",
        "Mussorie",
        "North Goa",
        "South Goa",
        "Panaji",
        "Mewar",
        "Taj",
        "Taj Mahal",
        "trip to North Goa",
        "Manali or Shimla",
    ],
)
def test_unsupported_and_misleading_location_aliases_do_not_resolve(destination):
    assert resolve_destination(destination).status == "unsupported"
    assert resolve_destination_key(destination) is None


def test_alias_registry_has_no_collisions_and_only_reviewed_aliases():
    owners: dict[str, set[str]] = {}
    for destination_key, aliases in DESTINATION_ALIASES.items():
        for alias in aliases:
            owners.setdefault(alias, set()).add(destination_key)

    assert all(len(destination_keys) == 1 for destination_keys in owners.values())
    assert set(ATTRACTION_CATALOG) == set(DESTINATION_ALIASES)
    assert DESTINATION_ALIASES == {
        "jaipur": (),
        "delhi": ("new delhi",),
        "agra": (),
        "goa": (),
        "manali": (),
        "udaipur": (),
        "varanasi": ("banaras", "kashi"),
    }


def test_trip_api_keeps_existing_error_response_shape_and_reports_ambiguity():
    start = date.today() + timedelta(days=30)
    request = {
        "origin": "Delhi",
        "destination": "Jaipur and Udaipur",
        "startDate": start.isoformat(),
        "endDate": (start + timedelta(days=1)).isoformat(),
        "travellers": 2,
    }

    response = client.post("/api/trips/plan", json=request)

    assert response.status_code == 400
    assert set(response.json()) == {"detail"}
    assert "ambiguous" in response.json()["detail"].lower()
    assert "Jaipur" in response.json()["detail"]
    assert "Udaipur" in response.json()["detail"]


def test_trip_api_accepts_safe_alias_without_changing_success_response_shape():
    start = date.today() + timedelta(days=30)
    response = client.post(
        "/api/trips/plan",
        json={
            "origin": "Delhi",
            "destination": "New Delhi",
            "startDate": start.isoformat(),
            "endDate": start.isoformat(),
            "travellers": 2,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert {
        "message",
        "trip",
        "summary",
        "budgetBreakdown",
        "budgetSummary",
        "suggestedBudget",
        "feasibility",
        "scheduleValidation",
        "generationMetadata",
        "planningMetadata",
        "itinerary",
        "status",
    }.issubset(body)
    assert body["trip"]["destination"] == "New Delhi"
    assert body["status"] == "success"


def test_trip_api_retains_existing_unsupported_destination_error_shape():
    start = date.today() + timedelta(days=30)
    request = {
        "origin": "Delhi",
        "destination": "Rajasthan",
        "startDate": start.isoformat(),
        "endDate": start.isoformat(),
        "travellers": 2,
    }

    response = client.post("/api/trips/plan", json=request)

    assert response.status_code == 400
    assert set(response.json()) == {"detail"}
    assert "planning is unavailable" in response.json()["detail"].lower()
    assert "Rajasthan" in response.json()["detail"]
