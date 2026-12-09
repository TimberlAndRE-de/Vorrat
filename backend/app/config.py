from app import __version__
from pydantic_settings import BaseSettings
from pydantic import Field, field_validator, model_validator
import ipaddress
from urllib.parse import urlsplit


class Settings(BaseSettings):
    database_url: str = "sqlite:///./vorrat.db"
    off_user_agent: str = f"Vorrat/{__version__} (+https://github.com/TimberlAndRE-de/Vorrat)"
    off_base_url: str = "https://world.openfoodfacts.org"
    expiring_soon_days: int = 3
    # Local development uses a relative path; the container persists uploads
    # under /data/uploads through its UPLOADS_DIR environment variable.
    uploads_dir: str = "uploads"
    # Separate identity store; external cold backups must capture both databases.
    auth_database_url: str = "sqlite:///./auth.db"
    auth_cookie_secure: bool = True
    auth_allowed_origins: list[str] = []
    auth_session_idle_days: int = Field(default=30, ge=1, le=365)
    auth_session_absolute_days: int = Field(default=0, ge=0, le=3650)
    auth_session_renew_seconds: int = Field(default=60, ge=1, le=3600)
    # Legacy values are never silently reinterpreted as persistent policy.
    auth_session_hours: int | None = Field(default=None, ge=1, le=168)
    auth_idle_minutes: int | None = Field(default=None, ge=1, le=1440)
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "::1"]
    trusted_proxy_ips: list[str] = []
    # Compatibility with the previously documented variable; interpreted by
    # our application, never by Uvicorn's proxy middleware.
    forwarded_allow_ips: str = ""
    public_origin: str | None = None

    @field_validator("trusted_hosts")
    @classmethod
    def hosts(cls, hosts):
        if not hosts:
            raise ValueError("TRUSTED_HOSTS must not be empty")
        for host in hosts:
            if not host or any(c in host for c in "*/@?# \\%") or host.endswith("."):
                raise ValueError("Use explicit hostnames/IPs without wildcard, port or path")
            if ":" in host:
                ipaddress.IPv6Address(host)
        return [host.encode("idna").decode().lower() for host in hosts]

    @model_validator(mode="after")
    def proxy_configuration(self):
        if self.auth_session_hours is not None or self.auth_idle_minutes is not None:
            if "auth_session_idle_days" not in self.model_fields_set:
                raise ValueError("Legacy AUTH_SESSION_HOURS/AUTH_IDLE_MINUTES require migration: remove them and set AUTH_SESSION_IDLE_DAYS=30 explicitly")
            import warnings
            warnings.warn("Legacy session settings acknowledged: AUTH_SESSION_HOURS is retired; AUTH_IDLE_MINUTES applies only to unconverted legacy sessions. Remove both after migration.", UserWarning)
        if self.trusted_proxy_ips and self.forwarded_allow_ips:
            raise ValueError("Use TRUSTED_PROXY_IPS or legacy FORWARDED_ALLOW_IPS, not both")
        for value in self.proxy_addresses:
            network = ipaddress.ip_network(value, strict=False)
            if network.prefixlen == 0:
                raise ValueError("Wildcard proxy trust is forbidden")
        if self.public_origin is not None:
            self.explicit_origins([self.public_origin])
        return self

    @property
    def proxy_addresses(self):
        return self.trusted_proxy_ips or [p.strip() for p in self.forwarded_allow_ips.split(",") if p.strip()]

    @field_validator("auth_allowed_origins")
    @classmethod
    def explicit_origins(cls, origins):
        for origin in origins:
            parsed = urlsplit(origin)
            _ = parsed.port
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or "*" in origin:
                raise ValueError("Authentication CORS origins must be explicit HTTP(S) origins without paths or wildcards")
        return origins


settings = Settings()
