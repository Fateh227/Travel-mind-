import json
from typing import Any

import httpx

from app.core.config import settings
from app.schemas.trip import AssistantInterpretation, AssistantMessage
from app.services.attractions import get_attractions, resolve_destination_key
from app.services.osm_catalog import get_osm_catalog


class AssistantProviderError(Exception):
    status_code = 502


class AssistantProviderUnavailable(AssistantProviderError):
    status_code = 503


class AssistantProviderRateLimited(AssistantProviderError):
    status_code = 429


class AssistantProviderTimeout(AssistantProviderError):
    status_code = 504


SYSTEM_PROMPT = """You interpret travel-planning requests into a small JSON action format.
Return only a JSON object matching the supplied strict response schema.
Each action has a kind and its relevant fields; return every schema field and use null
for fields not relevant to that action:
set_budget(amount), set_travel_mode(travel_mode), set_pace(pace), relax_day(day), set_accommodation(accommodation),
change_preferences(preference_operation, text), add_attraction(attraction),
remove_attraction(attraction), replace_attraction(old_attraction, new_attraction),
move_attraction(attraction, day), set_trip_duration(duration_days),
traveller_needs(text).
The current structured trip is authoritative context. Consider its planned budget,
estimated cost, accommodation, pace, travel mode, travellers, dates, must-visits, and
exclusions before interpreting the request. Never ask the user to repeat a value that
is already present unless there is a genuine conflict or ambiguity.
Do not ask for a new budget or numerical savings target for qualitative requests such
as "budget-friendly", "cheaper", or "reduce my expenses". Use the existing budget as
context; do not invent or change the planned budget unless the user explicitly gives a
new amount. Translate each clear request into its supported action, even when a
separate part of the message genuinely needs clarification. In that case, return the
clear independent actions and set needs_clarification=true with one focused question
only about the unresolved part. Never create an action that depends on information
being clarified.
Preserve all existing must-visits and exclusions unless the user explicitly changes
them. A conditional request such as "if possible" is permission to attempt the action,
not evidence that it succeeded; the application will determine and report the result.
Use only attraction names present in the supplied trip/catalogue. Never invent prices,
durations, opening hours, route facts, or attractions. Do not claim an action was applied;
the application will validate and execute actions. If no clear independent action can be
identified, ask one focused question and set needs_clarification=true. For contextual
follow-ups, use the provided recent conversation and current structured trip. Do not
claim family/accessibility suitability when the catalogue does not contain verified data;
state that limitation in the reply.
Represent each requested change as a separate action. Maximum 10 actions.
"""


def _trip_context(plan: dict[str, Any]) -> dict[str, Any]:
    trip = plan.get("trip") or {}
    budget_summary = plan.get("budgetSummary") or {}
    destination = str(trip.get("destination") or "")
    if (plan.get("generationMetadata") or {}).get("catalogueSource") == "OpenStreetMap imported place records":
        catalogue = get_osm_catalog(resolve_destination_key(destination) or "")
    else:
        catalogue = get_attractions(destination)
    days = [
        {
            "day": day.get("day"),
            "attractions": [
                attraction.get("name")
                for attraction in day.get("attractions", [])
                if isinstance(attraction, dict)
            ],
        }
        for day in plan.get("itinerary", [])
    ]
    return {
        "trip": {
            key: trip.get(key)
            for key in (
                "origin",
                "destination",
                "startDate",
                "endDate",
                "travellers",
                "travelMode",
                "travelPace",
                "travelPreferences",
                "mustVisitAttractions",
                "excludedAttractions",
                "relaxedDays",
                "preferredAttractionDays",
                "sightseeingMinutesPerDay",
                "accommodationPreference",
            )
        },
        "planned_budget": budget_summary.get("plannedBudget"),
        "estimated_trip_cost": budget_summary.get("estimatedTotal"),
        "itinerary": days,
        "destination_catalogue": [
            attraction["name"]
            for attraction in catalogue
        ],
        "known_attractions": sorted(
            {
                name
                for day in days
                for name in day["attractions"]
                if isinstance(name, str)
            }
        ),
    }


async def interpret_request(
    question: str,
    plan: dict[str, Any],
    history: list[AssistantMessage],
) -> AssistantInterpretation:
    if not settings.groq_api_key:
        raise AssistantProviderUnavailable("Groq AI is not configured.")

    conversation = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
            + "\nCurrent structured trip context:\n"
            + json.dumps(_trip_context(plan), ensure_ascii=True),
        }
    ]
    conversation.extend(
        {"role": message.role, "content": message.content}
        for message in history[-12:]
    )
    conversation.append({"role": "user", "content": question})
    request_body = {
        "model": settings.groq_model,
        "messages": conversation,
        "temperature": 0,
        "max_completion_tokens": 1600,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "travelmind_assistant_actions",
                "strict": True,
                "schema": _response_schema(),
            },
        },
    }

    try:
        async with httpx.AsyncClient(timeout=settings.groq_timeout_seconds) as client:
            response = await client.post(
                f"{settings.groq_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                json=request_body,
            )
    except httpx.TimeoutException as error:
        raise AssistantProviderTimeout("The AI provider timed out. No trip changes were made.") from error
    except httpx.HTTPError as error:
        raise AssistantProviderUnavailable("The AI provider could not be reached. No trip changes were made.") from error

    if response.status_code == 429:
        raise AssistantProviderRateLimited("The AI provider rate limit was reached. No trip changes were made.")
    if response.status_code >= 500 or response.status_code in {408, 409}:
        raise AssistantProviderUnavailable("The AI provider is temporarily unavailable. No trip changes were made.")
    if response.status_code >= 400:
        raise AssistantProviderUnavailable("The AI provider rejected the request. Check the backend configuration.")

    try:
        content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        return AssistantInterpretation.model_validate(parsed)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as error:
        raise AssistantProviderError("The AI provider returned an invalid structured response. No trip changes were made.") from error


def _response_schema() -> dict[str, Any]:
    nullable = lambda schema: {"anyOf": [schema, {"type": "null"}]}
    action_properties = {
        "kind": {
            "type": "string",
            "enum": [
                "set_budget",
                "set_travel_mode",
                "set_pace",
                "relax_day",
                "set_accommodation",
                "change_preferences",
                "add_attraction",
                "remove_attraction",
                "replace_attraction",
                "move_attraction",
                "set_trip_duration",
                "traveller_needs",
            ],
        },
        "amount": nullable({"type": "number", "exclusiveMinimum": 0}),
        "travel_mode": nullable({"type": "string", "enum": ["bus", "train", "flight"]}),
        "pace": nullable({"type": "string", "enum": ["relaxed", "moderate", "fast"]}),
        "day": nullable({"type": "integer", "minimum": 1, "maximum": 30}),
        "accommodation": nullable({
            "type": "string",
            "enum": ["budget", "guesthouse", "hotel", "resort", "premium"],
        }),
        "preference_operation": nullable({
            "type": "string",
            "enum": ["add", "remove", "replace"],
        }),
        "text": nullable({"type": "string"}),
        "attraction": nullable({"type": "string"}),
        "old_attraction": nullable({"type": "string"}),
        "new_attraction": nullable({"type": "string"}),
        "duration_days": nullable({"type": "integer", "minimum": 1, "maximum": 30}),
    }
    return {
        "type": "object",
        "properties": {
            "reply": {"type": "string"},
            "needs_clarification": {"type": "boolean"},
            "actions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": action_properties,
                    "required": list(action_properties),
                    "additionalProperties": False,
                },
            },
        },
        "required": ["reply", "needs_clarification", "actions"],
        "additionalProperties": False,
    }
