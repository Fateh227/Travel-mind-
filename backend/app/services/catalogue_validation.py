from collections import Counter
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from app.schemas.attraction import AttractionRecord
from app.services.attractions import ATTRACTION_CATALOG


OPTIONAL_FACT_FIELDS = (
    "estimated_duration_minutes",
    "estimated_cost_per_person",
    "crowd_level",
    "suitable_time_of_day",
    "coordinates",
    "source_url",
    "last_verified",
)


def validate_attraction_catalogue(
    catalogue: Mapping[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Validate catalogue structure and report errors, warnings, and coverage info."""
    records_by_destination = ATTRACTION_CATALOG if catalogue is None else catalogue
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    info: list[dict[str, Any]] = []
    valid_destinations = set(ATTRACTION_CATALOG)
    id_locations: dict[str, list[tuple[str, str]]] = {}
    name_locations: dict[tuple[str, str], list[str]] = {}
    valid_records: list[AttractionRecord] = []
    total_records = 0

    def issue(
        target: list[dict[str, Any]],
        code: str,
        message: str,
        *,
        destination: str | None = None,
        record_id: str | None = None,
    ) -> None:
        target.append({
            "code": code,
            "message": message,
            "destination": destination,
            "record_id": record_id,
        })

    if not isinstance(records_by_destination, Mapping):
        return {
            "errors": [{
                "code": "invalid_catalogue",
                "message": "Catalogue must be a mapping of destination keys to record lists.",
                "destination": None,
                "record_id": None,
            }],
            "warnings": [],
            "info": [],
        }

    for destination_key, rows in records_by_destination.items():
        if not isinstance(destination_key, str) or destination_key not in valid_destinations:
            issue(
                errors,
                "invalid_destination_key",
                f"'{destination_key}' is not a canonical catalogue destination key.",
                destination=str(destination_key),
            )
        if not isinstance(rows, list):
            issue(
                errors,
                "invalid_record_collection",
                "Destination records must be supplied as a list.",
                destination=str(destination_key),
            )
            continue

        for raw_record in rows:
            total_records += 1
            if not isinstance(raw_record, Mapping):
                issue(
                    errors,
                    "invalid_record",
                    "Attraction record must be a mapping.",
                    destination=str(destination_key),
                )
                continue

            raw_id = raw_record.get("id")
            raw_name = raw_record.get("name")
            if isinstance(raw_id, str) and raw_id.strip():
                id_locations.setdefault(raw_id.strip().casefold(), []).append(
                    (str(destination_key), raw_name.strip() if isinstance(raw_name, str) else "")
                )
            if isinstance(raw_name, str) and raw_name.strip():
                name_key = (str(destination_key).casefold(), raw_name.strip().casefold())
                name_locations.setdefault(name_key, []).append(
                    raw_id.strip() if isinstance(raw_id, str) else ""
                )

            try:
                record = AttractionRecord.model_validate(raw_record)
            except ValidationError as validation_error:
                issue(
                    errors,
                    "invalid_record_fields",
                    "; ".join(
                        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                        for item in validation_error.errors()
                    ),
                    destination=str(destination_key),
                    record_id=raw_id if isinstance(raw_id, str) else None,
                )
                continue

            if record.destination.casefold() not in valid_destinations:
                issue(
                    errors,
                    "invalid_record_destination",
                    f"Record destination '{record.destination}' is not a canonical catalogue key.",
                    destination=str(destination_key),
                    record_id=record.id,
                )
                continue
            if record.destination.casefold() != str(destination_key).casefold():
                issue(
                    errors,
                    "destination_mismatch",
                    f"Record destination '{record.destination}' does not match containing key '{destination_key}'.",
                    destination=str(destination_key),
                    record_id=record.id,
                )
                continue
            valid_records.append(record)

    for record_id, locations in id_locations.items():
        if len(locations) > 1:
            issue(
                errors,
                "duplicate_id",
                f"ID '{record_id}' occurs {len(locations)} times in the catalogue.",
                record_id=record_id,
            )

    for (destination, name), record_ids in name_locations.items():
        if len(record_ids) > 1:
            issue(
                warnings,
                "duplicate_attraction_name",
                f"Name '{name}' occurs {len(record_ids)} times under destination '{destination}'; review whether these are duplicate records.",
                destination=destination,
            )

    missing_counts: Counter[str] = Counter()
    for record in valid_records:
        for field in OPTIONAL_FACT_FIELDS:
            if getattr(record, field) is None:
                missing_counts[field] += 1
    for field, missing_count in sorted(missing_counts.items()):
        issue(
            warnings,
            "optional_data_missing",
            f"{missing_count} of {total_records} records have no {field}; records remain structurally acceptable.",
        )
    unverified_count = sum(
        record.verification_status == "unverified_editorial"
        for record in valid_records
    )
    if unverified_count:
        issue(
            warnings,
            "unverified_provenance",
            f"{unverified_count} records remain unverified editorial entries.",
        )

    destination_counts = {
        str(destination): len(rows) if isinstance(rows, list) else 0
        for destination, rows in records_by_destination.items()
    }
    record_type_counts = Counter(record.record_type for record in valid_records)
    info.append({
        "code": "catalogue_coverage",
        "message": (
            f"Validated {len(valid_records)} structurally valid records across "
            f"{len(destination_counts)} supplied destination keys."
        ),
        "total_records": total_records,
        "destination_counts": destination_counts,
        "record_type_counts": dict(sorted(record_type_counts.items())),
    })
    return {"errors": errors, "warnings": warnings, "info": info}
