"""Read-only report for the interrupted OSM accommodation import."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter


DB = "travelmind.db"


def norm(value: str | None) -> str:
    return " ".join((value or "").casefold().replace(",", " ").split())


def main() -> None:
    db = sqlite3.connect(DB)
    # The category is authoritative for imported accommodations; payload is
    # used only to count the original OSM tourism tag and normalized names.
    all_rows = db.execute(
        """
        SELECT place_id, name, city, state, latitude, longitude, category,
               payload_json
        FROM places
        WHERE active = 1 AND discoverable = 1
          AND source_name = 'OpenStreetMap'
        """
    ).fetchall()
    accommodations = []
    for row in all_rows:
        payload = json.loads(row[7])
        if payload.get("category") in {"hotel"}:
            accommodations.append((row, payload))
    by_type = Counter(payload.get("raw_tags", {}).get("tourism", "unknown").casefold() for _, payload in accommodations)
    names = Counter(norm(row[1]) for row, _ in accommodations)
    duplicate_name_groups = sum(1 for name, count in names.items() if name and count > 1)
    duplicate_rows = sum(count - 1 for name, count in names.items() if name and count > 1)

    def city_count(values: set[str]) -> int:
        return sum(1 for row, _ in accommodations if norm(row[2]) in values)

    def state_count(values: set[str]) -> int:
        return sum(1 for row, _ in accommodations if norm(row[3]) in values)

    result = {
        "committed_osm_hotel_records": len(accommodations),
        "committed_osm_accommodation_category_records": len(accommodations),
        "by_osm_tourism_tag": dict(sorted(by_type.items())),
        "states": len({norm(row[3]) for row, _ in accommodations if norm(row[3])}),
        "cities": len({norm(row[2]) for row, _ in accommodations if norm(row[2])}),
        "missing_city": sum(not norm(row[2]) for row, _ in accommodations),
        "missing_state": sum(not norm(row[3]) for row, _ in accommodations),
        "missing_coordinates": sum(row[4] is None or row[5] is None for row, _ in accommodations),
        "duplicate_normalized_name_groups": duplicate_name_groups,
        "duplicate_normalized_name_rows_beyond_first": duplicate_rows,
        "seven_destinations": {
            "Jaipur": city_count({"jaipur"}),
            "Delhi": city_count({"delhi", "new delhi"}),
            "Agra": city_count({"agra", "district agra"}),
            "Goa": state_count({"goa"}),
            "Manali": city_count({"manali", "old manali"}),
            "Udaipur": city_count({"udaipur"}),
            "Varanasi": city_count({"varanasi", "vanarasi"}),
        },
        "other_major_cities": {
            "Mumbai": city_count({"mumbai"}),
            "Bengaluru": city_count({"bengaluru", "bangalore"}),
            "Hyderabad": city_count({"hyderabad"}),
            "Pune": city_count({"pune"}),
            "Shimla": city_count({"shimla"}),
            "Rishikesh": city_count({"rishikesh"}),
        },
        "total_active_discoverable_records": db.execute(
            "SELECT count(1) FROM places WHERE active = 1 AND discoverable = 1"
        ).fetchone()[0],
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
