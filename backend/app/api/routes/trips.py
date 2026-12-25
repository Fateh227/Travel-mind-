from datetime import date

from fastapi import APIRouter, HTTPException

from app.schemas.trip import TripRequest
from app.services.attractions import resolve_destination
from app.services.planning import build_trip_response

router = APIRouter()


@router.post("/api/trips/plan")
def create_trip_plan(trip: TripRequest):
    if trip.startDate < date.today():
        raise HTTPException(status_code=400, detail="Start date cannot be in the past.")
    if trip.endDate < trip.startDate:
        raise HTTPException(status_code=400, detail="Return date must be on or after the departure date.")

    trip_days = (trip.endDate - trip.startDate).days + 1
    if trip_days > 30:
        raise HTTPException(status_code=400, detail="For this demo, trips can be up to 30 days long.")
    resolution = resolve_destination(trip.destination)
    if resolution.status == "ambiguous":
        candidates = ", ".join(candidate.title() for candidate in resolution.candidates)
        raise HTTPException(
            status_code=400,
            detail=(
                f"Destination '{trip.destination}' is ambiguous between supported "
                f"destinations: {candidates}. Please enter one destination by name."
            ),
        )
    if resolution.status != "resolved":
        raise HTTPException(
            status_code=400,
            detail=f"Planning is unavailable for destination '{trip.destination}'. It is not in the supported destination catalogue.",
        )

    return build_trip_response(trip)
