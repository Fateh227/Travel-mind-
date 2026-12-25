from app.schemas.place import (
    PlaceProvenance,
    PlaceRecord,
    PlaceRecordType,
    ProvenanceKind,
)
from app.services.attractions import ATTRACTION_CATALOG
from app.services.place_categories import map_legacy_category


def legacy_attraction_to_place(record: dict, destination: str) -> PlaceRecord:
    """Adapt an editorial attraction without promoting unsourced fields to facts."""
    category = map_legacy_category(str(record.get("category") or ""))
    return PlaceRecord(
        id=str(record["id"]),
        name=str(record["name"]),
        city=destination,
        category=category.category,
        subcategory=category.subcategory,
        record_type=PlaceRecordType(str(record.get("record_type", "place"))),
        tourism_relevance=True,
        provenance=PlaceProvenance(
            source_name="travelmind_editorial",
            source_identifier=str(record["id"]),
            kind=ProvenanceKind.EDITORIAL,
            attribution="TravelMind editorial seed",
        ),
    )


def get_legacy_places() -> list[PlaceRecord]:
    return [
        legacy_attraction_to_place(record, destination.title())
        for destination, records in ATTRACTION_CATALOG.items()
        for record in records
    ]
