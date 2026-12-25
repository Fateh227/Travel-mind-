import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


@dataclass(frozen=True)
class Settings:
    app_title: str = "TravelMind API"
    app_description: str = "Travel planning and deterministic budget estimates"
    app_version: str = "1.0.0"
    cors_origins: list[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv("CORS_ORIGINS", "").split(",")
            if origin.strip()
        ]
    )
    database_path: str = str(Path(__file__).resolve().parents[2] / "travelmind.db")
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    groq_base_url: str = field(
        default_factory=lambda: os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    )
    groq_model: str = field(
        default_factory=lambda: os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    )
    groq_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("GROQ_TIMEOUT_SECONDS", "20"))
    )


settings = Settings()
