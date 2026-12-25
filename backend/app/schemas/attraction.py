from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictInt, StrictStr, field_validator, model_validator


AttractionCategory = Literal[
    "heritage",
    "museum",
    "architecture",
    "viewpoint",
    "market",
    "food",
    "landmark",
    "park",
    "garden",
    "beach",
    "neighborhood",
    "outdoors",
    "waterfront",
]

AttractionRecordType = Literal["place", "area", "experience"]
VerificationStatus = Literal["unverified_editorial", "source_checked", "verified"]
EstimateStatus = Literal["missing", "editorial_estimate", "source_verified"]


class AttractionCoordinates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def validate_coordinate_number(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Coordinates must be numeric.")
        return float(value)


class AttractionRecord(BaseModel):
    """Validated catalogue record; durations are minutes and costs are INR/person."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: StrictStr = Field(min_length=1, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: StrictStr = Field(min_length=1)
    destination: StrictStr = Field(min_length=1)
    record_type: AttractionRecordType
    category: AttractionCategory
    interests: list[StrictStr] = Field(min_length=1)
    description: StrictStr = Field(min_length=1)
    estimated_duration_minutes: StrictInt | None = Field(gt=0)
    duration_status: EstimateStatus
    estimated_cost_per_person: float | None = Field(ge=0, allow_inf_nan=False)
    cost_status: EstimateStatus
    crowd_level: StrictInt | None = Field(default=None, ge=1, le=5)
    suitable_time_of_day: StrictStr | None = None
    coordinates: AttractionCoordinates | None = None
    source: StrictStr = Field(min_length=1)
    source_url: HttpUrl | None = None
    verification_status: VerificationStatus
    last_verified: date | None = None

    @field_validator("interests")
    @classmethod
    def validate_interest_tags(cls, value: list[str]) -> list[str]:
        if any(
            not tag or tag != tag.lower() or not all(
                character.isalnum() or character == "_" for character in tag
            )
            for tag in value
        ):
            raise ValueError("Interest tags must be nonempty lowercase alphanumeric/underscore tags.")
        if len(set(value)) != len(value):
            raise ValueError("Interest tags must be unique.")
        return value

    @field_validator("estimated_cost_per_person", mode="before")
    @classmethod
    def validate_cost_number(cls, value):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Estimated cost must be a number or null.")
        return float(value)

    @field_validator("suitable_time_of_day")
    @classmethod
    def validate_suitable_time(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Suitable time of day must be nonempty when supplied.")
        return value

    @model_validator(mode="after")
    def validate_estimate_and_provenance_consistency(self):
        if (self.estimated_duration_minutes is None) != (self.duration_status == "missing"):
            raise ValueError(
                "Duration status must be 'missing' exactly when duration is unknown."
            )
        if (self.estimated_cost_per_person is None) != (self.cost_status == "missing"):
            raise ValueError(
                "Cost status must be 'missing' exactly when cost is unknown."
            )
        if self.last_verified is not None and self.source_url is None:
            raise ValueError("A verification date requires a source URL.")
        if self.verification_status in {"source_checked", "verified"}:
            if self.source_url is None or self.last_verified is None:
                raise ValueError(
                    "Source-checked and verified records require a source URL and verification date."
                )
        if self.verification_status == "unverified_editorial":
            if self.duration_status == "source_verified" or self.cost_status == "source_verified":
                raise ValueError(
                    "Source-verified estimates require a source-checked or verified record."
                )
        return self
