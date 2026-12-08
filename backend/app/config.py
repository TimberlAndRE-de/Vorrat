from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:///./vorrat.db"
    off_user_agent: str = "Vorrat/0.1 (+https://github.com/TimberlAndRE-de/Vorrat)"
    off_base_url: str = "https://world.openfoodfacts.org"
    expiring_soon_days: int = 3
    # Local development uses a relative path; the container persists uploads
    # under /data/uploads through its UPLOADS_DIR environment variable.
    uploads_dir: str = "uploads"


settings = Settings()
