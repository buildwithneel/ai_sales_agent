import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlparse
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SUPPORTED_PG_PREFIXES = (
    "postgresql://",
    "postgresql+psycopg2://",
    "postgresql+psycopg://",
    "postgres://",
)

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_SQLITE_PATH = (BACKEND_DIR / "sales_platform.db").resolve()
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_SQLITE_PATH}"

DEFAULT_DEV_SECRET_KEY = "dev-secret-key-change-in-production-min-32-chars-long"
KNOWN_WEAK_SECRETS = {
    DEFAULT_DEV_SECRET_KEY,
    "generate-a-strong-random-32-byte-hex-key-here",
    "secret",
    "changeme",
    "dev-secret",
    "test-secret",
}
STRICT_ENVIRONMENTS = {"production", "staging"}


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = DEFAULT_DATABASE_URL
    TEST_DATABASE_URL: Optional[str] = None

    # Supabase (Optional / Backend Only)
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_JWT_SECRET: str = ""

    # Security & JWT
    SECRET_KEY: str = DEFAULT_DEV_SECRET_KEY
    PREVIOUS_SECRET_KEY: Optional[str] = None
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "vidur-sales-os"
    JWT_AUDIENCE: str = "authenticated"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    DISABLE_DEV_MOCK_USER: bool = True
    CORS_ORIGINS: Union[List[str], str] = ["http://localhost:3000", "http://localhost:5173"]
    TRUSTED_PROXY_HOSTS: Union[List[str], str] = ["127.0.0.1", "::1"]

    # Webhooks, OAuth & Runtime Safety Controls
    TWILIO_WEBHOOK_BASE_URL: str = ""
    REQUIRE_TWILIO_SIGNATURE: bool = False
    CALENDLY_WEBHOOK_SECRET: str = ""
    CALL_WEBHOOK_SECRET: str = ""
    ALLOWED_OAUTH_REDIRECT_URIS: Union[List[str], str] = [
        "http://localhost:3000/settings/integrations/hubspot/callback"
    ]
    ALLOW_REMOTE_MODEL_CODE: bool = False
    REDIS_URL: str = ""
    MAX_REQUEST_BODY_BYTES: int = 12 * 1024 * 1024

    # Logging
    LOG_LEVEL: str = "INFO"

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v or not isinstance(v, str):
            return DEFAULT_DATABASE_URL

        v = v.strip().strip('"').strip("'")
        if not v:
            return DEFAULT_DATABASE_URL

        v_lower = v.lower()
        if v_lower.startswith("sqlite"):
            if "sales_platform.db" in v:
                return DEFAULT_DATABASE_URL
            return v

        # Normalize legacy postgres:// prefix
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]

        # Enforce TLS for hosted Neon / Supabase / Render PostgreSQL when sslmode is omitted
        parsed = urlparse(v)
        host = (parsed.hostname or "").lower()
        if (
            any(dom in host for dom in ("neon.tech", "supabase.co", "supabase.com", "render.com"))
            and "sslmode=" not in parsed.query.lower()
        ):
            sep = "&" if parsed.query else "?"
            v = f"{v}{sep}sslmode=require"
        return v

    @field_validator("TEST_DATABASE_URL")
    @classmethod
    def validate_test_database_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        
        v_lower = v.lower()
        if "sqlite" in v_lower:
            raise ValueError(
                "SQLite is strictly prohibited for tests. TEST_DATABASE_URL must be an isolated PostgreSQL connection string."
            )
        
        if not any(v_lower.startswith(prefix) for prefix in SUPPORTED_PG_PREFIXES):
            raise ValueError(
                f"Unsupported database scheme in TEST_DATABASE_URL. Only PostgreSQL is supported. "
                f"Received: {v.split('://')[0]}://..."
            )
        
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]
        return v

    @field_validator("CORS_ORIGINS", "TRUSTED_PROXY_HOSTS", "ALLOWED_OAUTH_REDIRECT_URIS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Union[List[str], str]) -> List[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


def validate_secret_strength(secret: Optional[str]) -> None:
    """Validate cryptographic strength of a JWT/HMAC secret in strict environments."""
    val = (secret or "").strip()
    if len(val) < 32:
        raise RuntimeError(
            "Production/staging SECRET_KEY must be at least 32 characters long."
        )
    if val in KNOWN_WEAK_SECRETS or val.lower().startswith("dev-secret"):
        raise RuntimeError(
            "Production/staging SECRET_KEY cannot use a default or predictable placeholder value."
        )


def validate_production_config(cfg: Optional[Settings] = None) -> None:
    """Fail fast when production or staging security configuration is incomplete or unsafe."""
    active = cfg or get_settings()
    env = (active.ENVIRONMENT or "").strip().lower()
    if env not in STRICT_ENVIRONMENTS:
        return

    validate_secret_strength(active.SUPABASE_JWT_SECRET or active.SECRET_KEY)
    if not bool(active.DISABLE_DEV_MOCK_USER):
        raise RuntimeError("DISABLE_DEV_MOCK_USER must be true in production/staging environments.")
    cors = active.CORS_ORIGINS if isinstance(active.CORS_ORIGINS, list) else []
    if "*" in cors:
        raise RuntimeError("Wildcard '*' in CORS_ORIGINS is prohibited with allow_credentials=True in production.")


def build_cors_params(origins: Union[List[str], str, None], is_strict: bool) -> Dict[str, Any]:
    """Build Starlette CORSMiddleware kwargs with safe wildcard-subdomain support (e.g., https://*.vercel.app)."""
    raw_list = [origins] if isinstance(origins, str) else list(origins or [])
    exact_origins: List[str] = []
    regex_parts: List[str] = []

    for item in raw_list:
        if not isinstance(item, str):
            continue
        cleaned = item.strip().rstrip("/")
        if not cleaned or cleaned == "*":
            continue
        if cleaned.startswith("https://*."):
            domain = cleaned[len("https://*."):]
            if "." in domain and "*" not in domain:
                escaped = re.escape(domain)
                regex_parts.append(rf"^https:\/\/(?:[a-zA-Z0-9-]+\.)+{escaped}$")
        elif "*" not in cleaned:
            if cleaned not in exact_origins:
                exact_origins.append(cleaned)

    if not is_strict:
        regex_parts.append(r"^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$")

    cors_kwargs: Dict[str, Any] = {
        "allow_origins": exact_origins,
        "allow_credentials": True,
        "allow_methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
        "allow_headers": [
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Twilio-Signature",
            "X-Call-Webhook-Signature",
            "Calendly-Webhook-Signature",
        ],
    }
    if regex_parts:
        cors_kwargs["allow_origin_regex"] = "|".join(regex_parts)
    return cors_kwargs


@lru_cache()
def get_settings() -> Settings:
    return Settings()
