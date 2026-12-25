from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import osmium
import pytest

from app.database.places import count_places, get_place_by_source_id
from app.schemas.place import TourismCategory
from app.services.place_categories import map_osm_tags
from app.tools.import_osm import (
    ImportStats,
    OSMImportError,
    _coordinates,
    _create_osmium_handler,
    _make_place,
    is_tourism_relevant,
    main,
    run_import,
    validate_input_file,
)


def _write_test_pbf(path: Path) -> Path:
    writer = osmium.SimpleWriter(str(path))
    source_timestamp = datetime(2025, 5, 4, tzinfo=timezone.utc)
    coordinates = {
        1: (28.61, 77.21),
        10: (26.9, 75.8),
        11: (26.9, 75.9),
        12: (27.0, 75.9),
        13: (27.0, 75.8),
        20: (28.0, 77.0),
        21: (28.0, 77.1),
        22: (28.1, 77.1),
        23: (28.1, 77.0),
        24: (28.02, 77.01),
        25: (28.02, 77.03),
        26: (28.04, 77.03),
        27: (28.04, 77.01),
    }
    refs: dict[int, osmium.osm.NodeRef] = {}
    for node_id, (latitude, longitude) in coordinates.items():
        location = osmium.osm.Location(longitude, latitude)
        tags = {}
        if node_id == 1:
            tags = {
                "tourism": "museum",
                "name": "City Museum",
                "alt_name": "Museum of the City",
                "addr:city": "Delhi",
                "addr:state": "Delhi",
                "opening_hours": "Mo-Su 09:00-17:00",
            }
        writer.add_node(
            osmium.osm.mutable.Node(
                id=node_id,
                location=location,
                tags=tags,
                timestamp=source_timestamp,
                version=1,
            )
        )
        refs[node_id] = osmium.osm.NodeRef(ref=node_id, location=location)

    unnamed_location = osmium.osm.Location(77.22, 28.62)
    writer.add_node(
        osmium.osm.mutable.Node(
            id=2,
            location=unnamed_location,
            tags={"natural": "waterfall"},
            timestamp=source_timestamp,
            version=1,
        )
    )
    unrelated_location = osmium.osm.Location(77.23, 28.63)
    writer.add_node(
        osmium.osm.mutable.Node(
            id=3,
            location=unrelated_location,
            tags={"building": "office", "name": "Generic Office"},
            timestamp=source_timestamp,
            version=1,
        )
    )

    writer.add_way(
        osmium.osm.mutable.Way(
            id=100,
            nodes=[refs[node_id] for node_id in (10, 11, 12, 13, 10)],
            tags={"historic": "castle", "name": "Hill Fort"},
            timestamp=source_timestamp,
            version=1,
        )
    )
    writer.add_way(
        osmium.osm.mutable.Way(
            id=101,
            nodes=[refs[node_id] for node_id in (20, 21, 22, 23, 20)],
            tags={},
            timestamp=source_timestamp,
            version=1,
        )
    )
    writer.add_way(
        osmium.osm.mutable.Way(
            id=102,
            nodes=[refs[node_id] for node_id in (24, 25, 26, 27, 24)],
            tags={},
            timestamp=source_timestamp,
            version=1,
        )
    )
    writer.add_relation(
        osmium.osm.mutable.Relation(
            id=200,
            members=[("w", 101, "outer"), ("w", 102, "inner")],
            tags={
                "type": "multipolygon",
                "tourism": "attraction",
                "name": "Garden Grounds",
            },
            timestamp=source_timestamp,
            version=1,
        )
    )
    writer.close()
    return path


def test_tourism_filter_keeps_specific_places_and_excludes_generic_features():
    relevant = [
        {"tourism": "museum"},
        {"historic": "castle"},
        {"amenity": "place_of_worship"},
        {"natural": "waterfall"},
        {"waterway": "waterfall"},
        {"leisure": "nature_reserve"},
        {"shop": "mall"},
        {"sport": "climbing"},
        {"route": "hiking"},
        {"tourism": "hotel", "name": "Source Hotel"},
        {"amenity": "restaurant", "name": "Source Restaurant"},
    ]
    irrelevant = [
        {"building": "residential"},
        {"highway": "primary"},
        {"office": "company"},
        {"industrial": "warehouse"},
        {"shop": "supermarket"},
        {"sport": "soccer"},
    ]

    assert all(is_tourism_relevant(tags) for tags in relevant)
    assert not any(is_tourism_relevant(tags) for tags in irrelevant)


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"waterway": "waterfall"}, TourismCategory.LAKE_WATERFALL),
        ({"man_made": "lighthouse"}, TourismCategory.VIEWPOINT),
        ({"heritage": "2"}, TourismCategory.HISTORIC_MONUMENT),
        ({"sport": "climbing"}, TourismCategory.TREKKING_ADVENTURE),
        ({"tourism": "gallery"}, TourismCategory.MUSEUM),
        ({"tourism": "picnic_site"}, TourismCategory.EXPERIENCE_ACTIVITY),
    ],
)
def test_osm_category_mapping_covers_relevant_import_tags(tags, expected):
    assert map_osm_tags(tags).category == expected


def test_entity_identity_name_alternate_names_and_attribution_are_source_based():
    place, reason = _make_place(
        "node",
        17,
        {
            "tourism": "museum",
            "name": "Museum",
            "alt_name": "Museum Annex; Gallery Annex",
        },
        (28.5, 77.2),
        datetime(2026, 11, 27, tzinfo=timezone.utc),
    )

    assert reason is None
    assert place.id == "osm-node-17"
    assert place.provenance.source_name == "OpenStreetMap"
    assert place.provenance.source_identifier == "node/17"
    assert place.alternate_names == ["Museum Annex", "Gallery Annex"]
    assert place.provenance.license == "Open Database License (ODbL) 1.0"
    assert "OpenStreetMap contributors" in place.provenance.attribution
    assert place.description is None
    assert place.estimated_cost is None
    assert place.visit_duration_minutes is None


def test_missing_names_and_invalid_coordinates_are_rejected_without_fabrication():
    unnamed, name_reason = _make_place(
        "node",
        1,
        {"natural": "waterfall"},
        (28.0, 77.0),
        datetime.now(timezone.utc),
    )
    invalid, coordinate_reason = _make_place(
        "node",
        2,
        {"tourism": "museum", "name": "Museum"},
        None,
        datetime.now(timezone.utc),
    )

    assert unnamed is None and name_reason == "missing_name"
    assert invalid is None and coordinate_reason == "missing_or_invalid_coordinates"

    location = SimpleNamespace(valid=lambda: True, lat=float("nan"), lon=77.0)
    assert _coordinates(location) is None


def test_streaming_import_extracts_nodes_ways_and_relations_with_centroids(tmp_path):
    pbf = _write_test_pbf(tmp_path / "sample.pbf")
    database = tmp_path / "places.sqlite3"

    stats = run_import(
        pbf,
        batch_size=1,
        db_path=database,
        location_index_type="flex_mem",
        progress_every=3,
    )

    assert stats.status == "completed"
    assert stats.records_imported == 3
    assert stats.batches_written == 3
    assert stats.records_rejected > 0
    assert stats.skipped_by_reason["missing_name"] == 1
    assert stats.skipped_by_reason["not_tourism_relevant"] > 0
    assert stats.category_distribution == {
        "experience_activity": 1,
        "fort_palace": 1,
        "museum": 1,
    }
    assert count_places(database) == 3

    node = get_place_by_source_id("OpenStreetMap", "node/1", database)
    way = get_place_by_source_id("OpenStreetMap", "way/100", database)
    relation = get_place_by_source_id("OpenStreetMap", "relation/200", database)
    assert node.city == "Delhi"
    assert node.state == "Delhi"
    assert node.opening_hours == "Mo-Su 09:00-17:00"
    assert node.provenance.source_updated_at == datetime(
        2025, 5, 4, tzinfo=timezone.utc
    )
    assert (way.latitude, way.longitude) == pytest.approx((26.95, 75.85))
    assert (relation.latitude, relation.longitude) == pytest.approx(
        (28.0508333333, 77.05125)
    )
    assert relation.provenance.source_identifier == "relation/200"
    assert relation.provenance.source_updated_at == datetime(
        2025, 5, 4, tzinfo=timezone.utc
    )


def test_repeat_import_upserts_same_osm_entities_without_duplicates(tmp_path):
    pbf = _write_test_pbf(tmp_path / "repeat.pbf")
    database = tmp_path / "places.sqlite3"

    first = run_import(pbf, db_path=database, location_index_type="flex_mem")
    second = run_import(pbf, db_path=database, location_index_type="flex_mem")

    assert first.records_imported == second.records_imported == 3
    assert count_places(database) == 3


def test_dry_run_batches_and_reports_without_creating_database(tmp_path):
    pbf = _write_test_pbf(tmp_path / "dry-run.pbf")
    database = tmp_path / "must-not-exist.sqlite3"

    stats = run_import(
        pbf,
        batch_size=2,
        dry_run=True,
        db_path=database,
        location_index_type="flex_mem",
    )

    assert stats.records_would_import == 3
    assert stats.records_imported == 0
    assert stats.batches_written == 0
    assert stats.category_distribution["museum"] == 1
    assert not database.exists()
    report = stats.as_report()
    assert report["status"] == "completed"
    assert report["duration_seconds"] >= 0
    assert report["records_would_import"] == 3


def test_duplicate_osm_callbacks_are_counted_and_only_processed_once(tmp_path):
    stats = ImportStats(
        input_path="synthetic.pbf",
        dry_run=True,
        started_at=datetime.now(timezone.utc).isoformat(),
    )
    handler, finish = _create_osmium_handler(
        stats,
        batch_size=10,
        limit=None,
        dry_run=True,
        db_path=tmp_path / "unused.sqlite3",
        progress_every=0,
        progress=None,
    )
    entity = SimpleNamespace(
        id=9,
        tags=[
            SimpleNamespace(k="tourism", v="museum"),
            SimpleNamespace(k="name", v="Duplicate Test"),
        ],
        location=SimpleNamespace(valid=lambda: True, lat=28.0, lon=77.0),
    )

    handler.node(entity)
    handler.node(entity)
    finish()

    assert stats.records_would_import == 1
    assert stats.skipped_by_reason["duplicate_source_identifier"] == 1


def test_limit_stops_after_requested_number_of_source_entities(tmp_path):
    pbf = _write_test_pbf(tmp_path / "limited.pbf")

    stats = run_import(
        pbf,
        limit=1,
        dry_run=True,
        db_path=tmp_path / "unused.sqlite3",
        location_index_type="flex_mem",
    )

    assert stats.limited
    assert stats.entities_processed == 1
    assert stats.records_would_import == 1


def test_input_validation_and_cli_errors_are_clear(tmp_path, capsys):
    missing = tmp_path / "missing.pbf"
    not_pbf = tmp_path / "input.osm"
    not_pbf.write_text("not a PBF", encoding="utf-8")
    directory = tmp_path / "directory.pbf"
    directory.mkdir()

    with pytest.raises(OSMImportError, match="does not exist"):
        validate_input_file(missing)
    with pytest.raises(OSMImportError, match="extension"):
        validate_input_file(not_pbf)
    with pytest.raises(OSMImportError, match="not a file"):
        validate_input_file(directory)
    assert main(["--input", str(missing)]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_unreadable_input_file_is_reported(tmp_path, monkeypatch):
    pbf = tmp_path / "unreadable.pbf"
    pbf.write_bytes(b"not empty")
    original_open = Path.open

    def deny_read(self, *args, **kwargs):
        if self == pbf:
            raise PermissionError("access denied")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_read)
    with pytest.raises(OSMImportError, match="not readable"):
        validate_input_file(pbf)


def test_invalid_pbf_is_not_accepted_and_cli_emits_json_report(tmp_path, capsys):
    invalid = tmp_path / "invalid.pbf"
    invalid.write_bytes(b"not an OSM PBF")
    with pytest.raises(OSMImportError, match="Could not parse PBF"):
        run_import(invalid, location_index_type="flex_mem")

    pbf = _write_test_pbf(tmp_path / "cli.pbf")
    database = tmp_path / "places.sqlite3"
    report = tmp_path / "reports" / "import.json"
    result = main(
        [
            "--input",
            str(pbf),
            "--dry-run",
            "--database",
            str(database),
            "--report",
            str(report),
            "--progress-every",
            "0",
        ]
    )

    assert result == 0
    assert not database.exists()
    report_data = json.loads(report.read_text(encoding="utf-8"))
    assert report_data["status"] == "completed"
    assert report_data["records_would_import"] == 3
    assert report_data["skipped_by_reason"]["missing_name"] == 1
    assert "Import status: completed" in capsys.readouterr().out


def test_repository_errors_abort_import_and_surface_partial_stats(tmp_path, monkeypatch):
    pbf = _write_test_pbf(tmp_path / "write-error.pbf")
    stats = ImportStats(
        input_path=str(pbf),
        dry_run=False,
        started_at=datetime.now(timezone.utc).isoformat(),
    )

    def fail_write(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("app.tools.import_osm.upsert_places", fail_write)
    with pytest.raises(OSMImportError, match="Transactional repository upsert failed"):
        run_import(
            pbf,
            batch_size=1,
            db_path=tmp_path / "places.sqlite3",
            location_index_type="flex_mem",
            stats=stats,
        )

    assert stats.status == "failed"
    assert stats.records_imported == 0
    assert stats.duration_seconds >= 0
