from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import gc
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from typing import Callable, Iterable, Sequence
from urllib.parse import urlparse

import osmium
from pydantic import ValidationError

from app.database.places import upsert_places
from app.schemas.place import (
    PlaceProvenance,
    PlaceRecord,
    PlaceRecordType,
    ProvenanceKind,
    TourismCategory,
    assess_place_quality,
)
from app.services.place_categories import map_osm_tags


SOURCE_NAME = "OpenStreetMap"
OSM_LICENSE = "Open Database License (ODbL) 1.0"
OSM_ATTRIBUTION = "© OpenStreetMap contributors"
OSM_URL = "https://www.openstreetmap.org"
DEFAULT_BATCH_SIZE = 1000
DEFAULT_PROGRESS_EVERY = 100_000
MAX_BATCH_SIZE = 10_000

TOURISM_VALUES = {
    "attraction",
    "museum",
    "gallery",
    "viewpoint",
    "zoo",
    "aquarium",
    "theme_park",
    "artwork",
    "picnic_site",
    "camp_site",
    "hotel",
    "hostel",
    "guest_house",
    "motel",
    "alpine_hut",
}
HISTORIC_VALUES = {
    "archaeological_site",
    "battlefield",
    "castle",
    "city_gate",
    "fort",
    "manor",
    "memorial",
    "monument",
    "ruins",
    "wayside_shrine",
}
NATURAL_VALUES = {
    "beach",
    "cave_entrance",
    "coastline",
    "hot_spring",
    "mountain",
    "peak",
    "volcano",
    "waterfall",
}
LEISURE_VALUES = {"park", "garden", "nature_reserve"}
ACCOMMODATION_VALUES = {"hotel", "guest_house", "hostel", "motel"}


class OSMImportError(Exception):
    """Raised when an import cannot be safely completed."""


class _LimitReached(Exception):
    pass


@dataclass
class ImportStats:
    input_path: str
    dry_run: bool
    started_at: str
    entities_processed: int = 0
    records_imported: int = 0
    records_would_import: int = 0
    records_rejected: int = 0
    skipped_by_reason: Counter[str] = field(default_factory=Counter)
    category_distribution: Counter[str] = field(default_factory=Counter)
    batches_written: int = 0
    limited: bool = False
    status: str = "running"
    duration_seconds: float = 0.0
    finished_at: str | None = None
    location_index_path: str | None = None

    def reject(self, reason: str) -> None:
        self.records_rejected += 1
        self.skipped_by_reason[reason] += 1

    def as_report(self) -> dict[str, object]:
        result = asdict(self)
        result["skipped_by_reason"] = dict(sorted(self.skipped_by_reason.items()))
        result["category_distribution"] = dict(sorted(self.category_distribution.items()))
        return result


def _nonnegative_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if result < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return result


@dataclass(frozen=True)
class _PendingRelation:
    identifier: int
    tags: dict[str, str]
    source_updated_at: datetime | None


def validate_input_file(input_path: str | Path) -> Path:
    path = Path(input_path).expanduser()
    if path.suffix.casefold() != ".pbf":
        raise OSMImportError("Input must be an OpenStreetMap PBF file with a .pbf extension.")
    if not path.exists():
        raise OSMImportError(f"Input PBF does not exist: {path}")
    if not path.is_file():
        raise OSMImportError(f"Input path is not a file: {path}")
    try:
        with path.open("rb") as source:
            if not source.read(1):
                raise OSMImportError(f"Input PBF is empty: {path}")
    except OSError as exc:
        raise OSMImportError(f"Input PBF is not readable: {path}: {exc}") from exc
    return path.resolve()


def is_tourism_relevant(tags: dict[str, str]) -> bool:
    normalized = {key.casefold(): value.strip().casefold() for key, value in tags.items()}
    if normalized.get("tourism") in TOURISM_VALUES:
        return True
    if normalized.get("historic") in HISTORIC_VALUES:
        return True
    if "heritage" in normalized and normalized["heritage"]:
        return True
    if normalized.get("amenity") == "place_of_worship":
        return True
    if normalized.get("amenity") in {"restaurant", "fast_food", "cafe"}:
        return True
    if normalized.get("leisure") in LEISURE_VALUES:
        return True
    if normalized.get("natural") in NATURAL_VALUES:
        return True
    if normalized.get("water") == "lake" or normalized.get("waterway") == "waterfall":
        return True
    if normalized.get("boundary") == "national_park":
        return True
    if normalized.get("man_made") == "lighthouse":
        return True
    if normalized.get("amenity") == "marketplace" or normalized.get("shop") == "mall":
        return True
    if normalized.get("sport") == "climbing":
        return True
    if normalized.get("route") == "hiking":
        return True
    return False


def is_accommodation(tags: dict[str, str]) -> bool:
    normalized = {key.casefold(): value.strip().casefold() for key, value in tags.items()}
    return normalized.get("tourism") in ACCOMMODATION_VALUES


def _entity_tags(entity: object) -> dict[str, str]:
    return {str(tag.k): str(tag.v) for tag in entity.tags}


def _coordinates(location: object) -> tuple[float, float] | None:
    try:
        if not location.valid():
            return None
        latitude = float(location.lat)
        longitude = float(location.lon)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None
    return latitude, longitude


def _source_updated_at(entity: object) -> datetime | None:
    try:
        timestamp = entity.timestamp
        version = int(entity.version)
    except (AttributeError, TypeError, ValueError):
        return None
    if (
        version <= 0
        or not isinstance(timestamp, datetime)
        or timestamp.tzinfo is None
        or timestamp.utcoffset() is None
        or timestamp <= datetime(1970, 1, 1, tzinfo=timezone.utc)
    ):
        return None
    return timestamp


def _ring_centroid(ring: Iterable[object]) -> tuple[float, float, float] | None:
    coordinates = [
        point
        for node in ring
        if (point := _coordinates(node.location)) is not None
    ]
    if len(coordinates) < 4 or coordinates[0] != coordinates[-1]:
        return None
    xy = [(longitude, latitude) for latitude, longitude in coordinates]
    cross_sum = 0.0
    longitude_sum = 0.0
    latitude_sum = 0.0
    for (x1, y1), (x2, y2) in zip(xy, xy[1:]):
        cross = x1 * y2 - x2 * y1
        cross_sum += cross
        longitude_sum += (x1 + x2) * cross
        latitude_sum += (y1 + y2) * cross
    if math.isclose(cross_sum, 0.0, abs_tol=1e-12):
        return None
    return (
        latitude_sum / (3 * cross_sum),
        longitude_sum / (3 * cross_sum),
        abs(cross_sum) / 2,
    )


def _area_centroid(area: object) -> tuple[float, float] | None:
    weighted_latitude = 0.0
    weighted_longitude = 0.0
    total_area = 0.0
    for outer_ring in area.outer_rings():
        outer_result = _ring_centroid(outer_ring)
        if outer_result is None:
            continue
        outer_latitude, outer_longitude, outer_area = outer_result
        component_latitude = outer_latitude * outer_area
        component_longitude = outer_longitude * outer_area
        component_area = outer_area
        for inner_ring in area.inner_rings(outer_ring):
            inner_result = _ring_centroid(inner_ring)
            if inner_result is None:
                continue
            inner_latitude, inner_longitude, inner_area = inner_result
            component_latitude -= inner_latitude * inner_area
            component_longitude -= inner_longitude * inner_area
            component_area -= inner_area
        if component_area <= 0:
            continue
        weighted_latitude += component_latitude
        weighted_longitude += component_longitude
        total_area += component_area
    if math.isclose(total_area, 0.0, abs_tol=1e-12):
        return None
    return weighted_latitude / total_area, weighted_longitude / total_area


def _way_centroid(way: object) -> tuple[float, float] | None:
    coordinates = [_coordinates(node.location) for node in way.nodes]
    if not coordinates or any(point is None for point in coordinates):
        return None
    points = [point for point in coordinates if point is not None]
    if len(points) >= 4 and points[0] == points[-1]:
        result = _ring_centroid(way.nodes)
        if result is not None:
            return result[0], result[1]
    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def _alternate_names(tags: dict[str, str], primary_name: str) -> list[str]:
    values: list[str] = []
    for key in ("alt_name", "official_name", "short_name", "old_name", "name:en"):
        for value in tags.get(key, "").split(";"):
            candidate = value.strip()
            if candidate and candidate.casefold() != primary_name.casefold():
                values.append(candidate)
    unique = dict.fromkeys(values)
    return list(unique)[:50]


def _source_name(tags: dict[str, str]) -> str | None:
    for key in ("name", "name:en", "official_name"):
        name = tags.get(key, "").strip()
        if name:
            return name
    return None


def _valid_website(tags: dict[str, str]) -> str | None:
    value = (tags.get("website") or tags.get("contact:website") or "").strip()
    if not value:
        return None
    parsed = urlparse(value)
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _make_place(
    entity_type: str,
    osm_id: int,
    tags: dict[str, str],
    coordinate: tuple[float, float] | None,
    imported_at: datetime,
    source_updated_at: datetime | None = None,
    accommodation_only: bool = False,
) -> tuple[PlaceRecord | None, str | None]:
    if accommodation_only and not is_accommodation(tags):
        return None, "not_accommodation"
    if not is_tourism_relevant(tags):
        return None, "not_tourism_relevant"
    name = _source_name(tags)
    if name is None:
        return None, "missing_name"
    if coordinate is None and entity_type != "relation":
        return None, "missing_or_invalid_coordinates"

    source_identifier = f"{entity_type}/{osm_id}"
    mapping = map_osm_tags(tags)
    if not isinstance(mapping.category, TourismCategory):
        return None, "invalid_category_mapping"
    location = coordinate or (None, None)
    provenance = PlaceProvenance(
        source_name=SOURCE_NAME,
        source_identifier=source_identifier,
        kind=ProvenanceKind.OPENSTREETMAP,
        source_url=f"{OSM_URL}/{entity_type}/{osm_id}",
        license=OSM_LICENSE,
        attribution=OSM_ATTRIBUTION,
        imported_at=imported_at,
        source_updated_at=source_updated_at,
    )
    try:
        place = PlaceRecord.model_validate(
            {
                "id": f"osm-{entity_type}-{osm_id}",
                "name": name,
                "alternate_names": _alternate_names(tags, name),
                "state": tags.get("addr:state") or None,
                "city": tags.get("addr:city") or None,
                "district": tags.get("addr:district") or None,
                "latitude": location[0],
                "longitude": location[1],
                "raw_tags": tags,
                "category": mapping.category,
                "subcategory": mapping.subcategory,
                "record_type": (
                    PlaceRecordType.PLACE if entity_type == "node" else PlaceRecordType.AREA
                ),
                "tourism_relevance": True,
                "opening_hours": tags.get("opening_hours") or None,
                "website": _valid_website(tags),
                "contact_phone": tags.get("contact:phone") or tags.get("phone") or None,
                "provenance": provenance,
            }
        )
    except ValidationError:
        return None, "invalid_place_record"
    quality = assess_place_quality(place)
    return place.model_copy(update={"quality_flags": quality.flags}), None


def _positive_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if result <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return result


def _create_osmium_handler(
    stats: ImportStats,
    *,
    batch_size: int,
    limit: int | None,
    dry_run: bool,
    db_path: str | Path | None,
    progress_every: int,
    progress: Callable[[ImportStats], None] | None,
    accommodation_only: bool = False,
):
    batch: list[PlaceRecord] = []
    seen_source_ids: set[str] = set()
    pending_relations: dict[int, _PendingRelation] = {}
    imported_at = datetime.now(timezone.utc)

    def flush_batch() -> None:
        if not batch:
            return
        if dry_run:
            stats.records_would_import += len(batch)
        else:
            try:
                upsert_places(batch, db_path=db_path)
            except Exception as exc:
                identifiers = ", ".join(
                    place.provenance.source_identifier for place in batch[:5]
                )
                raise OSMImportError(
                    f"Transactional repository upsert failed for batch starting "
                    f"with [{identifiers}]: {exc}"
                ) from exc
            stats.records_imported += len(batch)
            stats.batches_written += 1
        batch.clear()

    def consider(
        entity_type: str,
        osm_id: int,
        tags: dict[str, str],
        coordinate: tuple[float, float] | None,
        source_updated_at: datetime | None = None,
    ) -> None:
        place, reason = _make_place(
            entity_type,
            osm_id,
            tags,
            coordinate,
            imported_at,
            source_updated_at,
            accommodation_only,
        )
        if place is None:
            stats.reject(reason or "unknown_rejection")
            return
        source_identifier = place.provenance.source_identifier
        if source_identifier in seen_source_ids:
            stats.reject("duplicate_source_identifier")
            return
        seen_source_ids.add(source_identifier)
        stats.category_distribution[place.category.value] += 1
        batch.append(place)
        if len(batch) >= batch_size:
            flush_batch()

    def process_area(area: object) -> None:
        area_id = int(area.id)
        if area_id % 2 == 0:
            return
        relation_id = int(area.orig_id())
        pending_relation = pending_relations.pop(relation_id, None)
        if pending_relation is None:
            return
        tags = _entity_tags(area)
        consider(
            "relation",
            relation_id,
            tags,
            _area_centroid(area),
            pending_relation.source_updated_at,
        )

    class ImportHandler(osmium.SimpleHandler):
        def _count_entity(self) -> None:
            if limit is not None and stats.entities_processed >= limit:
                raise _LimitReached
            stats.entities_processed += 1
            if progress and progress_every and stats.entities_processed % progress_every == 0:
                progress(stats)

        def node(self, node: object) -> None:
            self._count_entity()
            tags = _entity_tags(node)
            consider(
                "node",
                int(node.id),
                tags,
                _coordinates(node.location),
                _source_updated_at(node),
            )

        def way(self, way: object) -> None:
            self._count_entity()
            tags = _entity_tags(way)
            consider("way", int(way.id), tags, _way_centroid(way), _source_updated_at(way))

        def relation(self, relation: object) -> None:
            self._count_entity()
            tags = _entity_tags(relation)
            if accommodation_only and not is_accommodation(tags):
                stats.reject("not_accommodation")
                return
            if not is_tourism_relevant(tags):
                stats.reject("not_tourism_relevant")
                return
            if _source_name(tags) is None:
                stats.reject("missing_name")
                return
            pending_relations[int(relation.id)] = _PendingRelation(
                identifier=int(relation.id),
                tags=tags,
                source_updated_at=_source_updated_at(relation),
            )

    if limit is None:
        class AreaImportHandler(ImportHandler):
            def area(self, area: object) -> None:
                process_area(area)

        handler = AreaImportHandler()
    else:
        handler = ImportHandler()

    def finish() -> None:
        for relation in pending_relations.values():
            consider(
                "relation",
                relation.identifier,
                relation.tags,
                None,
                relation.source_updated_at,
            )
        pending_relations.clear()
        flush_batch()

    return handler, finish


def run_import(
    input_path: str | Path,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    limit: int | None = None,
    dry_run: bool = False,
    db_path: str | Path | None = None,
    work_dir: str | Path | None = None,
    progress_every: int = DEFAULT_PROGRESS_EVERY,
    location_index_type: str = "sparse_file_array",
    progress: Callable[[ImportStats], None] | None = None,
    stats: ImportStats | None = None,
    accommodation_only: bool = False,
) -> ImportStats:
    path = validate_input_file(input_path)
    if not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise OSMImportError(f"Batch size must be between 1 and {MAX_BATCH_SIZE}.")
    if limit is not None and limit <= 0:
        raise OSMImportError("Limit must be greater than zero.")
    if progress_every < 0:
        raise OSMImportError("Progress interval must be zero or greater.")
    if location_index_type not in osmium.index.map_types():
        raise OSMImportError(f"Unsupported pyosmium location index type: {location_index_type}")
    if work_dir is not None:
        work_path = Path(work_dir).expanduser()
        if not work_path.exists() or not work_path.is_dir():
            raise OSMImportError(f"Work directory must already exist and be a directory: {work_path}")
    else:
        work_path = None

    result = stats or ImportStats(
        input_path=str(path),
        dry_run=dry_run,
        started_at=datetime.now(timezone.utc).isoformat(),
    )
    started = time.monotonic()
    handler, finish = _create_osmium_handler(
        result,
        batch_size=batch_size,
        limit=limit,
        dry_run=dry_run,
        db_path=db_path,
        progress_every=progress_every,
        progress=progress,
        accommodation_only=accommodation_only,
    )
    try:
        source = osmium.io.File(str(path))
        source.parse_format("pbf")
        try:
            if limit is not None:
                handler.apply_file(source)
            else:
                index_argument = location_index_type
                if location_index_type in {"sparse_file_array", "dense_file_array"}:
                    index_parent = work_path or Path(tempfile.gettempdir())
                    index_directory = Path(
                        tempfile.mkdtemp(
                            prefix="travelmind-osm-index-",
                            dir=index_parent,
                        )
                    )
                    index_path = index_directory / "node-locations"
                    result.location_index_path = str(index_directory)
                    index_argument = f"{location_index_type},{index_path}"
                handler.apply_file(
                    source,
                    locations=True,
                    idx=index_argument,
                )
        except _LimitReached:
            result.limited = True
        finish()
    except OSMImportError:
        result.status = "failed"
        raise
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        result.status = "failed"
        raise OSMImportError(f"Could not parse PBF input {path}: {exc}") from exc
    finally:
        del handler
        gc.collect()
        result.duration_seconds = round(time.monotonic() - started, 3)
        result.finished_at = datetime.now(timezone.utc).isoformat()
    result.status = "completed"
    return result


def _write_report(path: Path, stats: ImportStats) -> None:
    report_path = path.expanduser()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(stats.as_report(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _print_summary(stats: ImportStats) -> None:
    persisted_or_would_import = (
        stats.records_would_import if stats.dry_run else stats.records_imported
    )
    print(f"Import status: {stats.status}")
    print(f"Source entities processed: {stats.entities_processed}")
    print(
        ("Records validated (dry run): " if stats.dry_run else "Records upserted: ")
        + str(persisted_or_would_import)
    )
    print(f"Records rejected/skipped: {stats.records_rejected}")
    print(f"Category distribution: {json.dumps(dict(sorted(stats.category_distribution.items())))}")
    if stats.skipped_by_reason:
        print(f"Skip reasons: {json.dumps(dict(sorted(stats.skipped_by_reason.items())))}")
    print(f"Duration: {stats.duration_seconds:.3f}s")
    if stats.limited:
        print("Limit reached; this was a bounded partial import.")
    if stats.location_index_path:
        print(f"Location index scratch directory: {stats.location_index_path}")


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stream tourism-relevant OpenStreetMap features from a PBF into TravelMind."
    )
    parser.add_argument("--input", required=True, help="Path to the source .pbf file.")
    parser.add_argument("--batch-size", type=_positive_int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--limit", type=_positive_int, help="Stop after this many source entities.")
    parser.add_argument("--report", type=Path, help="Write the final machine-readable JSON report here.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and validate without database writes.")
    parser.add_argument(
        "--accommodation-only",
        action="store_true",
        help="Import only named hotel, guest_house, hostel, and motel records.",
    )
    parser.add_argument("--database", type=Path, help="SQLite place database path; defaults to app settings.")
    parser.add_argument(
        "--work-dir",
        type=Path,
        help="Existing external directory for the disk-backed OSM node-location index.",
    )
    parser.add_argument(
        "--progress-every",
        type=_nonnegative_int,
        default=DEFAULT_PROGRESS_EVERY,
        help="Report progress every N source entities; set to 0 to disable.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    started_at = datetime.now(timezone.utc).isoformat()
    stats = ImportStats(
        input_path=args.input,
        dry_run=args.dry_run,
        started_at=started_at,
    )

    def report_progress(current: ImportStats) -> None:
        print(
            f"Processed {current.entities_processed:,} source entities; "
            f"{current.records_imported + current.records_would_import:,} records accepted.",
            file=sys.stderr,
            flush=True,
        )

    try:
        run_import(
            args.input,
            batch_size=args.batch_size,
            limit=args.limit,
            dry_run=args.dry_run,
            db_path=args.database,
            work_dir=args.work_dir,
            progress_every=args.progress_every,
            progress=report_progress,
            stats=stats,
            accommodation_only=args.accommodation_only,
        )
    except OSMImportError as exc:
        stats.status = "failed"
        stats.finished_at = datetime.now(timezone.utc).isoformat()
        _print_summary(stats)
        if args.report:
            try:
                _write_report(args.report, stats)
            except OSError as report_error:
                print(f"Could not write JSON report: {report_error}", file=sys.stderr)
        print(f"OSM import failed: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        stats.status = "failed"
        stats.finished_at = datetime.now(timezone.utc).isoformat()
        _print_summary(stats)
        if args.report:
            try:
                _write_report(args.report, stats)
            except OSError as report_error:
                print(f"Could not write JSON report: {report_error}", file=sys.stderr)
        print(f"OSM import failed: {exc}", file=sys.stderr)
        return 2

    _print_summary(stats)
    if args.report:
        try:
            _write_report(args.report, stats)
        except OSError as exc:
            print(f"Import completed, but report could not be written: {exc}", file=sys.stderr)
            return 2
        print(f"JSON report written to {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
