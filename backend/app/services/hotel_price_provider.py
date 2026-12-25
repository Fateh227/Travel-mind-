"""Small boundary for a future authorized hotel-price provider.

No provider is configured or called by TravelMind today.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol


@dataclass(frozen=True)
class HotelPriceOffer:
    provider: str
    hotel_id: str
    hotel_name: str
    check_in: date
    check_out: date
    guests: int
    rooms: int
    currency: str
    room_type: str | None
    taxes_included: bool | None
    total_price: float
    retrieved_at: datetime
    expires_at: datetime | None
    booking_url: str | None
    availability_status: str
    source_url: str | None


class HotelPriceProvider(Protocol):
    provider_name: str

    def search(self, *, destination: str, check_in: date, check_out: date, guests: int, rooms: int) -> list[HotelPriceOffer]:
        ...


LIVE_HOTEL_PRICE_PROVIDER: HotelPriceProvider | None = None
