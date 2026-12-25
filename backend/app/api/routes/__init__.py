from .assistant import router as assistant_router
from .prices import router as prices_router
from .places import router as places_router
from .trips import router as trips_router
from .watches import router as watches_router

__all__ = [
    "assistant_router",
    "places_router",
    "prices_router",
    "trips_router",
    "watches_router",
]
