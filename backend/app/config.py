from pydantic_settings import BaseSettings
from pydantic import Field, field_validator
from urllib.parse import urlsplit


class Settings(BaseSettings):
    database_url: str = "sqlite:///./vorrat.db"
    off_user_agent: str = "Vorrat/0.1 (+https://github.com/TimberlAndRE-de/Vorrat)"
    off_base_url: str = "https://world.openfoodfacts.org"
    expiring_soon_days: int = 3
    # Local development uses a relative path; the container persists uploads
    # under /data/uploads through its UPLOADS_DIR environment variable.
    uploads_dir: str = "uploads"
    # Kept outside inventory backups: restores must never roll back identities.
    auth_database_url: str = "sqlite:///./auth.db"
    auth_cookie_secure: bool = True
    auth_allowed_origins: list[str] = []
    auth_session_hours: int = Field(default=12, ge=1, le=168)
    auth_idle_minutes: int = Field(default=30, ge=1, le=1440)

    @field_validator("auth_allowed_origins")
    @classmethod
    def explicit_origins(cls, origins):
        for origin in origins:
            parsed = urlsplit(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or "*" in origin:
                raise ValueError("Authentication CORS origins must be explicit HTTP(S) origins without paths or wildcards")
        return origins


settings = Settings()
