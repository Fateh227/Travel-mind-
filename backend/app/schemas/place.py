from datetime import datetime, timezone
from enum import StrEnum
import re

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StrictBool,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)


class TourismCategory(StrEnum):
    HOTEL = "hotel"
    RELIGIOUS_TEMPLE = "religious_temple"
    HISTORIC_MONUMENT = "historic_monument"
    FORT_PALACE = "fort_palace"
    MUSEUM = "museum"
    NATURE = "nature"
    MOUNTAIN_HILL = "mountain_hill"
    BEACH_COASTAL = "beach_coastal"
    LAKE_WATERFALL = "lake_waterfall"
    PARK_GARDEN = "park_garden"
    WILDLIFE_NATIONAL_PARK = "wildlife_national_park"
    VIEWPOINT = "viewpoint"
    TREKKING_ADVENTURE = "trekking_adventure"
    MARKET_SHOPPING = "market_shopping"
    RESTAURANT = "restaurant"
    CAFE = "cafe"
    EXPERIENCE_ACTIVITY = "experience_activity"
    OTHER_TOURISM = "other_tourism"


class ProvenanceKind(StrEnum):
    OPENSTREETMAP = "openstreetmap"
    OFFICIAL = "official"
    INSTITUTIONAL = "institutional"
    EDITORIAL = "editorial"
    OTHER = "other"


class PlaceRecordType(StrEnum):
    PLACE = "place"
    AREA = "area"
    EXPERIENCE = "experience"


class PlaceProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_name: StrictStr = Field(min_length=1, max_length=100)
    source_identifier: StrictStr = Field(min_length=1, max_length=200)
    kind: ProvenanceKind
    source_url: HttpUrl | None = None
    license: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    attribution: StrictStr | None = Field(default=None, min_length=1, max_length=500)
    imported_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_updated_at: datetime | None = None

    @field_validator("imported_at", "source_updated_at")
    @classmethod
    def require_timezone_aware_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Provenance timestamps must include a timezone.")
        return value


class PlaceRecord(BaseModel):
    """Unified place record; costs use the explicitly supplied currency."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: StrictStr = Field(min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$")
    name: StrictStr = Field(min_length=1, max_length=300)
    alternate_names: list[StrictStr] = Field(default_factory=list, max_length=50)
    state: StrictStr | None = Field(default=None, min_length=1, max_length=150)
    city: StrictStr | None = Field(default=None, min_length=1, max_length=150)
    district: StrictStr | None = Field(default=None, min_length=1, max_length=150)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    raw_tags: dict[StrictStr, StrictStr] = Field(default_factory=dict, max_length=200)
    category: TourismCategory
    subcategory: StrictStr | None = Field(default=None, min_length=1, max_length=100)
    record_type: PlaceRecordType | None = None
    tourism_relevance: StrictBool | None = None
    description: StrictStr | None = Field(default=None, min_length=1, max_length=2000)
    description_source_url: HttpUrl | None = None
    provenance: PlaceProvenance
    visit_duration_minutes: StrictInt | None = Field(default=None, gt=0, le=10080)
    estimated_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    estimated_cost_currency: StrictStr | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    opening_hours: StrictStr | None = Field(default=None, min_length=1, max_length=500)
    website: HttpUrl | None = None
    contact_phone: StrictStr | None = Field(default=None, min_length=1, max_length=100)
    active: StrictBool = True
    discoverable: StrictBool = True
    quality_flags: list[StrictStr] = Field(default_factory=list, max_length=50)

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def reject_boolean_coordinates(cls, value):
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float))
        ):
            raise ValueError("Coordinates must be numeric, not boolean.")
        return value

    @field_validator("estimated_cost", mode="before")
    @classmethod
    def reject_boolean_cost(cls, value):
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float))
        ):
            raise ValueError("Estimated cost must be numeric, not boolean.")
        return value

    @field_validator("alternate_names")
    @classmethod
    def validate_alternate_names(cls, values: list[str]) -> list[str]:
        normalized = [value.casefold() for value in values]
        if any(not value for value in values):
            raise ValueError("Alternate names must be nonempty.")
        if len(set(normalized)) != len(normalized):
            raise ValueError("Alternate names must be unique, ignoring case.")
        return values

    @field_validator("quality_flags")
    @classmethod
    def validate_quality_flags(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("Quality flags must be nonempty.")
        return values

    @field_validator("raw_tags")
    @classmethod
    def validate_raw_tags(cls, values: dict[str, str]) -> dict[str, str]:
        if any(not key.strip() or not value.strip() for key, value in values.items()):
            raise ValueError("Raw tag keys and values must be nonempty.")
        return values

    @field_validator("estimated_cost_currency")
    @classmethod
    def validate_currency_code(cls, value: str | None) -> str | None:
        if value is not None and re.fullmatch(r"[A-Z]{3}", value) is None:
            raise ValueError("Currency must be a three-letter uppercase code.")
        return value

    @model_validator(mode="after")
    def validate_related_fields(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be supplied together.")
        if self.description is not None and self.description_source_url is None:
            raise ValueError("A description requires a source URL.")
        if self.description is None and self.description_source_url is not None:
            raise ValueError("A description source URL requires a description.")
        if (self.estimated_cost is None) != (self.estimated_cost_currency is None):
            raise ValueError("Estimated cost and currency must be supplied together.")
        return self


class PlaceQualityReport(BaseModel):
    completeness: float = Field(ge=0, le=1)
    missing_optional_fields: list[str]
    flags: list[str]


def assess_place_quality(place: PlaceRecord) -> PlaceQualityReport:
    optional_fields = (
        "alternate_names",
        "state",
        "city",
        "district",
        "latitude",
        "raw_tags",
        "description",
        "description_source_url",
        "subcategory",
        "record_type",
        "tourism_relevance",
        "visit_duration_minutes",
        "estimated_cost",
        "estimated_cost_currency",
        "opening_hours",
        "website",
        "provenance.source_url",
        "provenance.license",
        "provenance.attribution",
        "provenance.source_updated_at",
    )
    missing: list[str] = []
    for field_name in optional_fields:
        value: object = place
        for component in field_name.split("."):
            value = getattr(value, component)
        if value is None or value == [] or value == {}:
            missing.append(field_name)
    return PlaceQualityReport(
        completeness=round((len(optional_fields) - len(missing)) / len(optional_fields), 3),
        missing_optional_fields=missing,
        flags=[f"missing:{field_name}" for field_name in missing],
    )
