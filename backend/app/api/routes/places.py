from pathlib import Path
import sqlite3
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path as PathParameter, Query
from pydantic import ValidationError

from app.core.config import settings
from app.database.places import (
    get_place_by_id_readonly,
    get_place_quality_readonly,
    list_destination_cities,
    list_destination_states,
    list_place_category_counts,
    nearby_places,
    search_places,
)
from app.schemas.place import PlaceRecordType, TourismCategory
from app.schemas.place_discovery import (
    DestinationCity,
    DestinationListResponse,
    DestinationState,
    PlaceCategoriesResponse,
    PlaceCategoryCount,
    PlaceDetail,
    PlaceQualityResponse,
    PlaceSearchResponse,
    PlaceSummary,
    NearbyPlace,
    NearbyPlacesResponse,
    HotelRecommendation,
    HotelRecommendationResponse,
)
from app.services.attractions import resolve_destination
from app.services.hotels import recommend_hotels


router = APIRouter(prefix="/api/places", tags=["places"])


def get_place_database_path() -> Path:
    return Path(settings.database_path)


@router.get("/hotels/recommendations", response_model=HotelRecommendationResponse)
def get_hotel_recommendations(
    destination: Annotated[str, Query(min_length=2, max_length=100)],
    check_in: date = Query(..., alias="checkIn"),
    check_out: date = Query(..., alias="checkOut"),
    travellers: Annotated[int, Query(ge=1, le=20)] = 2,
    accommodation_tier: Annotated[str, Query(min_length=1, max_length=30)] = "hotel",
    accommodation_budget_allowance: Annotated[float | None, Query(gt=0, alias="accommodationBudgetAllowance")] = None,
    latitude: Annotated[float | None, Query(ge=-90, le=90)] = None,
    longitude: Annotated[float | None, Query(ge=-180, le=180)] = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 12,
    db_path: Path = Depends(get_place_database_path),
) -> HotelRecommendationResponse:
    if check_out < check_in:
        raise HTTPException(status_code=422, detail="Check-out must be on or after check-in.")
    if (latitude is None) != (longitude is None):
        raise HTTPException(status_code=422, detail="Latitude and longitude must be supplied together.")
    resolution = resolve_destination(destination)
    if resolution.status != "resolved":
        raise HTTPException(
            status_code=400,
            detail="Hotel recommendations are available only for the seven supported planner destinations.",
        )
    city = resolution.destination_key.title()
    try:
        hotels = recommend_hotels(
            city=city, limit=limit, latitude=latitude, longitude=longitude, db_path=db_path,
        )
    except (sqlite3.Error, ValidationError) as exc:
        raise _database_unavailable(exc) from exc
    return HotelRecommendationResponse(
        destination=destination,
        checkIn=check_in,
        checkOut=check_out,
        travellers=travellers,
        accommodationTier=accommodation_tier,
        accommodationBudgetAllowance=accommodation_budget_allowance,
        items=[HotelRecommendation.model_validate(hotel) for hotel in hotels],
        emptyMessage=(
            None if hotels else
            "No source-backed hotel records are available for this destination. Add a manual quote or use the illustrative accommodation allowance; no hotel listing or price has been invented."
        ),
    )


@router.get("/nearby", response_model=NearbyPlacesResponse)
def get_nearby_places(
    latitude: Annotated[float, Query(ge=-90, le=90)],
    longitude: Annotated[float, Query(ge=-180, le=180)],
    radius_km: Annotated[float, Query(gt=0, le=50)] = 5,
    category: TourismCategory | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    db_path: Path = Depends(get_place_database_path),
) -> NearbyPlacesResponse:
    try:
        matches = nearby_places(
            latitude=latitude, longitude=longitude, radius_km=radius_km,
            category=category.value if category is not None else None,
            limit=limit, db_path=db_path,
        )
    except (ValueError, sqlite3.Error, ValidationError) as exc:
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raise _database_unavailable(exc) from exc
    return NearbyPlacesResponse(
        items=[NearbyPlace(**PlaceSummary.from_place(place).model_dump(), distance_km=distance)
               for distance, place in matches],
        radius_km=radius_km,
    )


def _database_unavailable(exc: sqlite3.Error | ValidationError) -> HTTPException:
    detail = (
        "Place data is temporarily unavailable because the database could not be read."
        if isinstance(exc, sqlite3.Error)
        else "Place data is temporarily unavailable because a stored record is invalid."
    )
    return HTTPException(status_code=503, detail=detail)


@router.get("", response_model=PlaceSearchResponse)
def search_place_records(
    query: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    state: Annotated[str | None, Query(min_length=1, max_length=150)] = None,
    city: Annotated[str | None, Query(min_length=1, max_length=150)] = None,
    district: Annotated[str | None, Query(min_length=1, max_length=150)] = None,
    category: TourismCategory | None = None,
    subcategory: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    record_type: PlaceRecordType | None = None,
    source: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    active: bool = True,
    discoverable: bool = True,
    include_low_quality: bool = Query(False, alias="includeLowQuality"),
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    db_path: Path = Depends(get_place_database_path),
) -> PlaceSearchResponse:
    try:
        total, places = search_places(
            query=query,
            state=state,
            city=city,
            district=district,
            category=category.value if category is not None else None,
            subcategory=subcategory,
            record_type=record_type.value if record_type is not None else None,
            source=source,
            active=active,
            discoverable=discoverable,
            include_low_quality=include_low_quality,
            limit=limit,
            offset=offset,
            db_path=db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (sqlite3.Error, ValidationError) as exc:
        raise _database_unavailable(exc) from exc
    return PlaceSearchResponse(
        items=[PlaceSummary.from_place(place) for place in places],
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(places) < total,
    )


@router.get("/destinations/states", response_model=DestinationListResponse)
def get_destination_states(
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    db_path: Path = Depends(get_place_database_path),
) -> DestinationListResponse:
    try:
        total, states = list_destination_states(
            limit=limit,
            offset=offset,
            db_path=db_path,
        )
    except sqlite3.Error as exc:
        raise _database_unavailable(exc) from exc
    items = [
        DestinationState(name=name, place_count=place_count)
        for name, place_count in states
    ]
    return DestinationListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
    )


@router.get("/destinations/cities", response_model=DestinationListResponse)
def get_destination_cities(
    state: Annotated[str | None, Query(min_length=1, max_length=150)] = None,
    query: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    db_path: Path = Depends(get_place_database_path),
) -> DestinationListResponse:
    try:
        total, cities = list_destination_cities(
            state=state,
            query=query,
            limit=limit,
            offset=offset,
            db_path=db_path,
        )
    except sqlite3.Error as exc:
        raise _database_unavailable(exc) from exc
    items = [
        DestinationCity(name=name, state=city_state, place_count=place_count)
        for name, city_state, place_count in cities
    ]
    return DestinationListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
    )


@router.get("/categories", response_model=PlaceCategoriesResponse)
def get_place_categories(
    active: bool = True,
    discoverable: bool = True,
    db_path: Path = Depends(get_place_database_path),
) -> PlaceCategoriesResponse:
    try:
        counts = list_place_category_counts(
            active=active,
            discoverable=discoverable,
            db_path=db_path,
        )
    except sqlite3.Error as exc:
        raise _database_unavailable(exc) from exc
    return PlaceCategoriesResponse(
        items=[
            PlaceCategoryCount(category=category, count=counts.get(category.value, 0))
            for category in TourismCategory
        ]
    )


@router.get("/{place_id}/quality", response_model=PlaceQualityResponse)
def get_place_quality(
    place_id: Annotated[str, PathParameter(min_length=1, max_length=200)],
    db_path: Path = Depends(get_place_database_path),
) -> PlaceQualityResponse:
    try:
        quality = get_place_quality_readonly(place_id, db_path=db_path)
    except (sqlite3.Error, ValidationError) as exc:
        raise _database_unavailable(exc) from exc
    if quality is None:
        raise HTTPException(status_code=404, detail="Place not found.")
    return PlaceQualityResponse(place_id=place_id, quality=quality)


@router.get("/{place_id}", response_model=PlaceDetail)
def get_place_detail(
    place_id: Annotated[str, PathParameter(min_length=1, max_length=200)],
    db_path: Path = Depends(get_place_database_path),
) -> PlaceDetail:
    try:
        place = get_place_by_id_readonly(place_id, db_path=db_path)
    except (sqlite3.Error, ValidationError) as exc:
        raise _database_unavailable(exc) from exc
    if place is None or not place.active or not place.discoverable:
        raise HTTPException(status_code=404, detail="Place not found.")
    return PlaceDetail.from_place(place)
