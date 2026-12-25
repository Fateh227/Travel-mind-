from copy import deepcopy
from datetime import date, timedelta
import re

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.trip import AssistantAction, AssistantRequest, TripRequest
from app.services.attractions import get_attractions, resolve_destination_key
from app.services.groq_assistant import (
    AssistantProviderError,
    interpret_request,
)
from app.services.planning import build_trip_response
from app.services.osm_catalog import get_osm_catalog

router = APIRouter()

FALLBACK_EXAMPLES = [
    "Make this trip cheaper",
    "Make the trip more relaxed",
    "Add more sightseeing",
    "Focus more on heritage attractions",
    "Focus more on nature",
]


def _append_preference(existing: str, value: str) -> str:
    terms = existing.lower()
    if value.lower() in terms:
        return existing
    return f"{existing}, {value}".strip(", ")


def _current_trip(plan: dict) -> TripRequest:
    trip_data = dict(plan.get("trip") or {})
    budget_summary = plan.get("budgetSummary") or {}
    trip_data["budget"] = budget_summary.get(
        "plannedBudget", trip_data.get("budget")
    )
    try:
        return TripRequest.model_validate(trip_data)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors()) from error


def _find_catalogue_attraction(destination: str, phrase: str, plan: dict | None = None) -> str | None:
    normalized_phrase = " ".join(phrase.lower().split())
    use_osm = (plan or {}).get("generationMetadata", {}).get("catalogueSource") == "OpenStreetMap imported place records"
    for attraction in _available_catalogue(destination, use_osm=use_osm):
        name = attraction["name"]
        if normalized_phrase in {
            " ".join(name.lower().split()),
            " ".join(attraction["id"].replace("-", " ").lower().split()),
        }:
            return name
    return None


def _available_catalogue(destination: str, *, use_osm: bool = False) -> list[dict]:
    destination_key = resolve_destination_key(destination)
    if use_osm and destination_key:
        imported = get_osm_catalog(destination_key)
        if imported:
            return imported
    return get_attractions(destination)


def _legacy_assistant_chat(payload: AssistantRequest):
    question = payload.question.strip()
    normalized = question.lower()
    supplied_plan = deepcopy(payload.plan) if payload.plan else None
    if not supplied_plan or not supplied_plan.get("trip"):
        return {
            "answer": "Send the current structured trip plan with your message so I can safely explain or update it.",
            "changed": False,
            "action": "answer",
            "updatedPlan": None,
            "source": "rule_based",
        }

    trip = _current_trip(supplied_plan)
    original_trip = trip
    action = "answer"
    answer = ""

    information_request = normalized.startswith(("what ", "why ", "how ", "show ", "explain ", "tell me about "))
    if information_request and any(word in normalized for word in ("budget", "cost", "cheaper")):
        estimate = supplied_plan.get("budgetSummary", {}).get("estimatedTotal")
        if isinstance(estimate, (float, int)):
            answer = f"The estimated total for {trip.travellers} traveller(s) is ₹{estimate:,.0f}."
        else:
            answer = "The current plan has no estimated total."
        if trip.budget is not None:
            answer += f" Your stated budget is ₹{trip.budget:,.0f}."
        return {"answer": answer, "action": "explain_budget", "changed": False, "updatedPlan": None, "source": "rule_based"}
    if information_request and any(word in normalized for word in ("schedule", "itinerary")):
        days = [f"Day {day['day']}: " + (", ".join(day.get("activities", [])) or "Flexible time")
                for day in supplied_plan.get("itinerary", [])]
        return {"answer": f"{trip.destination}. " + " · ".join(days), "action": "explain_schedule",
                "changed": False, "updatedPlan": None, "source": "rule_based"}
    if any(phrase in normalized for phrase in ("make this trip cheaper", "cheaper", "reduce estimated costs", "reduce costs")):
        action = "lower_accommodation_cost"
        if trip.accommodationPreference == "budget":
            return {
                "answer": "This trip already uses the lowest accommodation tier in the estimate model; no change was made.",
                "changed": False,
                "action": action,
                "updatedPlan": None,
                "source": "rule_based",
            }
        trip = trip.model_copy(update={"accommodationPreference": "budget"})
        answer = "Changed the accommodation tier to budget and regenerated the itinerary. The cost estimate and catalogue-backed validation were recalculated."
    elif any(phrase in normalized for phrase in ("add more sightseeing", "more sightseeing", "more activities", "pack more")):
        action = "increase_sightseeing"
        if trip.travelPace == "fast":
            return {"answer": "This trip already uses the fastest supported sightseeing pace; no change was made.", "changed": False, "action": action, "updatedPlan": None, "source": "rule_based"}
        trip = trip.model_copy(update={"travelPace": "fast"})
        answer = "Changed the sightseeing pace to fast and regenerated the itinerary. The planner still enforces its daily limits."
    elif any(phrase in normalized for phrase in ("relax the schedule", "make the trip more relaxed", "make this trip more relaxed", "reduce the number of activities", "fewer activities", "slow the trip")):
        action = "reduce_sightseeing"
        if trip.travelPace == "relaxed":
            return {"answer": "This trip already uses the relaxed sightseeing pace; no change was made.", "changed": False, "action": action, "updatedPlan": None, "source": "rule_based"}
        trip = trip.model_copy(update={"travelPace": "relaxed"})
        answer = "Changed the sightseeing pace to relaxed and regenerated the itinerary with fewer suggested activities."
    elif any(phrase in normalized for phrase in ("focus on nature", "focus more on nature", "prioritize nature", "prioritise nature")):
        action = "prioritize_nature"
        trip = trip.model_copy(update={"travelPreferences": _append_preference(trip.travelPreferences, "nature")})
        answer = "Added nature to the trip interests and regenerated the itinerary using the destination catalogue."
    elif "avoid crowded" in normalized or "avoid crowds" in normalized:
        action = "avoid_crowds"
        return {
            "answer": "No change was made: the current catalogue has no verified crowd-level data, so I cannot rank or exclude attractions by crowding.",
            "changed": False,
            "action": action,
            "updatedPlan": None,
            "source": "rule_based",
        }
    elif "second day" in normalized and any(word in normalized for word in ("relaxed", "relax", "slower")):
        action = "relax_second_day"
        if (trip.endDate - trip.startDate).days < 1:
            return {
                "answer": "No change was made because this trip has no second day.",
                "changed": False,
                "action": action,
                "updatedPlan": None,
                "source": "rule_based",
            }
        relaxed_days = sorted(set(trip.relaxedDays + [2]))
        trip = trip.model_copy(update={"relaxedDays": relaxed_days})
        answer = "Reduced day 2 to one suggested activity and regenerated the plan. This is a lower activity count, not a verified relaxed schedule: durations, opening hours, and travel times remain unchecked."
    elif ("prioritize heritage" in normalized or "prioritise heritage" in normalized) or (
        "heritage" in normalized and ("add" in normalized or "more" in normalized or "priorit" in normalized)
    ):
        action = "prioritize_heritage"
        trip = trip.model_copy(
            update={"travelPreferences": _append_preference(trip.travelPreferences, "heritage")}
        )
        answer = "Added heritage to the trip interests and regenerated the itinerary using the destination catalogue."
    elif ("cafe" in normalized or "café" in normalized) and ("food" in normalized or "experience" in normalized):
        action = "add_cafe_food_interests"
        trip = trip.model_copy(
            update={
                "travelPreferences": _append_preference(
                    trip.travelPreferences, "cafes food"
                )
            }
        )
        answer = "Added cafés and food to the trip interests and regenerated the itinerary using catalogue interest tags."
    elif "most expensive activity" in normalized and ("free" in normalized or "replace" in normalized):
        action = "replace_expensive_activity"
        return {
            "answer": "No change was made: attraction costs are missing in the catalogue, so I cannot identify the most expensive activity or verify a free alternative.",
            "changed": False,
            "action": action,
            "updatedPlan": None,
            "source": "rule_based",
        }
    elif normalized.startswith("remove ") or normalized.startswith("remove the "):
        action = "remove_attraction"
        match = re.match(r"remove\s+(?:the\s+)?(.+?)[.!?]*$", question, re.IGNORECASE)
        requested = match.group(1).strip() if match else ""
        attraction_name = _find_catalogue_attraction(trip.destination, requested, supplied_plan)
        if not attraction_name:
            return {
                "answer": "No change was made: I could not match that request to a named attraction in the current destination catalogue.",
                "changed": False,
                "action": action,
                "updatedPlan": None,
                "source": "rule_based",
            }
        excluded = list(trip.excludedAttractions)
        if attraction_name in excluded:
            return {
                "answer": f"{attraction_name} is already excluded; no change was made.",
                "changed": False,
                "action": action,
                "updatedPlan": None,
                "source": "rule_based",
            }
        trip = trip.model_copy(
            update={
                "excludedAttractions": excluded + [attraction_name],
                "mustVisitAttractions": [
                    item
                    for item in trip.mustVisitAttractions
                    if item.lower() != attraction_name.lower()
                ],
            }
        )
        answer = f"Excluded {attraction_name} and regenerated the itinerary. The updated schedule and estimate were recalculated."
    elif normalized.startswith("include ") or "must-visit" in normalized or "must visit" in normalized:
        action = "include_must_visit"
        phrase = normalized.replace("must-visit", "").replace("must visit", "").strip()
        phrase = re.sub(r"^(include|add|as a)\s+", "", phrase).strip(" .!?")
        attraction_name = _find_catalogue_attraction(trip.destination, phrase, supplied_plan)
        if not attraction_name:
            return {
                "answer": "No change was made: I could not match that request to a named attraction in the current destination catalogue.",
                "changed": False,
                "action": action,
                "updatedPlan": None,
                "source": "rule_based",
            }
        must_visits = list(trip.mustVisitAttractions)
        if attraction_name not in must_visits:
            must_visits.append(attraction_name)
        trip = trip.model_copy(update={"mustVisitAttractions": must_visits})
        answer = f"Marked {attraction_name} as a must-visit and regenerated the itinerary. The validator reports if it cannot fit or is excluded."
    elif "replace" in normalized and " with " in normalized:
        action = "replace_attraction"
        before, after = normalized.split(" with ", 1)
        old_phrase = re.sub(r"^.*replace\s+", "", before).strip()
        new_phrase = after.strip(" .!?")
        old_name = _find_catalogue_attraction(trip.destination, old_phrase, supplied_plan)
        new_name = _find_catalogue_attraction(trip.destination, new_phrase, supplied_plan)
        if not old_name or not new_name:
            return {
                "answer": "No change was made: both the existing and replacement attractions must match named catalogue entries.",
                "changed": False,
                "action": action,
                "updatedPlan": None,
                "source": "rule_based",
            }
        trip = trip.model_copy(
            update={
                "excludedAttractions": list(trip.excludedAttractions) + [old_name],
                "mustVisitAttractions": list(trip.mustVisitAttractions) + [new_name],
            }
        )
        answer = f"Replaced {old_name} with {new_name} and regenerated the plan. Known budget and catalogue-backed validation were recalculated."
    elif information_request and any(word in normalized for word in ("selected", "attraction", "recommended")):
        action = "explain_selection"
        reasons = [
            f"{attraction['name']}: {' '.join(attraction.get('selectionReasons') or [])}"
            for day in supplied_plan.get("itinerary", [])
            for attraction in day.get("attractions", [])
        ]
        answer = "Selection reasons are derived from the supplied interest tags, pace, and must-visit preferences. " + (
            " ".join(reasons) if reasons else "No catalogue attractions were selected."
        )
        return {
            "answer": answer,
            "changed": False,
            "action": action,
            "updatedPlan": None,
            "source": "rule_based",
        }
    else:
        return {
            "answer": "I could not map that request to a supported structured planner action. No changes were made.",
            "changed": False,
            "action": "unsupported",
            "updatedPlan": None,
            "source": "rule_based",
        }

    if trip == original_trip:
        return {"answer": "Your trip already includes that preference.", "changed": False,
                "updatedPlan": None, "action": action, "source": "rule_based"}
    updated_plan = build_trip_response(trip)
    return {
        "answer": answer,
        "changed": True,
        "action": action,
        "updatedPlan": updated_plan,
        "source": "rule_based",
        "recalculated": True,
        "validation": {
            "budgetRecalculated": True,
            "scheduleStatus": updated_plan["scheduleValidation"]["status"],
            "constraintsRevalidated": True,
        },
    }


def _legacy_assistant_response(payload: AssistantRequest) -> dict:
    result = _legacy_assistant_chat(payload)
    if not result.get("changed") and result.get("updatedPlan") is None:
        result["suggestedRequests"] = FALLBACK_EXAMPLES
    return result


def _normalized(value: str) -> str:
    return " ".join(value.lower().split())


def _catalogue_name(destination: str, requested: str, plan: dict | None = None) -> str | None:
    normalized = _normalized(requested)
    if not normalized:
        return None
    use_osm = (plan or {}).get("generationMetadata", {}).get("catalogueSource") == "OpenStreetMap imported place records"
    for attraction in _available_catalogue(destination, use_osm=use_osm):
        if normalized in {
            _normalized(attraction["name"]),
            _normalized(attraction["id"].replace("-", " ")),
        }:
            return attraction["name"]
    return None


def _action_value(action: AssistantAction, field: str):
    value = getattr(action, field)
    if value is None or value == "":
        raise ValueError(f"Required value '{field}' was not provided.")
    return value


def _apply_action(
    trip: TripRequest,
    action: AssistantAction,
    plan: dict,
) -> tuple[TripRequest, str, str]:
    values = trip.model_dump(mode="json")
    kind = action.kind
    if kind == "set_budget":
        values["budget"] = _action_value(action, "amount")
        return TripRequest.model_validate(values), f"Set trip budget to ₹{values['budget']:,.0f}", "budget"
    if kind == "set_travel_mode":
        values["travelMode"] = _action_value(action, "travel_mode")
        return TripRequest.model_validate(values), f"Changed travel mode to {values['travelMode']}", "travel_mode"
    if kind == "set_pace":
        values["travelPace"] = _action_value(action, "pace")
        return TripRequest.model_validate(values), f"Set pace to {values['travelPace']}", "pace"
    if kind == "relax_day":
        day = _action_value(action, "day")
        days = (trip.endDate - trip.startDate).days + 1
        if day > days:
            raise ValueError(f"Day {day} is outside this {days}-day trip.")
        values["relaxedDays"] = sorted(set(values["relaxedDays"] + [day]))
        return TripRequest.model_validate(values), f"Marked day {day} as relaxed", f"relaxed_day:{day}"
    if kind == "set_accommodation":
        values["accommodationPreference"] = _action_value(action, "accommodation")
        return TripRequest.model_validate(values), f"Changed accommodation to {values['accommodationPreference']}", "accommodation"
    if kind == "change_preferences":
        operation = _action_value(action, "preference_operation")
        text = str(_action_value(action, "text")).strip()
        current = values["travelPreferences"].strip()
        if operation == "replace":
            values["travelPreferences"] = text
        elif operation == "add":
            if _normalized(text) in _normalized(current):
                raise ValueError(f"Preference '{text}' is already present.")
            values["travelPreferences"] = f"{current}, {text}".strip(", ")
        else:
            parts = [part.strip() for part in current.replace(";", ",").split(",") if part.strip()]
            remaining = [part for part in parts if _normalized(part) != _normalized(text)]
            if len(remaining) == len(parts):
                raise ValueError(f"Could not find preference '{text}' to remove.")
            values["travelPreferences"] = ", ".join(remaining)
        return TripRequest.model_validate(values), f"Updated preferences ({operation}: {text})", f"preference:{_normalized(text)}"
    if kind in {"add_attraction", "remove_attraction"}:
        requested = _action_value(action, "attraction")
        name = _catalogue_name(trip.destination, requested, plan)
        if name is None:
            raise ValueError(f"'{requested}' is not in the destination catalogue.")
        must_visits = values["mustVisitAttractions"]
        exclusions = values["excludedAttractions"]
        if kind == "add_attraction":
            if any(_normalized(item) == _normalized(name) for item in exclusions):
                raise ValueError(f"{name} is excluded; remove that exclusion before adding it.")
            if any(_normalized(item) == _normalized(name) for item in must_visits):
                raise ValueError(f"{name} is already a must-visit.")
            values["mustVisitAttractions"] = must_visits + [name]
            return TripRequest.model_validate(values), f"Added {name} as a must-visit", f"attraction:{_normalized(name)}"
        values["excludedAttractions"] = exclusions + [name]
        values["mustVisitAttractions"] = [
            item for item in must_visits if _normalized(item) != _normalized(name)
        ]
        values["preferredAttractionDays"] = [
            item for item in values["preferredAttractionDays"]
            if _normalized(item["attractionName"]) != _normalized(name)
        ]
        return TripRequest.model_validate(values), f"Removed {name} from the plan", f"attraction:{_normalized(name)}"
    if kind == "replace_attraction":
        old_requested = _action_value(action, "old_attraction")
        new_requested = _action_value(action, "new_attraction")
        old_name = _catalogue_name(trip.destination, old_requested, plan)
        new_name = _catalogue_name(trip.destination, new_requested, plan)
        if old_name is None or new_name is None:
            raise ValueError("Both attractions must match entries in the destination catalogue.")
        if _normalized(old_name) == _normalized(new_name):
            raise ValueError("The replacement attraction must differ from the current attraction.")
        if any(
            _normalized(item) == _normalized(new_name)
            for item in values["excludedAttractions"]
        ):
            raise ValueError(f"{new_name} is excluded; remove that exclusion before replacing it.")
        values["excludedAttractions"] = values["excludedAttractions"] + [old_name]
        values["mustVisitAttractions"] = [
            item for item in values["mustVisitAttractions"]
            if _normalized(item) != _normalized(old_name)
        ]
        if not any(_normalized(item) == _normalized(new_name) for item in values["mustVisitAttractions"]):
            values["mustVisitAttractions"].append(new_name)
        return TripRequest.model_validate(values), f"Replaced {old_name} with {new_name}", f"attraction:{_normalized(old_name)}"
    if kind == "move_attraction":
        requested = _action_value(action, "attraction")
        name = _catalogue_name(trip.destination, requested, plan)
        day = _action_value(action, "day")
        days = (trip.endDate - trip.startDate).days + 1
        if day > days:
            raise ValueError(f"Day {day} is outside this {days}-day trip.")
        selected_days = {
            _normalized(attraction.get("name", "")): entry.get("day")
            for entry in plan.get("itinerary", [])
            for attraction in entry.get("attractions", [])
            if isinstance(attraction, dict)
        }
        selected_day = selected_days.get(_normalized(name or ""))
        if name is None or _normalized(name) not in selected_days:
            raise ValueError(f"'{requested}' is not currently selected in this itinerary.")
        if selected_day == day:
            raise ValueError(f"{name} is already scheduled on day {day}.")
        if any(
            _normalized(item["attractionName"]) == _normalized(name)
            for item in values["preferredAttractionDays"]
        ):
            values["preferredAttractionDays"] = [
                item for item in values["preferredAttractionDays"]
                if _normalized(item["attractionName"]) != _normalized(name)
            ]
        values["preferredAttractionDays"].append({"attractionName": name, "day": day})
        return TripRequest.model_validate(values), f"Moved {name} to day {day}", f"attraction:{_normalized(name)}"
    if kind == "set_trip_duration":
        duration = _action_value(action, "duration_days")
        if (trip.startDate - date.today()).days < 0:
            raise ValueError("Cannot change duration because this trip starts in the past.")
        if any(day > duration for day in trip.relaxedDays):
            raise ValueError("The new duration would remove a day marked as relaxed; adjust that request first.")
        if any(assignment.day > duration for assignment in trip.preferredAttractionDays):
            raise ValueError("The new duration would remove an attraction's requested day; adjust that move first.")
        values["endDate"] = (trip.startDate + timedelta(days=duration - 1)).isoformat()
        return TripRequest.model_validate(values), f"Set trip duration to {duration} days", "trip_duration"
    if kind == "traveller_needs":
        text = str(_action_value(action, "text")).strip()
        values["travelPreferences"] = _append_preference(
            values["travelPreferences"], f"traveller needs: {text}"
        )
        lowered = text.lower()
        if any(term in lowered for term in ("elderly", "older adult", "senior", "less tiring", "mobility")):
            values["travelPace"] = "relaxed"
        return (
            TripRequest.model_validate(values),
            f"Recorded traveller needs: {text}; accessibility and suitability are not verified by the catalogue",
            f"traveller_needs:{_normalized(text)}",
        )
    raise ValueError(f"Unsupported action '{kind}'.")


def _action_results_answer(
    applied: list[dict],
    rejected: list[dict],
    *,
    updated_plan: dict | None = None,
    needs_clarification: bool = False,
) -> str:
    parts = []
    if applied:
        parts.append("Applied: " + "; ".join(change["summary"] for change in applied))
    if rejected:
        parts.append(
            "Not applied: "
            + "; ".join(
                f"{item['kind']}: {item['reason'].rstrip('.')}" for item in rejected
            )
        )
    if updated_plan and any(
        change["kind"] in {"set_budget", "set_accommodation"}
        for change in applied
    ):
        budget_summary = updated_plan.get("budgetSummary") or {}
        planned = budget_summary.get("plannedBudget")
        estimated = budget_summary.get("estimatedTotal")
        if estimated is not None:
            budget_result = f"Estimated trip cost: ₹{estimated:,.0f}"
            if planned is not None:
                budget_result += f"; planned budget: ₹{planned:,.0f}"
            warning = budget_summary.get("warning")
            if warning:
                budget_result += f". {warning.rstrip('.')}"
            parts.append("Recalculated budget: " + budget_result)
    if updated_plan:
        missing_must_visits = [
            status for status in updated_plan.get("generationMetadata", {}).get(
                "mustVisitStatus", []
            )
            if status.get("status") != "included"
        ]
        if missing_must_visits:
            parts.append(
                "Must-visit constraint: "
                + "; ".join(
                    f"{status['name']} was not included"
                    + (
                        f" ({status['reason']})"
                        if status.get("reason")
                        else ""
                    )
                    for status in missing_must_visits
                )
            )
    if needs_clarification:
        parts.append(
            "One separate part still needs clarification. "
            "What specific remaining change would you like me to make?"
        )
    return "Trip update results. " + (
        ". ".join(parts) + "." if parts else "No trip changes were made."
    )


@router.post("/api/assistant/chat")
async def assistant_chat(payload: AssistantRequest):
    supplied_plan = deepcopy(payload.plan) if payload.plan else None
    if not supplied_plan or not supplied_plan.get("trip"):
        return {
            "answer": "Send the current structured trip plan with your message so I can safely explain or update it.",
            "changed": False,
            "action": "answer",
            "updatedPlan": None,
            "source": "rule_based",
            "aiAvailable": bool(settings.groq_api_key),
            "actionsApplied": [],
            "actionsRejected": [],
        }

    if not settings.groq_api_key:
        result = _legacy_assistant_response(payload)
        result["aiAvailable"] = False
        result["mode"] = "rule_based_fallback"
        result["actionsApplied"] = (
            [{"kind": result["action"], "summary": result["answer"]}]
            if result.get("changed")
            else []
        )
        result["actionsRejected"] = []
        return result

    try:
        interpretation = await interpret_request(
            payload.question.strip(),
            supplied_plan,
            payload.history,
        )
    except AssistantProviderError as error:
        # Keep the examiner/demo path usable during a temporary provider outage.
        # The existing local interpreter remains deliberately limited and is
        # labelled as fallback output; it never impersonates a Groq response.
        result = _legacy_assistant_response(payload)
        provider_message = str(error).replace(" No trip changes were made.", "").strip()
        result["answer"] = (
            f"Groq AI is temporarily unavailable ({provider_message}). "
            "Used the local rule-based fallback. "
            + result["answer"]
        )
        result["aiAvailable"] = False
        result["mode"] = "provider_unavailable_fallback"
        result["providerFallback"] = True
        result["providerError"] = provider_message
        result["actionsApplied"] = (
            [{"kind": result["action"], "summary": result["answer"]}]
            if result.get("changed")
            else []
        )
        result["actionsRejected"] = []
        return result

    if not interpretation.actions:
        return {
            "answer": interpretation.reply,
            "changed": False,
            "action": "clarification" if interpretation.needs_clarification else "answer",
            "updatedPlan": None,
            "source": "groq",
            "aiAvailable": True,
            "actionsApplied": [],
            "actionsRejected": [],
            "needsClarification": interpretation.needs_clarification,
        }

    trip = _current_trip(supplied_plan)
    applied = []
    rejected = []
    move_requests = []
    seen_targets: set[str] = set()
    for action in interpretation.actions:
        try:
            previous_trip = trip
            candidate, summary, conflict_key = _apply_action(trip, action, supplied_plan)
            if conflict_key in seen_targets:
                raise ValueError("Conflicting or duplicate change was requested in the same message.")
            if candidate.model_dump() == trip.model_dump():
                raise ValueError("That change is already present; the trip was not modified.")
            seen_targets.add(conflict_key)
            trip = candidate
            change = {"kind": action.kind, "summary": summary}
            applied.append(change)
            if action.kind == "move_attraction":
                name = _catalogue_name(trip.destination, action.attraction or "", supplied_plan)
                move_requests.append({
                    "change": change,
                    "name": name,
                    "day": action.day,
                    "previous_assignments": [
                        assignment.model_dump(mode="json")
                        for assignment in previous_trip.preferredAttractionDays
                        if name and _normalized(assignment.attractionName) == _normalized(name)
                    ],
                })
        except (ValueError, ValidationError) as error:
            rejected.append({"kind": action.kind, "reason": str(error)})

    if not applied:
        return {
            "answer": _action_results_answer(
                applied, rejected,
                needs_clarification=interpretation.needs_clarification,
            ),
            "changed": False,
            "action": (
                "clarification"
                if interpretation.needs_clarification
                else "rejected"
            ),
            "updatedPlan": None,
            "source": "groq",
            "aiAvailable": True,
            "actionsApplied": [],
            "actionsRejected": rejected,
            "needsClarification": interpretation.needs_clarification,
        }

    updated_plan = build_trip_response(trip)
    while True:
        failed_move = None
        for move in move_requests:
            if move["change"] not in applied:
                continue
            actual_day = next(
                (
                    entry.get("day")
                    for entry in updated_plan.get("itinerary", [])
                    if any(
                        _normalized(
                            attraction.get("name", "")
                            if isinstance(attraction, dict)
                            else attraction
                        ) == _normalized(move["name"])
                        for attraction in entry.get("attractions", entry.get("activities", []))
                    )
                ),
                None,
            )
            if actual_day != move["day"]:
                failed_move = move
                break
        if failed_move is None:
            break
        trip_values = trip.model_dump(mode="json")
        trip_values["preferredAttractionDays"] = [
            assignment
            for assignment in trip_values["preferredAttractionDays"]
            if _normalized(assignment["attractionName"]) != _normalized(failed_move["name"])
        ] + failed_move["previous_assignments"]
        trip = TripRequest.model_validate(trip_values)
        applied.remove(failed_move["change"])
        rejected.append({
            "kind": "move_attraction",
            "reason": (
                f"Could not move {failed_move['name']} to day {failed_move['day']} "
                "within the planner's constraints; the previous assignment was preserved."
            ),
        })
        updated_plan = build_trip_response(trip)

    if not applied:
        return {
            "answer": _action_results_answer(
                applied, rejected,
                needs_clarification=interpretation.needs_clarification,
            ),
            "changed": False,
            "action": (
                "clarification"
                if interpretation.needs_clarification
                else "rejected"
            ),
            "updatedPlan": None,
            "source": "groq",
            "aiAvailable": True,
            "actionsApplied": [],
            "actionsRejected": rejected,
            "needsClarification": interpretation.needs_clarification,
        }

    for change in applied:
        if change["kind"] not in {"add_attraction", "replace_attraction"}:
            continue
        match = next(
            (
                status for status in updated_plan["generationMetadata"].get("mustVisitStatus", [])
                if status["name"].lower() in change["summary"].lower()
            ),
            None,
        )
        if match and match["status"] != "included":
            rejected.append({
                "kind": change["kind"],
                "reason": f"Must-visit was not fulfilled: {match.get('reason', 'planner constraints prevented inclusion')}.",
            })

    return {
        "answer": _action_results_answer(
            applied,
            rejected,
            updated_plan=updated_plan,
            needs_clarification=interpretation.needs_clarification,
        ),
        "changed": True,
        "action": "apply_modifications",
        "updatedPlan": updated_plan,
        "source": "groq",
        "aiAvailable": True,
        "actionsApplied": applied,
        "actionsRejected": rejected,
        "needsClarification": interpretation.needs_clarification,
        "recalculated": True,
        "validation": {
            "budgetRecalculated": True,
            "scheduleStatus": updated_plan["scheduleValidation"]["status"],
            "constraintsRevalidated": True,
        },
    }
