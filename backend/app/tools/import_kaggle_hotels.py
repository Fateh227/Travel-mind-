"""Rights-gated importer for the inspected Kaggle hotel CSV.

The source is intentionally not part of normal startup or API behavior.  The
caller must independently confirm reuse rights before any database write.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from collections import Counter
from pathlib import Path

from app.database.places import upsert_places
from app.schemas.place import (
    PlaceProvenance,
    PlaceRecord,
    ProvenanceKind,
    TourismCategory,
)


SOURCE_NAME = "Kaggle: aakashshinde1507/hotels-in-india"
SOURCE_URL = "https://www.kaggle.com/datasets/aakashshinde1507/hotels-in-india"
REQUIRED_COLUMNS = {
    "Hotel Name",
    "Place",
    "description",
    "Condition",
    "Rating",
    "Total Reviews",
}
SUPPORTED_CITIES = {
    "agra": "Agra",
    "delhi": "Delhi",
    "goa": "Goa",
    "jaipur": "Jaipur",
    "manali": "Manali",
    "udaipur": "Udaipur",
    "varanasi": "Varanasi",
}


def _canonical_city(place: str) -> str | None:
    """Accept an exact city or a clearly city-suffixed locality only."""
    normalized = " ".join(place.casefold().replace(",", " ").split())
    if normalized in SUPPORTED_CITIES:
        return SUPPORTED_CITIES[normalized]
    for key, display in SUPPORTED_CITIES.items():
        if normalized.endswith(f" {key}"):
            return display
    return None


def _record(row: dict[str, str], city: str) -> PlaceRecord:
    name = " ".join(row["Hotel Name"].split())
    identity = f"{name.casefold()}|{city.casefold()}"
    identifier = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
    raw_values = {
        "dataset_place": row["Place"].strip(),
        "description": row["description"].strip(),
        "condition": row["Condition"].strip(),
        "rating": row["Rating"].strip(),
        "total_reviews": row["Total Reviews"].strip(),
    }
    return PlaceRecord(
        id=f"kaggle-hotel:{identifier}",
        name=name,
        city=city,
        raw_tags={key: value for key, value in raw_values.items() if value},
        category=TourismCategory.HOTEL,
        subcategory="hotel-directory-record",
        tourism_relevance=True,
        provenance=PlaceProvenance(
            source_name=SOURCE_NAME,
            source_identifier=identifier,
            kind=ProvenanceKind.OTHER,
            source_url=SOURCE_URL,
            attribution=(
                "Kaggle dataset record; reuse rights and attribution must be "
                "independently confirmed before publication."
            ),
        ),
        quality_flags=["no_coordinates", "no_address", "no_price_data"],
    )


def import_csv(
    input_path: str | Path,
    db_path: str | Path | None = None,
    *,
    confirm_rights: bool = False,
    dry_run: bool = False,
) -> dict[str, int]:
    if not confirm_rights:
        raise PermissionError(
            "Refusing to import: independently confirm dataset reuse rights and "
            "run again with --confirm-rights."
        )

    stats = Counter(rows=0, accepted=0, skipped_missing=0, skipped_unsupported=0, duplicates=0)
    records: list[PlaceRecord] = []
    identities: set[str] = set()
    with Path(input_path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = set(reader.fieldnames or [])
        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ValueError(f"CSV is missing required columns: {sorted(missing)}")
        for row in reader:
            stats["rows"] += 1
            name = " ".join((row.get("Hotel Name") or "").split())
            place = " ".join((row.get("Place") or "").split())
            if not name or not place:
                stats["skipped_missing"] += 1
                continue
            city = _canonical_city(place)
            if city is None:
                stats["skipped_unsupported"] += 1
                continue
            identity = f"{name.casefold()}|{city.casefold()}"
            if identity in identities:
                stats["duplicates"] += 1
                continue
            identities.add(identity)
            records.append(_record(row, city))
            stats["accepted"] += 1

    if not dry_run:
        upsert_places(records, db_path)
    return dict(stats)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to hotel_details.csv")
    parser.add_argument("--database", default=None)
    parser.add_argument("--confirm-rights", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(import_csv(args.input, args.database, confirm_rights=args.confirm_rights, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
