import asyncio
from datetime import date, timedelta
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import assistant as assistant_route
from app.main import app
from app.schemas.trip import AssistantAction, AssistantInterpretation
from app.services import groq_assistant
from app.services.groq_assistant import (
    AssistantProviderError,
    AssistantProviderRateLimited,
    AssistantProviderTimeout,
    interpret_request,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def keep_legacy_assistant_fixtures_editorial(monkeypatch):
    monkeypatch.setattr(assistant_route, "get_osm_catalog", lambda *args, **kwargs: [])
    monkeypatch.setattr("app.services.planning.get_osm_catalog", lambda *args, **kwargs: [])


def create_plan():
    start = date.today() + timedelta(days=30)
    response = client.post(
        "/api/trips/plan",
        json={
            "origin": "Delhi",
            "destination": "Jaipur",
            "startDate": start.isoformat(),
            "endDate": (start + timedelta(days=2)).isoformat(),
            "travellers": 2,
            "budget": 60000,
            "travelMode": "train",
            "travelPreferences": "heritage and culture",
            "mustVisitAttractions": ["Amber Fort"],
            "accommodationPreference": "hotel",
            "travelPace": "moderate",
        },
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("question, action", [
    ("What is my budget?", "explain_budget"),
    ("Show the daily schedule", "explain_schedule"),
    ("Why was this attraction recommended?", "explain_selection"),
])
def test_information_uses_current_plan_without_replanning(monkeypatch, question, action):
    set_ai_key(monkeypatch, "")
    plan = create_plan()
    result = client.post("/api/assistant/chat", json={"question": question, "plan": plan}).json()
    assert result["action"] == action
    assert result["updatedPlan"] is None and not result["changed"]
    expected = "60,000" if action == "explain_budget" else "Amber Fort"
    assert expected in result["answer"]


def test_suggestion_chips_and_repeated_preference(monkeypatch):
    set_ai_key(monkeypatch, "")
    plan = create_plan()
    for question, field, value in [("Relax the schedule", "travelPace", "relaxed"),
                                   ("Focus on nature", "travelPreferences", "nature")]:
        result = client.post("/api/assistant/chat", json={"question": question, "plan": plan}).json()
        plan = result["updatedPlan"]
        assert result["changed"] and value in plan["trip"][field]
    repeated = client.post("/api/assistant/chat", json={"question": "Focus on nature", "plan": plan}).json()
    assert not repeated["changed"] and repeated["updatedPlan"] is None


def test_provider_context_uses_imported_catalogue(monkeypatch):
    plan = create_plan()
    plan["generationMetadata"]["catalogueSource"] = "OpenStreetMap imported place records"
    monkeypatch.setattr(groq_assistant, "get_osm_catalog", lambda key: [{"name": f"{key} museum"}])
    assert groq_assistant._trip_context(plan)["destination_catalogue"] == ["jaipur museum"]


def actions_response(*actions, reply="I can update that trip."):
    return AssistantInterpretation(reply=reply, actions=list(actions))


def clarification_response(reply, *actions):
    return AssistantInterpretation(
        reply=reply,
        needs_clarification=True,
        actions=list(actions),
    )


def set_existing_budget(plan, amount):
    plan["budgetSummary"]["plannedBudget"] = amount
    plan["trip"]["budget"] = amount


def set_ai_key(monkeypatch, key="test-key"):
    monkeypatch.setattr(assistant_route, "settings", SimpleNamespace(groq_api_key=key))


def test_missing_key_uses_limited_fallback_and_reports_ai_unavailable(monkeypatch):
    set_ai_key(monkeypatch, "")
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Make this trip cheaper.", "plan": create_plan()},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["aiAvailable"] is False
    assert body["mode"] == "rule_based_fallback"
    assert body["changed"] is True
    assert body["updatedPlan"]["trip"]["accommodationPreference"] == "budget"


@pytest.mark.parametrize(
    ("question", "expected_pace"),
    [
        ("Add more sightseeing", "fast"),
        ("Make the trip more relaxed", "relaxed"),
    ],
)
def test_fallback_maps_common_sightseeing_requests(monkeypatch, question, expected_pace):
    set_ai_key(monkeypatch, "")
    response = client.post(
        "/api/assistant/chat",
        json={"question": question, "plan": create_plan()},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["changed"] is True
    assert body["updatedPlan"]["trip"]["travelPace"] == expected_pace
    assert body["mode"] == "rule_based_fallback"


def test_unsupported_fallback_preserves_plan_and_offers_examples(monkeypatch):
    set_ai_key(monkeypatch, "")
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Book me a luxury hotel", "plan": create_plan()},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["changed"] is False
    assert body["updatedPlan"] is None
    assert len(body["suggestedRequests"]) == 5


def test_ai_applies_multiple_changes_and_preserves_existing_must_visit(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    history = [
        {"role": "user", "content": "I want a calm trip."},
        {"role": "assistant", "content": "Would you like day two relaxed?"},
    ]
    seen = {}

    async def interpret(question, supplied_plan, supplied_history):
        seen["question"] = question
        seen["plan"] = supplied_plan
        seen["history"] = supplied_history
        return actions_response(
            AssistantAction(kind="set_budget", amount=45000),
            AssistantAction(kind="set_pace", pace="relaxed"),
            AssistantAction(kind="relax_day", day=2),
            AssistantAction(kind="set_accommodation", accommodation="budget"),
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={
            "question": "Yes, relax day two and keep the total around 45,000.",
            "plan": plan,
            "history": history,
        },
    )
    assert response.status_code == 200
    body = response.json()
    updated = body["updatedPlan"]
    assert body["changed"] is True
    assert len(body["actionsApplied"]) == 4
    assert body["actionsRejected"] == []
    assert updated["trip"]["budget"] == 45000
    assert updated["trip"]["travelPace"] == "relaxed"
    assert updated["trip"]["relaxedDays"] == [2]
    assert updated["trip"]["accommodationPreference"] == "budget"
    assert updated["trip"]["mustVisitAttractions"] == ["Amber Fort"]
    assert updated["summary"]["totalBudget"] != plan["summary"]["totalBudget"]
    assert seen["question"].startswith("Yes,")
    assert [message.model_dump() for message in seen["history"]] == history


def test_ai_changes_travel_mode_and_recalculates_plan(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()

    async def interpret(question, supplied_plan, history):
        return actions_response(AssistantAction(kind="set_travel_mode", travel_mode="flight"))

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Switch to flights.", "plan": plan},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["changed"] is True
    assert body["updatedPlan"]["trip"]["travelMode"] == "flight"
    assert body["recalculated"] is True
    assert body["validation"]["budgetRecalculated"] is True
    before_transport = next(
        item["amount"] for item in plan["budgetBreakdown"]
        if item["name"] == "Round-trip transport"
    )
    after_transport = next(
        item["amount"] for item in body["updatedPlan"]["budgetBreakdown"]
        if item["name"] == "Round-trip transport"
    )
    assert after_transport > before_transport


def test_ai_confirmation_only_reports_applied_and_rejected_actions(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    plan["trip"]["mustVisitAttractions"] = ["Amber Fort", "Hawa Mahal"]

    async def interpret(question, supplied_plan, history):
        return AssistantInterpretation(
            reply=(
                "I removed Bapu Bazaar, Old City Food Walk, Nahargarh Fort, and "
                "City Palace, and changed the trip pace to relaxed."
            ),
            actions=[
                AssistantAction(kind="set_accommodation", accommodation="budget"),
                AssistantAction(kind="set_budget", amount=plan["budgetSummary"]["plannedBudget"]),
            ],
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={
            "question": "Make this trip cheaper and keep the must-visits.",
            "plan": plan,
            "history": [],
        },
    )
    assert response.status_code == 200
    body = response.json()
    updated = body["updatedPlan"]

    assert body["changed"] is True
    assert body["actionsApplied"] == [
        {
            "kind": "set_accommodation",
            "summary": "Changed accommodation to budget",
        }
    ]
    assert body["actionsRejected"] == [
        {
            "kind": "set_budget",
            "reason": "That change is already present; the trip was not modified.",
        }
    ]
    assert body["answer"] == (
        "Trip update results. Applied: Changed accommodation to budget. "
        "Not applied: set_budget: That change is already present; the trip was not modified. "
        f"Recalculated budget: Estimated trip cost: "
        f"₹{updated['budgetSummary']['estimatedTotal']:,.0f}; planned budget: "
        f"₹{updated['budgetSummary']['plannedBudget']:,.0f}. "
        f"{updated['budgetSummary']['warning'].rstrip('.')}."
    )
    for unsupported_claim in (
        "Bapu Bazaar",
        "Old City Food Walk",
        "Nahargarh Fort",
        "City Palace",
        "relaxed",
    ):
        assert unsupported_claim not in body["answer"]
    assert updated["trip"]["accommodationPreference"] == "budget"
    assert updated["trip"]["travelPace"] == "moderate"
    assert updated["trip"]["excludedAttractions"] == plan["trip"]["excludedAttractions"]
    assert updated["trip"]["mustVisitAttractions"] == ["Amber Fort", "Hawa Mahal"]


def test_budget_friendly_accommodation_uses_existing_planned_budget(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    set_existing_budget(plan, 15000)

    async def interpret(question, supplied_plan, history):
        assert supplied_plan["budgetSummary"]["plannedBudget"] == 15000
        return actions_response(
            AssistantAction(kind="set_accommodation", accommodation="budget")
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Make the accommodation budget-friendly.", "plan": plan},
    )
    assert response.status_code == 200
    body = response.json()
    updated = body["updatedPlan"]
    assert body["changed"] is True
    assert updated["trip"]["accommodationPreference"] == "budget"
    assert updated["budgetSummary"]["plannedBudget"] == 15000
    assert body["actionsApplied"] == [
        {
            "kind": "set_accommodation",
            "summary": "Changed accommodation to budget",
        }
    ]
    assert "Recalculated budget:" in body["answer"]
    assert updated["budgetSummary"]["warning"] in body["answer"]


def test_reduce_expenses_without_target_does_not_change_planned_budget(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    set_existing_budget(plan, 15000)

    async def interpret(question, supplied_plan, history):
        return actions_response(
            AssistantAction(kind="set_accommodation", accommodation="budget")
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Reduce my expenses.", "plan": plan},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["updatedPlan"]["trip"]["budget"] == 15000
    assert body["updatedPlan"]["trip"]["accommodationPreference"] == "budget"
    assert "set_budget" not in [item["kind"] for item in body["actionsApplied"]]


def test_accommodation_and_relaxed_pace_apply_together_and_preserve_constraints(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    plan["trip"]["mustVisitAttractions"] = ["Amber Fort", "Hawa Mahal"]
    plan["trip"]["excludedAttractions"] = ["City Palace"]

    async def interpret(question, supplied_plan, history):
        return actions_response(
            AssistantAction(kind="set_accommodation", accommodation="budget"),
            AssistantAction(kind="set_pace", pace="relaxed"),
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={
            "question": "Make accommodation budget-friendly and relax the trip if possible.",
            "plan": plan,
        },
    )
    assert response.status_code == 200
    body = response.json()
    updated = body["updatedPlan"]
    assert body["changed"] is True
    assert [action["kind"] for action in body["actionsApplied"]] == [
        "set_accommodation",
        "set_pace",
    ]
    assert updated["trip"]["travelPace"] == "relaxed"
    assert "Set pace to relaxed" in body["answer"]
    assert updated["trip"]["mustVisitAttractions"] == ["Amber Fort", "Hawa Mahal"]
    assert all(
        item["status"] == "included"
        for item in updated["generationMetadata"]["mustVisitStatus"]
    )
    assert updated["trip"]["excludedAttractions"] == ["City Palace"]
    assert all(
        attraction["name"] != "City Palace"
        for day in updated["itinerary"]
        for attraction in day["attractions"]
    )
    assert updated["trip"]["travelPace"] != plan["trip"]["travelPace"]


def test_contextual_followup_can_move_selected_attraction_and_replan(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    selected = plan["itinerary"][0]["activities"][0]
    requested_day = next(
        day["day"] for day in plan["itinerary"]
        if selected not in day["activities"]
    )
    history = [
        {"role": "user", "content": "I want a less hectic plan."},
        {"role": "assistant", "content": f"{selected} is currently on day one."},
    ]
    seen = {}

    async def interpret(question, supplied_plan, supplied_history):
        seen["history"] = supplied_history
        return actions_response(
            AssistantAction(kind="move_attraction", attraction=selected, day=requested_day)
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Move it to the next day.", "plan": plan, "history": history},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["changed"] is True
    assert [message.model_dump() for message in seen["history"]] == history
    assert body["updatedPlan"]["trip"]["preferredAttractionDays"] == [
        {"attractionName": selected, "day": requested_day}
    ]
    assert selected in body["updatedPlan"]["itinerary"][requested_day - 1]["activities"]


def test_move_not_supported_by_planner_is_reported_as_rejected(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()
    selected = plan["itinerary"][0]["activities"][0]
    requested_day = next(
        day["day"] for day in plan["itinerary"]
        if selected not in day["activities"]
    )

    async def interpret(question, supplied_plan, history):
        return actions_response(
            AssistantAction(kind="move_attraction", attraction=selected, day=requested_day)
        )

    def unchanged_itinerary(trip):
        result = {**plan, "trip": {**plan["trip"], **trip.model_dump(mode="json")}}
        return result

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    monkeypatch.setattr(assistant_route, "build_trip_response", unchanged_itinerary)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Move this to the next day.", "plan": plan},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["changed"] is False
    assert body["actionsApplied"] == []
    assert "Could not move" in body["actionsRejected"][0]["reason"]


def test_unavailable_attraction_and_duplicate_conflicting_actions_are_reported(monkeypatch):
    set_ai_key(monkeypatch)

    async def interpret(question, plan, history):
        return actions_response(
            AssistantAction(kind="add_attraction", attraction="Atlantis Palace"),
            AssistantAction(kind="set_pace", pace="fast"),
            AssistantAction(kind="set_pace", pace="relaxed"),
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Add the Atlantis and speed up.", "plan": create_plan()},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["changed"] is True
    assert body["updatedPlan"]["trip"]["travelPace"] == "fast"
    assert len(body["actionsRejected"]) == 2
    assert "not in the destination catalogue" in body["actionsRejected"][0]["reason"]
    assert "Conflicting or duplicate" in body["actionsRejected"][1]["reason"]


def test_ambiguous_request_returns_clarification_without_mutating_plan(monkeypatch):
    set_ai_key(monkeypatch)

    async def interpret(question, plan, history):
        return AssistantInterpretation(
            reply="Which attraction do you mean by this option?",
            needs_clarification=True,
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    plan = create_plan()
    response = client.post(
        "/api/assistant/chat",
        json={"question": "I don't like this option.", "plan": plan},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["needsClarification"] is True
    assert body["changed"] is False
    assert body["updatedPlan"] is None


def test_unspecified_precise_budget_target_still_requests_clarification(monkeypatch):
    set_ai_key(monkeypatch)

    async def interpret(question, plan, history):
        return clarification_response(
            "What exact budget amount should I use for the requested target?"
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    plan = create_plan()
    response = client.post(
        "/api/assistant/chat",
        json={
            "question": "Set the trip to my exact target budget.",
            "plan": plan,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "clarification"
    assert body["needsClarification"] is True
    assert body["changed"] is False
    assert body["updatedPlan"] is None


def test_clear_action_applies_when_separate_part_needs_clarification(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()

    async def interpret(question, supplied_plan, history):
        return clarification_response(
            "I removed Amber Fort and changed the pace, but what exact budget target?",
            AssistantAction(kind="set_accommodation", accommodation="budget"),
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={
            "question": "Make accommodation budget-friendly and reduce to a target I have not specified.",
            "plan": plan,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["changed"] is True
    assert body["needsClarification"] is True
    assert body["updatedPlan"]["trip"]["accommodationPreference"] == "budget"
    assert [action["kind"] for action in body["actionsApplied"]] == [
        "set_accommodation"
    ]
    assert "I removed Amber Fort" not in body["answer"]
    assert "changed the pace" not in body["answer"]
    assert "What specific remaining change would you like me to make?" in body["answer"]
    assert body["updatedPlan"]["trip"]["mustVisitAttractions"] == ["Amber Fort"]


def test_invalid_action_schema_is_rejected(monkeypatch):
    set_ai_key(monkeypatch)
    plan = create_plan()

    async def interpret(question, supplied_plan, history):
        return actions_response(
            AssistantAction(kind="relax_day", day=30)
        )

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Relax day thirty.", "plan": plan},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["changed"] is False
    assert "outside this" in body["actionsRejected"][0]["reason"]


def test_invalid_structured_action_shape_fails_validation():
    with pytest.raises(ValueError):
        AssistantAction(kind="set_budget", pace="fast")


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        (AssistantProviderError("bad output"), 502),
        (AssistantProviderTimeout("timed out"), 504),
        (AssistantProviderRateLimited("rate limited"), 429),
    ],
)
def test_provider_failures_use_labeled_local_fallback(monkeypatch, failure, expected_status):
    set_ai_key(monkeypatch)

    async def interpret(question, plan, history):
        raise failure

    monkeypatch.setattr(assistant_route, "interpret_request", interpret)
    response = client.post(
        "/api/assistant/chat",
        json={"question": "Make it more relaxed.", "plan": create_plan()},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["aiAvailable"] is False
    assert body["mode"] == "provider_unavailable_fallback"
    assert body["providerFallback"] is True
    assert body["source"] == "rule_based"
    assert "Groq AI is temporarily unavailable" in body["answer"]
    assert body["updatedPlan"] is None


class MockResponse:
    def __init__(self, status_code, content=None):
        self.status_code = status_code
        self.content = content

    def json(self):
        return {
            "choices": [{"message": {"content": self.content}}],
        }


class MockAsyncClient:
    def __init__(self, *, response=None, error=None, **kwargs):
        self.response = response
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, *args, **kwargs):
        if self.error:
            raise self.error
        return self.response


def test_groq_provider_rejects_malformed_json_and_handles_timeout(monkeypatch):
    monkeypatch.setattr(
        groq_assistant,
        "settings",
        SimpleNamespace(
            groq_api_key="test-key",
            groq_model="openai/gpt-oss-120b",
            groq_base_url="https://api.groq.com/openai/v1",
            groq_timeout_seconds=1,
        ),
    )
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(response=MockResponse(200, "not-json")),
    )
    with pytest.raises(AssistantProviderError, match="invalid structured response"):
        asyncio.run(interpret_request("change pace", create_plan(), []))

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(error=httpx.TimeoutException("timeout")),
    )
    with pytest.raises(AssistantProviderTimeout):
        asyncio.run(interpret_request("change pace", create_plan(), []))


def test_groq_provider_handles_rate_limit_and_validates_payload(monkeypatch):
    monkeypatch.setattr(
        groq_assistant,
        "settings",
        SimpleNamespace(
            groq_api_key="test-key",
            groq_model="openai/gpt-oss-120b",
            groq_base_url="https://api.groq.com/openai/v1",
            groq_timeout_seconds=1,
        ),
    )
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(response=MockResponse(429)),
    )
    with pytest.raises(AssistantProviderRateLimited):
        asyncio.run(interpret_request("change pace", create_plan(), []))

    valid_content = (
        '{"reply":"I will slow the trip down.","actions":'
        '[{"kind":"set_pace","pace":"relaxed"}]}'
    )
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: MockAsyncClient(response=MockResponse(200, valid_content)),
    )
    parsed = asyncio.run(interpret_request("change pace", create_plan(), []))
    assert parsed.actions[0].pace == "relaxed"


def test_groq_prompt_and_context_prioritize_existing_trip_values(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        groq_assistant,
        "settings",
        SimpleNamespace(
            groq_api_key="test-key",
            groq_model="openai/gpt-oss-120b",
            groq_base_url="https://api.groq.com/openai/v1",
            groq_timeout_seconds=1,
        ),
    )

    class CapturingAsyncClient(MockAsyncClient):
        async def post(self, url, *, headers, json):
            captured["request"] = json
            return MockResponse(
                200,
                '{"reply":"Budget tier selected.","needs_clarification":false,'
                '"actions":[{"kind":"set_accommodation","amount":null,'
                '"travel_mode":null,"pace":null,"day":null,'
                '"accommodation":"budget","preference_operation":null,'
                '"text":null,"attraction":null,"old_attraction":null,'
                '"new_attraction":null,"duration_days":null}]}',
            )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: CapturingAsyncClient(),
    )
    plan = create_plan()
    set_existing_budget(plan, 15000)
    parsed = asyncio.run(interpret_request(
        "Make accommodation budget-friendly.",
        plan,
        [],
    ))
    prompt = captured["request"]["messages"][0]["content"]
    context_start = prompt.index("Current structured trip context:\n") + len(
        "Current structured trip context:\n"
    )
    context = json.loads(prompt[context_start:])
    assert context["planned_budget"] == 15000
    assert context["estimated_trip_cost"] == plan["budgetSummary"]["estimatedTotal"]
    assert context["trip"]["accommodationPreference"] == "hotel"
    assert context["trip"]["travelPace"] == "moderate"
    assert context["trip"]["mustVisitAttractions"] == ["Amber Fort"]
    assert "Do not ask for a new budget or numerical savings target" in prompt
    assert "clear independent actions" in prompt
    assert parsed.actions[0].accommodation == "budget"
