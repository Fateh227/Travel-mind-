from typing import Protocol


class PriceProvider(Protocol):
    """Base contract for pricing adapters; implemented in later phases."""

    name: str

    async def search(self, request):
        raise NotImplementedError
