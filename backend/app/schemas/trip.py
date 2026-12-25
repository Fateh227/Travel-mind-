from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class AttractionDayAssignment(BaseModel):
    attractionName: str = Field(min_length=1, max_length=100)
    day: int = Field(ge=1, le=30)


class TripRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    startDate: date
    endDate: date
    travellers: int = Field(ge=1, le=20)
    budget: float | None = Field(default=None, gt=0)
    travelMode: Literal["bus", "train", "flight"] = "flight"
    travelPreferences: str = Field(default="", max_length=200)
    travelPace: Literal["relaxed", "moderate", "fast"] = "moderate"
    mustVisitAttractions: list[str] = Field(default_factory=list, max_length=20)
    excludedAttractions: list[str] = Field(default_factory=list, max_length=50)
    sightseeingMinutesPerDay: int = Field(default=360, ge=60, le=720)
    relaxedDays: list[int] = Field(default_factory=list, max_length=30)
    preferredAttractionDays: list[AttractionDayAssignment] = Field(default_factory=list, max_length=50)
    accommodationPreference: Literal["budget", "guesthouse", "hotel", "resort", "premium"] = "hotel"


class PriceSearchRequest(BaseModel):
    kind: Literal["hotel", "transport"]
    origin: str = Field(default="", max_length=100)
    destination: str = Field(min_length=2, max_length=100)
    checkIn: date
    checkOut: date
    guests: int = Field(ge=1, le=20)
    mode: Literal["bus", "train", "flight"] = "flight"


class AssistantMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


AssistantActionKind = Literal[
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
]


class AssistantAction(BaseModel):
    model_config = {"extra": "forbid"}

    kind: AssistantActionKind
    amount: float | None = Field(default=None, gt=0)
    travel_mode: Literal["bus", "train", "flight"] | None = None
    pace: Literal["relaxed", "moderate", "fast"] | None = None
    day: int | None = Field(default=None, ge=1, le=30)
    accommodation: Literal["budget", "guesthouse", "hotel", "resort", "premium"] | None = None
    preference_operation: Literal["add", "remove", "replace"] | None = None
    text: str | None = Field(default=None, min_length=1, max_length=200)
    attraction: str | None = Field(default=None, min_length=1, max_length=100)
    old_attraction: str | None = Field(default=None, min_length=1, max_length=100)
    new_attraction: str | None = Field(default=None, min_length=1, max_length=100)
    duration_days: int | None = Field(default=None, ge=1, le=30)

    @model_validator(mode="after")
    def validate_action_fields(self):
        required_fields = {
            "set_budget": {"amount"},
            "set_travel_mode": {"travel_mode"},
            "set_pace": {"pace"},
            "relax_day": {"day"},
            "set_accommodation": {"accommodation"},
            "change_preferences": {"preference_operation", "text"},
            "add_attraction": {"attraction"},
            "remove_attraction": {"attraction"},
            "replace_attraction": {"old_attraction", "new_attraction"},
            "move_attraction": {"attraction", "day"},
            "set_trip_duration": {"duration_days"},
            "traveller_needs": {"text"},
        }
        allowed = required_fields[self.kind]
        supplied = {
            name
            for name in allowed
            | {
                "amount",
                "travel_mode",
                "pace",
                "day",
                "accommodation",
                "preference_operation",
                "text",
                "attraction",
                "old_attraction",
                "new_attraction",
                "duration_days",
            }
            if getattr(self, name) is not None
        }
        missing = allowed - supplied
        unexpected = supplied - allowed
        if missing:
            raise ValueError(f"{self.kind} requires: {', '.join(sorted(missing))}.")
        if unexpected:
            raise ValueError(f"{self.kind} does not accept: {', '.join(sorted(unexpected))}.")
        return self


class AssistantInterpretation(BaseModel):
    model_config = {"extra": "forbid"}

    reply: str = Field(min_length=1, max_length=1500)
    needs_clarification: bool = False
    actions: list[AssistantAction] = Field(default_factory=list, max_length=10)


class AssistantRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    plan: dict | None = None
    history: list[AssistantMessage] = Field(default_factory=list, max_length=12)
