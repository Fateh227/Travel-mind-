from dataclasses import dataclass
from typing import Mapping

from app.schemas.place import TourismCategory


@dataclass(frozen=True)
class CategoryMapping:
    category: TourismCategory
    subcategory: str | None


def map_osm_tags(tags: Mapping[str, str]) -> CategoryMapping:
    """Map available OSM tags deterministically without inferring absent details."""
    normalized = {str(key).casefold(): str(value).casefold() for key, value in tags.items()}

    if normalized.get("tourism") in {"hotel", "hostel", "guest_house", "motel", "alpine_hut"}:
        return CategoryMapping(TourismCategory.HOTEL, normalized["tourism"])
    if normalized.get("amenity") == "place_of_worship" or "religion" in normalized:
        return CategoryMapping(TourismCategory.RELIGIOUS_TEMPLE, normalized.get("religion"))
    if normalized.get("tourism") in {"museum", "gallery"}:
        tourism = normalized["tourism"]
        return CategoryMapping(
            TourismCategory.MUSEUM,
            normalized.get("museum") or (tourism if tourism == "gallery" else None),
        )
    if normalized.get("historic") in {"castle", "fort"}:
        return CategoryMapping(TourismCategory.FORT_PALACE, normalized.get("historic"))
    if normalized.get("historic") in {
        "archaeological_site",
        "memorial",
        "monument",
        "ruins",
    }:
        return CategoryMapping(TourismCategory.HISTORIC_MONUMENT, normalized.get("historic"))
    if "heritage" in normalized:
        return CategoryMapping(TourismCategory.HISTORIC_MONUMENT, normalized.get("heritage"))
    if (
        normalized.get("boundary") == "national_park"
        or normalized.get("leisure") == "nature_reserve"
        or normalized.get("tourism") == "zoo"
    ):
        return CategoryMapping(
            TourismCategory.WILDLIFE_NATIONAL_PARK,
            normalized.get("leisure")
            or normalized.get("boundary")
            or normalized.get("tourism"),
        )
    if (
        normalized.get("natural") == "waterfall"
        or normalized.get("water") == "lake"
        or normalized.get("waterway") == "waterfall"
    ):
        return CategoryMapping(
            TourismCategory.LAKE_WATERFALL,
            normalized.get("natural") or normalized.get("water") or normalized.get("waterway"),
        )
    if normalized.get("natural") in {"beach", "coastline"}:
        return CategoryMapping(TourismCategory.BEACH_COASTAL, normalized.get("natural"))
    if normalized.get("natural") in {"peak", "mountain", "volcano"}:
        return CategoryMapping(TourismCategory.MOUNTAIN_HILL, normalized.get("natural"))
    if normalized.get("natural") in {"cave_entrance", "hot_spring"}:
        return CategoryMapping(TourismCategory.NATURE, normalized.get("natural"))
    if normalized.get("leisure") in {"park", "garden"}:
        return CategoryMapping(TourismCategory.PARK_GARDEN, normalized.get("leisure"))
    if normalized.get("tourism") == "viewpoint":
        return CategoryMapping(TourismCategory.VIEWPOINT, "viewpoint")
    if normalized.get("man_made") == "lighthouse":
        return CategoryMapping(TourismCategory.VIEWPOINT, "lighthouse")
    if normalized.get("route") == "hiking" or normalized.get("sport") == "climbing":
        return CategoryMapping(TourismCategory.TREKKING_ADVENTURE, normalized.get("route") or normalized.get("sport"))
    if normalized.get("amenity") in {"restaurant", "fast_food"}:
        return CategoryMapping(
            TourismCategory.RESTAURANT,
            normalized.get("amenity"),
        )
    if normalized.get("amenity") == "cafe":
        return CategoryMapping(TourismCategory.CAFE, "cafe")
    if normalized.get("amenity") == "marketplace" or normalized.get("shop") == "mall":
        return CategoryMapping(TourismCategory.MARKET_SHOPPING, normalized.get("shop") or "marketplace")
    if normalized.get("tourism") in {
        "attraction",
        "theme_park",
        "aquarium",
        "artwork",
        "picnic_site",
        "camp_site",
    }:
        return CategoryMapping(TourismCategory.EXPERIENCE_ACTIVITY, normalized.get("tourism"))
    if normalized.get("natural"):
        return CategoryMapping(TourismCategory.NATURE, normalized.get("natural"))
    return CategoryMapping(TourismCategory.OTHER_TOURISM, None)


LEGACY_CATEGORY_MAP: dict[str, TourismCategory] = {
    "heritage": TourismCategory.HISTORIC_MONUMENT,
    "museum": TourismCategory.MUSEUM,
    "architecture": TourismCategory.HISTORIC_MONUMENT,
    "viewpoint": TourismCategory.VIEWPOINT,
    "market": TourismCategory.MARKET_SHOPPING,
    "food": TourismCategory.EXPERIENCE_ACTIVITY,
    "landmark": TourismCategory.OTHER_TOURISM,
    "park": TourismCategory.PARK_GARDEN,
    "garden": TourismCategory.PARK_GARDEN,
    "beach": TourismCategory.BEACH_COASTAL,
    "neighborhood": TourismCategory.OTHER_TOURISM,
    "outdoors": TourismCategory.NATURE,
    "waterfront": TourismCategory.NATURE,
}


def map_legacy_category(category: str) -> CategoryMapping:
    normalized = category.strip().casefold()
    return CategoryMapping(
        category=LEGACY_CATEGORY_MAP.get(normalized, TourismCategory.OTHER_TOURISM),
        subcategory=normalized or None,
    )
