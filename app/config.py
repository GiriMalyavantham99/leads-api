"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Runtime settings for the Leads API."""

    def __init__(self) -> None:
        self.supabase_url: str = os.getenv("SUPABASE_URL", "").strip()
        self.supabase_service_role_key: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        raw_keys = os.getenv("API_KEYS", "") or os.getenv("API_KEY", "")
        self.api_keys: tuple[str, ...] = tuple(
            k.strip() for k in raw_keys.split(",") if k.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
