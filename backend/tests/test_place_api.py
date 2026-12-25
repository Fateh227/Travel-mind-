from datetime import datetime, timezone
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.api.routes.places import get_place_database_path
from app.database.places import initialize_place_store, upsert_places
from app.main import app
from app.schemas.place import PlaceProvenance, PlaceRecord, ProvenanceKind, TourismCategory


def _place(
    place_id: str,
    name: str,
    *,
    city: str | None,
    state: str | None,
    district: str | None,
    category: TourismCategory,
    subcategory: str | None = None,
    record_type: str = "place",
    alternates: list[str] | None = None,
    source_name: str = "OpenStreetMap",
    active: bool = True,
    discoverable: bool = True,
) -> PlaceRecord:
    return PlaceRecord(
        id=place_id,
        name=name,
        alternate_names=alternates or [],
        city=city,
        state=state,
        district=district,
        latitude=26.9855,
        longitude=75.8513,
        category=category,
        subcategory=subcategory,
        record_type=record_type,
        raw_tags={"tourism": "attraction", "name": name},
        active=active,
        discoverable=discoverable,
        provenance=PlaceProvenance(
            source_name=source_name,
            source_identifier=f"node/{place_id}",
            kind=ProvenanceKind.OPENSTREETMAP,
            source_url="https://www.openstreetmap.org/node/1",
            license="ODbL-1.0",
            attribution="© OpenStreetMap contributors",
            imported_at=datetime(2026, 11, 27, tzinfo=timezone.utc),
        ),
    )


@pytest.fixture
def api_client(tmp_path):
    database = tmp_path / "places.sqlite3"
    initialize_place_store(database)
    upsert_places(
        [
            _place(
                "amber-fort",
                "Amber Fort",
                city="Jaipur",
                state="Rajasthan",
                district="Jaipur",
                category=TourismCategory.FORT_PALACE,
                subcategory="castle",
                record_type="area",
                alternates=["Amer Palace"],
            ),
            _place(
                "city-palace",
                "City Palace",
                city="Jaipur",
                state="Rajasthan",
                district="Jaipur",
                category=TourismCategory.FORT_PALACE,
                subcategory="palace",
                record_type="area",
                alternates=["Maharaja Palace"],
            ),
            _place(
                "lotus-temple",
                "Lotus Temple",
                city="New Delhi",
                state="Delhi",
                district="New Delhi",
                category=TourismCategory.RELIGIOUS_TEMPLE,
                subcategory="buddhist",
                record_type="place",
                alternates=["Bahai House of Worship"],
            ),
            _place(
                "old-market",
                "Old Market",
                city="Jaipur",
                state="Rajasthan",
                district="Jaipur",
                category=TourismCategory.MARKET_SHOPPING,
                subcategory="marketplace",
                record_type="place",
                source_name="Editorial",
            ),
            _place(
                "hidden-place",
                "Hidden Place",
                city="Jaipur",
                state="Rajasthan",
                district="Jaipur",
                category=TourismCategory.NATURE,
                subcategory="forest",
                active=False,
                discoverable=False,
            ),
        ],
        database,
    )
    app.dependency_overrides[get_place_database_path] = lambda: database
    with TestClient(app) as client:
        yield client, database
    app.dependency_overrides.clear()


def test_search_supports_partial_primary_and_alternate_names(api_client):
    client, _ = api_client

    partial = client.get("/api/places", params={"query": "amb"})
    assert partial.status_code == 200
    assert partial.json()["total"] == 1
    assert partial.json()["items"][0]["name"] == "Amber Fort"

    alternate = client.get("/api/places", params={"query": "amer"})
    assert alternate.status_code == 200
    assert [item["id"] for item in alternate.json()["items"]] == ["amber-fort"]

    multiword = client.get("/api/places", params={"query": "maha palace"})
    assert multiword.status_code == 200
    assert [item["id"] for item in multiword.json()["items"]] == ["city-palace"]
    city_search = client.get("/api/places", params={"query": "Jaipur"})
    assert city_search.status_code == 200
    assert city_search.json()["total"] >= 3


def test_low_information_records_are_opt_in(api_client):
    client, database = api_client
    upsert_places([
        _place("numeric", "1", city=None, state=None, district=None, category=TourismCategory.NATURE),
    ], database)

    normal = client.get("/api/places", params={"limit": 100})
    explicit = client.get("/api/places", params={"includeLowQuality": "true", "query": "1"})

    assert normal.status_code == explicit.status_code == 200
    assert all(item["name"] != "1" for item in normal.json()["items"])
    assert [item["name"] for item in explicit.json()["items"]] == ["1"]


def test_filters_can_be_combined_and_source_and_status_are_respected(api_client):
    client, _ = api_client
    response = client.get(
        "/api/places",
        params={
            "state": "Rajasthan",
            "city": "Jaipur",
            "district": "Jaipur",
            "category": "fort_palace",
            "subcategory": "castle",
            "record_type": "area",
            "source": "OpenStreetMap",
        },
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert [item["id"] for item in response.json()["items"]] == ["amber-fort"]
    hidden = client.get(
        "/api/places",
        params={"active": "false", "discoverable": "false"},
    )
    assert hidden.json()["total"] == 1
    assert client.get(
        "/api/places",
        params={"active": "true", "discoverable": "false"},
    ).json()["total"] == 0


def test_search_pagination_has_stable_order_and_correct_metadata(api_client):
    client, _ = api_client
    first = client.get("/api/places", params={"state": "Rajasthan", "limit": 2})
    second = client.get("/api/places", params={"state": "Rajasthan", "limit": 2, "offset": 2})

    assert first.status_code == second.status_code == 200
    assert [item["name"] for item in first.json()["items"]] == ["Amber Fort", "City Palace"]
    assert first.json()["total"] == 3
    assert first.json()["has_more"] is True
    assert second.json()["offset"] == 2
    assert second.json()["has_more"] is False
    assert len(second.json()["items"]) == 1


def test_search_is_safe_and_does_not_expose_raw_tags(api_client):
    client, _ = api_client
    response = client.get("/api/places", params={"query": "amber"})

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["source"]["attribution"] == "© OpenStreetMap contributors"
    assert "raw_tags" not in item
    assert "quality_flags" not in item
    malicious = client.get(
        "/api/places",
        params={"query": "x%' OR 'zebra'='zebra"},
    )
    assert malicious.status_code == 422


def test_place_detail_and_quality_routes_return_404_for_unknown_ids(api_client):
    client, _ = api_client
    detail = client.get("/api/places/amber-fort")
    assert detail.status_code == 200
    assert detail.json()["source_identifier"] == "node/amber-fort"
    assert "raw_tags" not in detail.json()

    quality = client.get("/api/places/amber-fort/quality")
    assert quality.status_code == 200
    assert 0 <= quality.json()["quality"]["completeness"] <= 1
    assert client.get("/api/places/unknown").status_code == 404
    assert client.get("/api/places/unknown/quality").status_code == 404
    assert client.get("/api/places/hidden-place").status_code == 404


def test_destination_states_and_city_summaries_are_distinct_and_paginated(api_client):
    client, _ = api_client
    states = client.get("/api/places/destinations/states", params={"limit": 1})
    assert states.status_code == 200
    assert states.json()["total"] == 2
    assert states.json()["items"][0] == {"name": "Delhi", "place_count": 1}
    assert states.json()["has_more"] is True

    cities = client.get(
        "/api/places/destinations/cities",
        params={"state": "Rajasthan"},
    )
    assert cities.status_code == 200
    assert cities.json()["total"] == 1
    assert cities.json()["items"] == [
        {"name": "Jaipur", "state": "Rajasthan", "place_count": 3}
    ]


def test_category_discovery_includes_supported_categories_and_actual_counts(api_client):
    client, _ = api_client
    response = client.get("/api/places/categories")
    assert response.status_code == 200
    items = {item["category"]: item["count"] for item in response.json()["items"]}
    assert items["fort_palace"] == 2
    assert items["religious_temple"] == 1
    assert items["other_tourism"] == 0


def test_empty_database_and_missing_database_return_empty_discovery(api_client, tmp_path):
    client, _ = api_client
    empty_database = tmp_path / "empty.sqlite3"
    initialize_place_store(empty_database)
    app.dependency_overrides[get_place_database_path] = lambda: empty_database

    response = client.get("/api/places")
    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 25,
        "offset": 0,
        "has_more": False,
    }
    assert client.get("/api/places/destinations/states").json()["total"] == 0
    assert {item["count"] for item in client.get("/api/places/categories").json()["items"]} == {0}

    missing_database = tmp_path / "missing.sqlite3"
    app.dependency_overrides[get_place_database_path] = lambda: missing_database
    missing = client.get("/api/places")
    assert missing.status_code == 200
    assert missing.json()["total"] == 0
    assert not missing_database.exists()


def test_invalid_filters_and_database_errors_are_reported(api_client, tmp_path):
    client, _ = api_client
    assert client.get("/api/places", params={"query": "a"}).status_code == 422
    assert client.get("/api/places", params={"category": "not-a-category"}).status_code == 422
    assert client.get("/api/places", params={"limit": 101}).status_code == 422
    assert client.get("/api/places", params={"offset": -1}).status_code == 422
    assert client.get("/api/places/destinations/states", params={"limit": 201}).status_code == 422

    invalid_database = tmp_path / "corrupt.sqlite3"
    invalid_database.write_text("not a SQLite database", encoding="utf-8")
    app.dependency_overrides[get_place_database_path] = lambda: invalid_database
    response = client.get("/api/places")
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"]


def test_search_index_migration_backfills_existing_schema_v1_records(tmp_path):
    database = tmp_path / "v1.sqlite3"
    initialize_place_store(database)
    upsert_places(
        [
            _place(
                "old-record",
                "Old Record",
                city="Jaipur",
                state="Rajasthan",
                district="Jaipur",
                category=TourismCategory.HISTORIC_MONUMENT,
                alternates=["Earlier Name"],
            ),
            _place(
                "old-record-2",
                "Another Old Record",
                city="Jaipur",
                state="Rajasthan",
                district="Jaipur",
                category=TourismCategory.HISTORIC_MONUMENT,
            ),
        ],
        database,
    )
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM place_search_tokens")
        connection.execute("PRAGMA user_version = 1")
    initialize_place_store(database)

    with TestClient(app) as client:
        app.dependency_overrides[get_place_database_path] = lambda: database
        response = client.get("/api/places", params={"query": "earlier"})
        all_old_records = client.get("/api/places", params={"query": "old"})
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == ["old-record"]
    assert all_old_records.status_code == 200
    assert {item["id"] for item in all_old_records.json()["items"]} == {
        "old-record",
        "old-record-2",
    }
