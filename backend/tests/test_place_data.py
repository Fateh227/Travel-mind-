from datetime import datetime, timezone
import sqlite3

import pytest
from pydantic import ValidationError

from app.database.places import (
    count_places,
    get_place_by_id,
    get_place_by_source_id,
    get_place_quality,
    initialize_place_store,
    list_places,
    search_places,
    upsert_place,
    upsert_places,
)
from app.schemas.place import (
    PlaceProvenance,
    PlaceRecord,
    ProvenanceKind,
    TourismCategory,
    assess_place_quality,
)
from app.services.legacy_place_adapter import get_legacy_places, legacy_attraction_to_place
from app.services.place_categories import map_legacy_category, map_osm_tags
from app.services.osm_catalog import get_osm_catalog
from app.services.attractions import ATTRACTION_CATALOG, get_attractions


def make_place(
    *,
    place_id: str = "place-jaipur-fort",
    source_name: str = "openstreetmap",
    source_identifier: str = "node/123",
    **updates,
) -> PlaceRecord:
    values = {
        "id": place_id,
        "name": "Example Fort",
        "city": "Jaipur",
        "latitude": 26.9855,
        "longitude": 75.8513,
        "raw_tags": {"historic": "castle", "name": "Example Fort"},
        "category": TourismCategory.FORT_PALACE,
        "subcategory": "castle",
        "provenance": PlaceProvenance(
            source_name=source_name,
            source_identifier=source_identifier,
            kind=ProvenanceKind.OPENSTREETMAP,
            source_url="https://www.openstreetmap.org/node/123",
            license="ODbL-1.0",
            attribution="© OpenStreetMap contributors",
            imported_at=datetime(2026, 11, 27, tzinfo=timezone.utc),
        ),
    }
    values.update(updates)
    return PlaceRecord.model_validate(values)


def test_planner_requires_three_usable_places_after_operator_filter(tmp_path):
    path = tmp_path / "places.db"
    for i, name in enumerate(["North Fort", "Temple 17", "Town Cabs", "Local Poultry Farm"]):
        upsert_place(make_place(place_id=str(i), source_identifier=str(i), name=name), db_path=path)
    assert get_osm_catalog("jaipur", db_path=path) == []
    upsert_place(make_place(place_id="5", source_identifier="5", name="City Museum"), db_path=path)
    assert {a["name"] for a in get_osm_catalog("jaipur", db_path=path)} == {"North Fort", "Temple 17", "City Museum"}
    assert search_places(city="Jaipur", db_path=path)[0] == 5


def test_valid_place_record_supports_provenance_location_and_optional_fields():
    place = make_place(
        alternate_names=["Fort Example"],
        state="Rajasthan",
        district="Jaipur",
        description="A fort described by the source.",
        description_source_url="https://example.org/fort",
        visit_duration_minutes=90,
        estimated_cost=0,
        estimated_cost_currency="INR",
        opening_hours="Mo-Su 09:00-17:00",
        website="https://example.org",
    )

    assert place.name == "Example Fort"
    assert place.provenance.source_identifier == "node/123"
    assert place.latitude == 26.9855
    assert place.estimated_cost == 0
    assert place.estimated_cost_currency == "INR"


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"latitude": 91}, "less than or equal to 90"),
        ({"longitude": -181}, "greater than or equal to -180"),
        ({"latitude": True}, "Coordinates must be numeric"),
        ({"latitude": "26.5"}, "Coordinates must be numeric"),
        ({"latitude": 20, "longitude": None}, "must be supplied together"),
        ({"name": " "}, "at least 1 character"),
        ({"category": "unsupported"}, "category"),
        ({"visit_duration_minutes": 0}, "greater than 0"),
        ({"estimated_cost": -1, "estimated_cost_currency": "INR"}, "greater than or equal to 0"),
        ({"estimated_cost": 10}, "must be supplied together"),
        ({"estimated_cost": "10", "estimated_cost_currency": "INR"}, "Estimated cost must be numeric"),
        ({"description": "Unreferenced description"}, "requires a source URL"),
        ({"raw_tags": {"historic": ""}}, "must be nonempty"),
    ],
)
def test_invalid_place_records_are_rejected(updates, message):
    with pytest.raises(ValidationError, match=message):
        make_place(**updates)


def test_missing_optional_data_is_retained_and_reported_as_quality_flags():
    place = make_place(
        latitude=None,
        longitude=None,
        raw_tags={},
        state=None,
        city=None,
        description=None,
    )

    report = assess_place_quality(place)

    assert report.completeness < 1
    assert "state" in report.missing_optional_fields
    assert "city" in report.missing_optional_fields
    assert "description" in report.missing_optional_fields
    assert "missing:provenance.license" not in report.flags
    assert "raw_tags" in report.missing_optional_fields


def test_source_provenance_is_required_and_timestamps_must_be_timezone_aware():
    with pytest.raises(ValidationError, match="source_name"):
        PlaceRecord.model_validate(
            {
                "id": "place-x",
                "name": "Place X",
                "category": "other_tourism",
                "provenance": {
                    "source_identifier": "x",
                    "kind": "other",
                },
            }
        )

    with pytest.raises(ValidationError, match="timezone"):
        PlaceProvenance(
            source_name="openstreetmap",
            source_identifier="node/1",
            kind="openstreetmap",
            imported_at=datetime(2026, 1, 1),
        )


@pytest.mark.parametrize(
    ("tags", "expected", "subcategory"),
    [
        ({"amenity": "place_of_worship", "religion": "hindu"}, TourismCategory.RELIGIOUS_TEMPLE, "hindu"),
        ({"tourism": "museum"}, TourismCategory.MUSEUM, None),
        ({"historic": "castle"}, TourismCategory.FORT_PALACE, "castle"),
        ({"historic": "monument"}, TourismCategory.HISTORIC_MONUMENT, "monument"),
        ({"leisure": "nature_reserve"}, TourismCategory.WILDLIFE_NATIONAL_PARK, "nature_reserve"),
        ({"tourism": "zoo"}, TourismCategory.WILDLIFE_NATIONAL_PARK, "zoo"),
        ({"water": "lake"}, TourismCategory.LAKE_WATERFALL, "lake"),
        ({"natural": "beach"}, TourismCategory.BEACH_COASTAL, "beach"),
        ({"natural": "peak"}, TourismCategory.MOUNTAIN_HILL, "peak"),
        ({"leisure": "garden"}, TourismCategory.PARK_GARDEN, "garden"),
        ({"tourism": "viewpoint"}, TourismCategory.VIEWPOINT, "viewpoint"),
        ({"route": "hiking"}, TourismCategory.TREKKING_ADVENTURE, "hiking"),
        ({"amenity": "marketplace"}, TourismCategory.MARKET_SHOPPING, "marketplace"),
        ({"amenity": "restaurant"}, TourismCategory.RESTAURANT, "restaurant"),
        ({"amenity": "cafe"}, TourismCategory.CAFE, "cafe"),
        ({"tourism": "attraction"}, TourismCategory.EXPERIENCE_ACTIVITY, "attraction"),
        ({"natural": "wood"}, TourismCategory.NATURE, "wood"),
        ({}, TourismCategory.OTHER_TOURISM, None),
    ],
)
def test_osm_category_mapping(tags, expected, subcategory):
    result = map_osm_tags(tags)
    assert result.category == expected
    assert result.subcategory == subcategory


def test_legacy_category_mapping_and_existing_catalogue_adapter_preserve_compatibility():
    assert map_legacy_category("market").category == TourismCategory.MARKET_SHOPPING

    legacy = ATTRACTION_CATALOG["jaipur"][0]
    adapted = legacy_attraction_to_place(legacy, "Jaipur")
    all_adapted = get_legacy_places()

    assert adapted.id == legacy["id"]
    assert adapted.name == legacy["name"]
    assert adapted.city == "Jaipur"
    assert adapted.record_type.value == legacy["record_type"]
    assert adapted.description is None
    assert adapted.latitude is None
    assert adapted.visit_duration_minutes is None
    assert adapted.estimated_cost is None
    assert adapted.provenance.kind == ProvenanceKind.EDITORIAL
    assert len(all_adapted) == 50
    assert len(get_attractions("Jaipur")) == 8


def test_repository_insert_upsert_and_duplicate_source_identity(tmp_path):
    database = tmp_path / "places.sqlite3"
    original = make_place()
    inserted = upsert_place(original, database)
    updated = original.model_copy(
        update={
            "id": "different-incoming-id",
            "name": "Renamed Example Fort",
        }
    )
    saved_update = upsert_place(updated, database)

    assert inserted.id == original.id
    assert saved_update.id == original.id
    assert count_places(database) == 1
    assert get_place_by_source_id("openstreetmap", "node/123", database).name == "Renamed Example Fort"
    assert get_place_by_id(original.id, database).name == "Renamed Example Fort"
    assert get_place_quality(original.id, database).completeness < 1
    assert get_place_by_id(original.id, database).quality_flags


def test_repository_bulk_upsert_query_indexes_filters_and_pagination(tmp_path):
    database = tmp_path / "nested" / "places.sqlite3"
    records = [
        make_place(place_id=f"place-{index}", source_identifier=f"node/{index}")
        for index in range(5)
    ]
    returned = upsert_places(records, database)

    assert len(returned) == 5
    assert count_places(database) == 5
    assert len(list_places(city="jaipur", category="fort_palace", db_path=database)) == 5
    assert [place.id for place in list_places(limit=2, offset=2, db_path=database)] == [
        "place-2",
        "place-3",
    ]
    saved = get_place_by_id("place-0", database)
    assert saved.id == records[0].id
    assert saved.name == records[0].name
    assert saved.quality_flags

    inactive = records[0].model_copy(update={"active": False, "discoverable": False})
    upsert_place(inactive, database)
    assert len(list_places(db_path=database)) == 4
    assert len(list_places(active_only=False, db_path=database)) == 5
    assert len(list_places(discoverable_only=True, db_path=database)) == 4


def test_search_prioritizes_exact_named_records_with_location(tmp_path):
    database = tmp_path / "places.sqlite3"
    upsert_places([
        make_place(place_id="numeric", source_identifier="node/numeric", name="12345", city=None, state=None),
        make_place(place_id="prefix", source_identifier="node/prefix", name="Amber Fort View", city="Jaipur"),
        make_place(place_id="exact", source_identifier="node/exact", name="Amber Fort", city="Jaipur"),
    ], database)

    total, results = search_places(query="Amber Fort", db_path=database)

    assert total == 2
    assert [place.id for place in results[:2]] == ["exact", "prefix"]


def test_search_hides_low_information_names_but_preserves_explicit_access(tmp_path):
    database = tmp_path / "places.sqlite3"
    upsert_places([
        make_place(place_id="numeric", source_identifier="node/numeric", name="1"),
        make_place(place_id="symbolic", source_identifier="node/symbolic", name="*park*"),
        make_place(place_id="numbered", source_identifier="node/numbered", name="Sector 17 Market"),
    ], database)

    total, normal = search_places(db_path=database)
    all_total, all_records = search_places(include_low_quality=True, db_path=database)

    assert total == 1
    assert [place.name for place in normal] == ["Sector 17 Market"]
    assert all_total == 3
    assert {place.name for place in all_records} == {"1", "*park*", "Sector 17 Market"}


def test_search_combines_city_and_category_filters(tmp_path):
    database = tmp_path / "places.sqlite3"
    upsert_places([
        make_place(place_id="nature", source_identifier="node/nature", name="Solang Valley", city="Manali", state="Himachal Pradesh", category=TourismCategory.NATURE),
        make_place(place_id="hotel", source_identifier="node/hotel", name="Manali Hotel", city="Manali", state="Himachal Pradesh", category=TourismCategory.HOTEL),
        make_place(place_id="heritage", source_identifier="node/heritage", name="Amber Fort", city="Jaipur", state="Rajasthan", category=TourismCategory.FORT_PALACE),
    ], database)

    total, results = search_places(query="Manali", category="nature", state="Himachal Pradesh", db_path=database)

    assert total == 1
    assert [place.name for place in results] == ["Solang Valley"]


def test_repository_bulk_upsert_rolls_back_on_internal_id_collision(tmp_path):
    database = tmp_path / "places.sqlite3"
    first = make_place(place_id="shared-id", source_identifier="node/1")
    collision = make_place(
        place_id="shared-id",
        source_name="another-source",
        source_identifier="feature/2",
    )

    with pytest.raises(sqlite3.IntegrityError):
        upsert_places([first, collision], database)

    assert count_places(database) == 0


def test_source_identifiers_are_unique_within_provider_not_across_providers(tmp_path):
    database = tmp_path / "places.sqlite3"
    osm_place = make_place(
        place_id="osm-place",
        source_name="openstreetmap",
        source_identifier="123",
    )
    official_place = make_place(
        place_id="official-place",
        source_name="official",
        source_identifier="123",
    )

    upsert_places([osm_place, official_place], database)

    assert count_places(database) == 2
    assert get_place_by_source_id("openstreetmap", "123", database).id == "osm-place"
    assert get_place_by_source_id("official", "123", database).id == "official-place"


def test_repository_initialization_is_lazy_and_limit_is_bounded(tmp_path):
    database = tmp_path / "places.sqlite3"
    initialize_place_store(database)

    assert database.exists()
    with pytest.raises(ValueError, match="limit"):
        list_places(limit=1001, db_path=database)
    with pytest.raises(ValueError, match="offset"):
        list_places(offset=-1, db_path=database)
