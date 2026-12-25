"""Source-backed hotel recommendations; no price or availability inference."""

from math import asin, cos, radians, sin, sqrt
from typing import Any

from app.database.places import nearby_places, search_places
from app.schemas.place import PlaceRecord


def _distance_km(place: PlaceRecord, latitude: float | None, longitude: float | None) -> float | None:
    if latitude is None or longitude is None or place.latitude is None or place.longitude is None:
        return None
    a = sin(radians(place.latitude - latitude) / 2) ** 2
    a += cos(radians(latitude)) * cos(radians(place.latitude)) * sin(radians(place.longitude - longitude) / 2) ** 2
    return 6371 * 2 * asin(sqrt(a))


def _address(place: PlaceRecord) -> str | None:
    tags = place.raw_tags
    parts = [tags.get(key) for key in ("addr:housenumber", "addr:street", "addr:neighbourhood", "addr:postcode") if tags.get(key)]
    return ", ".join(parts) or None


def _amenities(place: PlaceRecord) -> list[str]:
    tags = place.raw_tags
    keys = ("parking", "internet_access", "wheelchair", "air_conditioning", "swimming_pool", "gym", "breakfast", "restaurant", "bar")
    return [f"{key.replace('_', ' ')}: {tags[key]}" for key in keys if tags.get(key)]


def recommend_hotels(
    *, city: str, limit: int = 12,
    latitude: float | None = None, longitude: float | None = None,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    _, city_places = search_places(
        city=city, category="hotel", limit=100, db_path=db_path,
    )
    places_by_id = {place.id: place for place in city_places}
    nearby_ids: set[str] = set()
    if latitude is not None and longitude is not None:
        # Coordinates are used only to find nearby source records. This does
        # not assign a missing city/state label or claim route optimization.
        for _, place in nearby_places(
            latitude=latitude,
            longitude=longitude,
            radius_km=50,
            category="hotel",
            limit=100,
            db_path=db_path,
        ):
            if place.id not in places_by_id:
                places_by_id[place.id] = place
                nearby_ids.add(place.id)
    places = list(places_by_id.values())
    ranked: list[tuple[tuple[float, float, str], PlaceRecord, float | None]] = []
    for place in places:
        distance = _distance_km(place, latitude, longitude)
        information_score = sum(bool(value) for value in (
            place.latitude, place.longitude, place.website, place.contact_phone,
            _address(place), _amenities(place),
        ))
        distance_score = distance if distance is not None else 1_000_000
        ranked.append(((-information_score, distance_score, place.name.casefold()), place, distance))
    ranked.sort(key=lambda item: item[0])
    result = []
    for _, place, distance in ranked[:limit]:
        reasons = ["Source-backed OSM hotel record."]
        reasons.append("Accommodation tier and budget were not used for ranking because this source record has no comparable hotel class or observed stay price.")
        if distance is not None:
            reasons.append(f"About {distance:.1f} km from the supplied attraction context; this is distance only, not travel time or route optimization.")
        else:
            reasons.append("No attraction coordinates were supplied, so geographic proximity was not scored.")
        if place.id in nearby_ids and place.city is None:
            reasons.append("Included from a bounded 50 km coordinate search; the source record has no city label and no city was assigned.")
        if not place.website and not place.contact_phone:
            reasons.append("No source-listed website or public phone number is available.")
        result.append({
            "id": place.id,
            "name": place.name,
            "city": place.city,
            "state": place.state,
            "district": place.district,
            "accommodationType": place.subcategory or place.raw_tags.get("tourism"),
            "address": _address(place),
            "latitude": place.latitude,
            "longitude": place.longitude,
            "amenities": _amenities(place),
            "website": str(place.website) if place.website else None,
            "contactPhone": place.contact_phone,
            "source": place.provenance.source_name,
            "sourceUrl": str(place.provenance.source_url) if place.provenance.source_url else None,
            "attribution": place.provenance.attribution,
            "reasons": reasons,
            "priceStatus": "unavailable",
            "observedPrice": None,
            "availabilityStatus": "unavailable",
        })
    return result
