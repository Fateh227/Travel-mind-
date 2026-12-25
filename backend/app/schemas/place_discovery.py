from datetime import date, datetime
from pydantic import BaseModel, Field, HttpUrl

from app.schemas.place import (
    PlaceQualityReport,
    PlaceRecord,
    PlaceRecordType,
    TourismCategory,
    assess_place_quality,
)


class PlaceSourceSummary(BaseModel):
    source_name: str
    attribution: str | None
    source_url: HttpUrl | None
    imported_at: datetime
    source_updated_at: datetime | None


class PlaceSummary(BaseModel):
    id: str
    name: str
    alternate_names: list[str]
    state: str | None
    city: str | None
    district: str | None
    latitude: float | None
    longitude: float | None
    category: TourismCategory
    subcategory: str | None
    record_type: PlaceRecordType | None
    quality_completeness: float = Field(ge=0, le=1)
    source: PlaceSourceSummary

    @classmethod
    def from_place(cls, place: PlaceRecord) -> "PlaceSummary":
        return cls(
            id=place.id,
            name=place.name,
            alternate_names=place.alternate_names,
            state=place.state,
            city=place.city,
            district=place.district,
            latitude=place.latitude,
            longitude=place.longitude,
            category=place.category,
            subcategory=place.subcategory,
            record_type=place.record_type,
            quality_completeness=assess_place_quality(place).completeness,
            source=PlaceSourceSummary(
                source_name=place.provenance.source_name,
                attribution=place.provenance.attribution,
                source_url=place.provenance.source_url,
                imported_at=place.provenance.imported_at,
                source_updated_at=place.provenance.source_updated_at,
            ),
        )


class PlaceDetail(PlaceSummary):
    description: str | None
    opening_hours: str | None
    website: HttpUrl | None
    contact_phone: str | None
    source_identifier: str
    license: str | None

    @classmethod
    def from_place(cls, place: PlaceRecord) -> "PlaceDetail":
        return cls(
            **PlaceSummary.from_place(place).model_dump(),
            description=place.description,
            opening_hours=place.opening_hours,
            website=place.website,
            contact_phone=place.contact_phone,
            source_identifier=place.provenance.source_identifier,
            license=place.provenance.license,
        )


class PlaceSearchResponse(BaseModel):
    items: list[PlaceSummary]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    has_more: bool


class NearbyPlace(PlaceSummary):
    distance_km: float = Field(ge=0)


class NearbyPlacesResponse(BaseModel):
    items: list[NearbyPlace]
    radius_km: float = Field(gt=0, le=50)
    source: str = "OpenStreetMap records only"


class HotelRecommendation(BaseModel):
    id: str
    name: str
    city: str | None
    state: str | None
    district: str | None
    accommodationType: str | None
    address: str | None
    latitude: float | None
    longitude: float | None
    amenities: list[str]
    website: HttpUrl | None
    contactPhone: str | None
    source: str
    sourceUrl: HttpUrl | None
    attribution: str | None
    reasons: list[str]
    priceStatus: str
    observedPrice: float | None
    availabilityStatus: str


class HotelRecommendationResponse(BaseModel):
    destination: str
    checkIn: date
    checkOut: date
    travellers: int
    accommodationTier: str
    accommodationBudgetAllowance: float | None
    items: list[HotelRecommendation]
    emptyMessage: str | None
    source: str = "Source-backed hotel directory records"


class DestinationState(BaseModel):
    name: str
    place_count: int = Field(ge=0)


class DestinationCity(BaseModel):
    name: str
    state: str | None
    place_count: int = Field(ge=0)


class DestinationListResponse(BaseModel):
    items: list[DestinationState | DestinationCity]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    has_more: bool


class PlaceCategoryCount(BaseModel):
    category: TourismCategory
    count: int = Field(ge=0)


class PlaceCategoriesResponse(BaseModel):
    items: list[PlaceCategoryCount]


class PlaceQualityResponse(BaseModel):
    place_id: str
    quality: PlaceQualityReport
