from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.schemas.attraction import AttractionRecord
from app.services.attractions import ATTRACTION_CATALOG, get_attractions
from app.services.catalogue_validation import validate_attraction_catalogue


def valid_record():
    return deepcopy(ATTRACTION_CATALOG["jaipur"][0])


def test_valid_record_is_accepted_and_unknown_factual_data_is_explicit():
    record = AttractionRecord.model_validate(valid_record())

    assert record.id == "jaipur-amber-fort"
    assert record.record_type == "place"
    assert record.estimated_duration_minutes is None
    assert record.duration_status == "missing"
    assert record.estimated_cost_per_person is None
    assert record.cost_status == "missing"
    assert record.coordinates is None
    assert record.verification_status == "unverified_editorial"


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda data: data.pop("description"), "description"),
        (lambda data: data.update(id=""), "id"),
        (lambda data: data.update(name=" "), "name"),
        (lambda data: data.update(category="tourism"), "category"),
        (lambda data: data.update(interests="heritage"), "interests"),
        (lambda data: data.update(interests=["Heritage"]), "Interest tags"),
        (
            lambda data: data.update(
                estimated_duration_minutes=0,
                duration_status="editorial_estimate",
            ),
            "greater than 0",
        ),
        (lambda data: data.update(estimated_cost_per_person=-1), "greater than or equal to 0"),
        (lambda data: data.update(crowd_level=6), "less than or equal to 5"),
        (lambda data: data.update(coordinates={"latitude": 91, "longitude": 0}), "less than or equal to 90"),
        (lambda data: data.update(coordinates={"latitude": "12.5", "longitude": 0}), "Coordinates must be numeric"),
        (lambda data: data.update(verification_status="trusted"), "verification_status"),
    ],
)
def test_invalid_record_fields_are_rejected(mutate, message):
    data = valid_record()
    mutate(data)

    with pytest.raises(ValidationError, match=message):
        AttractionRecord.model_validate(data)


def test_unknown_optional_data_is_accepted_and_status_must_match_value():
    data = valid_record()
    data["estimated_duration_minutes"] = 45
    data["duration_status"] = "editorial_estimate"
    data["estimated_cost_per_person"] = 0
    data["cost_status"] = "editorial_estimate"
    data["coordinates"] = {"latitude": 12, "longitude": 77}

    record = AttractionRecord.model_validate(data)

    assert record.estimated_duration_minutes == 45
    assert record.estimated_cost_per_person == 0
    assert record.coordinates.latitude == 12

    inconsistent = valid_record()
    inconsistent["estimated_duration_minutes"] = 45
    with pytest.raises(ValidationError, match="Duration status"):
        AttractionRecord.model_validate(inconsistent)


@pytest.mark.parametrize(
    ("verification_status", "source_url", "last_verified"),
    [
        ("verified", None, None),
        ("source_checked", "https://example.com/place", None),
        ("verified", "https://example.com/place", None),
    ],
)
def test_verified_provenance_requires_url_and_verification_date(
    verification_status,
    source_url,
    last_verified,
):
    data = valid_record()
    data["verification_status"] = verification_status
    data["source_url"] = source_url
    data["last_verified"] = last_verified

    with pytest.raises(ValidationError, match="source URL and verification date"):
        AttractionRecord.model_validate(data)


def test_source_verified_estimate_requires_checked_record():
    data = valid_record()
    data["estimated_cost_per_person"] = 100
    data["cost_status"] = "source_verified"

    with pytest.raises(ValidationError, match="Source-verified estimates"):
        AttractionRecord.model_validate(data)


def test_catalogue_rejects_invalid_key_and_destination_mismatch():
    data = valid_record()
    data["destination"] = "Delhi"
    mismatch = validate_attraction_catalogue({"jaipur": [data]})
    assert "destination_mismatch" in {item["code"] for item in mismatch["errors"]}

    invalid_key = validate_attraction_catalogue({"atlantis": [valid_record()]})
    assert "invalid_destination_key" in {
        item["code"] for item in invalid_key["errors"]
    }

    invalid_record_destination = valid_record()
    invalid_record_destination["destination"] = "Atlantis"
    invalid = validate_attraction_catalogue({"jaipur": [invalid_record_destination]})
    assert "invalid_record_destination" in {
        item["code"] for item in invalid["errors"]
    }


def test_catalogue_rejects_duplicate_ids_and_warns_duplicate_attraction_names():
    first = valid_record()
    duplicate_id = deepcopy(first)
    duplicate_id["name"] = "Different Record"
    duplicate_id["id"] = first["id"]
    duplicate_name = deepcopy(first)
    duplicate_name["id"] = "jaipur-amber-fort-copy"

    result = validate_attraction_catalogue(
        {"jaipur": [first, duplicate_id, duplicate_name]}
    )

    assert "duplicate_id" in {item["code"] for item in result["errors"]}
    assert "duplicate_attraction_name" in {
        item["code"] for item in result["warnings"]
    }


def test_production_catalogue_passes_integrity_and_reports_missing_data_as_warnings():
    result = validate_attraction_catalogue()

    assert result["errors"] == []
    assert result["info"][0]["total_records"] == 50
    assert result["info"][0]["destination_counts"] == {
        "jaipur": 8,
        "delhi": 8,
        "agra": 7,
        "goa": 8,
        "manali": 7,
        "udaipur": 6,
        "varanasi": 6,
    }
    assert result["info"][0]["record_type_counts"] == {
        "area": 6,
        "experience": 5,
        "place": 39,
    }
    assert any(
        warning["code"] == "unverified_provenance"
        for warning in result["warnings"]
    )
    warnings = [
        warning for warning in result["warnings"]
        if warning["code"] == "optional_data_missing"
    ]
    assert {warning["message"].split(" have no ")[1].split(";")[0] for warning in warnings} == {
        "estimated_duration_minutes",
        "estimated_cost_per_person",
        "crowd_level",
        "suitable_time_of_day",
        "coordinates",
        "source_url",
        "last_verified",
    }


def test_catalogue_record_dictionaries_remain_planner_compatible():
    records = get_attractions("Jaipur")
    record = records[0]

    assert len(records) == 8
    assert isinstance(record, dict)
    assert record["record_type"] == "place"
    assert record["interests"] == ["heritage", "history", "architecture"]
    assert record["estimated_duration_minutes"] is None
    assert record["estimated_cost_per_person"] is None
    assert record["verification_status"] == "unverified_editorial"
    assert len(ATTRACTION_CATALOG["jaipur"]) == 8
