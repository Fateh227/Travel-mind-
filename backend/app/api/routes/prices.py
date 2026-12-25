from fastapi import APIRouter, HTTPException

from app.schemas.trip import PriceSearchRequest
from app.services.price_comparison import SearchRequest, compare_prices

router = APIRouter()


@router.post("/api/prices/search")
async def search_travel_prices(search: PriceSearchRequest):
    """Compare sample offers now; live provider adapters require credentials."""
    if search.checkOut <= search.checkIn:
        raise HTTPException(
            status_code=400,
            detail="Return date must be after the departure or check-in date.",
        )
    if search.kind == "transport" and not search.origin.strip():
        raise HTTPException(status_code=400, detail="Starting city is required for transport.")

    return await compare_prices(
        SearchRequest(
            kind=search.kind,
            origin=search.origin.strip(),
            destination=search.destination.strip(),
            check_in=search.checkIn,
            check_out=search.checkOut,
            guests=search.guests,
            mode=search.mode,
        )
    )
