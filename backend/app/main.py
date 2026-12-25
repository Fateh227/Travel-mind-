from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.assistant import router as assistant_router
from app.api.routes.accounts import router as accounts_router
from app.api.routes.places import router as places_router
from app.api.routes.prices import router as prices_router
from app.api.routes.trips import router as trips_router
from app.api.routes.watches import router as watches_router
from app.core.config import settings

app = FastAPI(
    title=settings.app_title,
    description=settings.app_description,
    version=settings.app_version,
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(trips_router)
app.include_router(accounts_router)
app.include_router(places_router)
app.include_router(prices_router)
app.include_router(watches_router)
app.include_router(assistant_router)


@app.get("/")
def home():
    return {
        "message": "Welcome to TravelMind!",
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "aiAvailable": bool(settings.groq_api_key),
    }
