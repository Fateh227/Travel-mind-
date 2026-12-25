"""Conservative adapter from imported OSM records to the existing planner contract."""

import re
from typing import Any

from app.database.places import search_places
from app.schemas.place import TourismCategory

_DESTINATION_NAMES = {
    "jaipur": "Jaipur", "delhi": "Delhi", "agra": "Agra", "goa": "Goa",
    "manali": "Manali", "udaipur": "Udaipur", "varanasi": "Varanasi",
}
# Some tourism tags identify a business despite its unambiguous operator name.
_BUSINESS_NAME = re.compile(r"\b(?:pvt\.?\s+ltd\.?|private limited|poultry farm|cabs)\s*\.?$", re.I)
_INTERESTS = {
    TourismCategory.RELIGIOUS_TEMPLE: ["culture", "heritage"],
    TourismCategory.HISTORIC_MONUMENT: ["heritage", "history"],
    TourismCategory.FORT_PALACE: ["heritage", "history", "architecture"],
    TourismCategory.MUSEUM: ["museum", "culture"],
    TourismCategory.NATURE: ["nature"],
    TourismCategory.MOUNTAIN_HILL: ["nature", "adventure"],
    TourismCategory.BEACH_COASTAL: ["beach", "nature"],
    TourismCategory.LAKE_WATERFALL: ["nature", "photography"],
    TourismCategory.PARK_GARDEN: ["nature", "relax"],
    TourismCategory.WILDLIFE_NATIONAL_PARK: ["nature", "adventure"],
    TourismCategory.VIEWPOINT: ["nature", "photography"],
    TourismCategory.TREKKING_ADVENTURE: ["adventure", "nature"],
    TourismCategory.MARKET_SHOPPING: ["shopping", "food"],
    TourismCategory.EXPERIENCE_ACTIVITY: ["culture"],
    TourismCategory.OTHER_TOURISM: [],
}


def get_osm_catalog(destination_key: str, *, db_path: str | None = None) -> list[dict[str, Any]]:
    city = _DESTINATION_NAMES.get(destination_key)
    if city is None:
        return []
    total, places = search_places(city=city, limit=100, db_path=db_path)
    if total < 3:
        return []
    usable = [
        place for place in places
        if place.latitude is not None and place.longitude is not None
        and not _BUSINESS_NAME.search(place.name.strip())
        and place.name.strip().casefold() not in {"ground", "maidan"}
        and place.category not in {TourismCategory.HOTEL, TourismCategory.RESTAURANT, TourismCategory.CAFE}
    ]
    if len(usable) < 3:
        return []
    return [
        {
            "id": place.id,
            "name": place.name,
            "category": place.category.value,
            "interests": _INTERESTS.get(place.category, []),
            "description": None,
            "estimated_duration_minutes": place.visit_duration_minutes,
            "duration_status": "source_supplied" if place.visit_duration_minutes else "missing",
            "estimated_cost_per_person": place.estimated_cost,
            "cost_status": "source_supplied" if place.estimated_cost is not None else "missing",
            "crowd_level": None,
            "suitable_time_of_day": None,
            "coordinates": [place.latitude, place.longitude],
            "source": place.provenance.source_name,
            "source_url": str(place.provenance.source_url) if place.provenance.source_url else None,
            "verification_status": "source_record",
            "last_verified": place.provenance.source_updated_at.isoformat() if place.provenance.source_updated_at else None,
        }
        for place in usable
    ]
