from fastapi import APIRouter

router = APIRouter()

WATCH_STORE: list[dict] = []


@router.get("/api/watches")
def list_watches():
    return {
        "watches": WATCH_STORE,
        "count": len(WATCH_STORE),
        "mode": "manual",
        "liveMonitoring": False,
        "message": "TravelMind currently supports manual price tracking only; live background monitoring requires a provider-approved integration.",
    }


@router.post("/api/watches")
def create_watch(payload: dict | None = None):
    data = payload or {}
    if not data:
        return {
            "message": "No watch details were supplied.",
            "watch": None,
            "mode": "manual",
            "liveMonitoring": False,
        }

    watch = {
        "id": data.get("id") or f"watch-{len(WATCH_STORE) + 1}",
        "kind": data.get("kind", "hotel"),
        "destination": data.get("destination") or "Selected destination",
        "origin": data.get("origin") or "",
        "mode": data.get("mode") or "flight",
        "targetPrice": float(data.get("targetPrice") or 0),
        "status": "manual",
        "manualTracking": True,
        "liveMonitoring": False,
        "lastCheckedAt": data.get("lastCheckedAt") or "not-yet-checked",
    }
    WATCH_STORE.append(watch)
    return {
        "message": "Watch created in manual mode. Live monitoring is not enabled without a provider-backed integration.",
        "watch": watch,
        "mode": "manual",
        "liveMonitoring": False,
    }
