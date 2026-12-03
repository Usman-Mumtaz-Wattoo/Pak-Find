from typing import Literal, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET_KEY = "dev_secret_key_change_in_production_32bytes_min"
_DEV_CSRF_SECRET_KEY = "dev_csrf_secret_key_change_in_production"
_DEV_ENVIRONMENTS = {"development", "dev", "local", "test", "testing", "audit"}


class Settings(BaseSettings):
    PROJECT_NAME: str = "PakFind API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    AUTH_PROVIDER: Literal["local", "supabase"] = "local"
    SUPABASE_URL: Optional[str] = None
    SUPABASE_ANON_KEY: Optional[str] = None

    # Security & Cryptographic configurations
    SECRET_KEY: str = _DEV_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    COOKIE_DOMAIN: Optional[str] = None
    CSRF_SECRET_KEY: str = _DEV_CSRF_SECRET_KEY

    # Online payment gateways stay disabled until a real, contracted provider
    # integration exists (audit C-1). Comma-separated list, e.g. "cod".
    ENABLED_PAYMENT_GATEWAYS: str = "cod"

    # Days after delivery during which a buyer may dispute before funds become
    # eligible for seller payout (audit C-5).
    DISPUTE_WINDOW_DAYS: int = 7

    # Buyer delivery codes (owner decision, 2026-11-10)
    DELIVERY_OTP_TTL_MINUTES: int = 1440
    DELIVERY_OTP_MAX_ATTEMPTS: int = 5

    # Rate limiting (audit H-11). Counters live in PostgreSQL.
    RATE_LIMIT_ENABLED: bool = True
    TRUST_PROXY_HEADERS: bool = False  # honour X-Forwarded-For only behind a trusted proxy
    RATE_LIMIT_LOGIN_PER_IP: int = 30  # attempts per window
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = 300
    RATE_LIMIT_LOGIN_FAILURES_PER_ACCOUNT: int = 10
    RATE_LIMIT_LOGIN_FAILURE_WINDOW_SECONDS: int = 900
    RATE_LIMIT_REGISTER_PER_IP: int = 10
    RATE_LIMIT_REGISTER_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_RESET_PER_IP: int = 5
    RATE_LIMIT_RESET_PER_ACCOUNT: int = 3
    RATE_LIMIT_RESET_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_REFRESH_PER_IP: int = 60
    RATE_LIMIT_REFRESH_WINDOW_SECONDS: int = 60
    RATE_LIMIT_REPORTS_PER_USER: int = 20  # product reports per user per day
    RATE_LIMIT_BARGAINS_PER_USER: int = 30  # new bargaining sessions per buyer per day
    RATE_LIMIT_ENQUIRIES_PER_USER: int = 30  # new enquiries per buyer per day
    RATE_LIMIT_REVIEWS_PER_USER: int = 20  # reviews per user per day

    # Privacy (audit M-10). Reversible defaults, see DEVELOPMENT_PROGRESS.md.
    ENQUIRY_MASK_CONTACT_DETAILS: bool = True
    BUYER_CONTACT_VISIBLE_DAYS_AFTER_DELIVERY: int = 7

    # HTTP surface (audit M-4, L-7)
    CORS_ORIGINS: str = ""  # comma-separated exact origins; empty = no cross-origin access
    ENABLE_API_DOCS: Optional[bool] = None  # default: on in development, off elsewhere
    SQL_ECHO: bool = False
    LOG_LEVEL: str = "INFO"

    # Upload limits (files are kept in backend/storage, outside any web root)
    MAX_EVIDENCE_FILE_BYTES: int = 5 * 1024 * 1024

    # E-mail delivery (D-9 boundary). "console" logs in development only, "smtp" sends
    # through any SMTP provider the owner configures, "disabled" sends nothing.
    EMAIL_BACKEND: Literal["console", "smtp", "disabled"] = "console"
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_SENDER: Optional[str] = None
    SMTP_SECURITY: Literal["starttls", "ssl", "none"] = "starttls"
    SMTP_TIMEOUT_SECONDS: int = 10
    # Display name used in the From header when SMTP_SENDER is a bare address.
    EMAIL_FROM_NAME: str = "PakFind"
    EMAIL_MAX_ATTEMPTS: int = 5
    # Where the web app lives; used to build links in e-mails.
    FRONTEND_BASE_URL: str = "http://localhost:3000"

    # One-time verification codes (Batch 9): e-mail verification, phone verification,
    # password reset. Codes are 6 digits, single use, hashed at rest.
    VERIFICATION_CODE_TTL_MINUTES: int = 10
    VERIFICATION_CODE_MAX_ATTEMPTS: int = 5
    VERIFICATION_RESEND_COOLDOWN_SECONDS: int = 60
    VERIFICATION_SENDS_PER_HOUR: int = 5

    # SMS delivery (Batch 9). "twilio" sends through Twilio's REST API with the
    # credentials below; "console" logs the message (development only);
    # "disabled" sends nothing and phone verification reports that SMS is unavailable.
    SMS_BACKEND: Literal["console", "twilio", "disabled"] = "console"
    TWILIO_ACCOUNT_SID: Optional[str] = None
    TWILIO_AUTH_TOKEN: Optional[str] = None
    TWILIO_FROM_NUMBER: Optional[str] = None  # an SMS-capable number in E.164 form
    TWILIO_MESSAGING_SERVICE_SID: Optional[str] = None  # alternative to TWILIO_FROM_NUMBER
    TWILIO_API_BASE_URL: str = "https://api.twilio.com"
    SMS_TIMEOUT_SECONDS: int = 10
    MAX_SELLER_DOCUMENT_BYTES: int = 5 * 1024 * 1024

    # Availability freshness thresholds (Milestone A)
    AVAILABILITY_RECENT_DAYS: int = 7
    AVAILABILITY_OUTDATED_DAYS: int = 30

    # AI / LLM provider configuration (Assistant A & Assistant B)
    # When LLM_API_KEY is unset, assistants run in honest deterministic mode
    # and report ai_capability_status="pending_external_ai".
    LLM_PROVIDER: Literal["none", "openai", "gemini"] = "none"
    LLM_API_KEY: Optional[str] = None
    LLM_MODEL: Optional[str] = None

    # Image & URL discovery configuration
    MAX_SEARCH_IMAGE_BYTES: int = 5 * 1024 * 1024
    URL_SEARCH_TIMEOUT_SECONDS: int = 8
    URL_SEARCH_MAX_BYTES: int = 1024 * 1024  # 1 MiB response cap

    # Product Image Object Storage (Part 1 — Postgres default or S3 / Cloudflare R2)
    MEDIA_STORAGE_PROVIDER: Literal["postgres", "s3", "r2"] = "postgres"
    S3_BUCKET: Optional[str] = None
    S3_REGION: str = "auto"
    S3_ENDPOINT_URL: Optional[str] = None
    S3_ACCESS_KEY_ID: Optional[str] = None
    S3_SECRET_ACCESS_KEY: Optional[str] = None
    S3_PUBLIC_BASE_URL: Optional[str] = None

    # Full connection URLs (takes precedence if provided)
    DATABASE_URL: Optional[str] = None
    TEST_DATABASE_URL: Optional[str] = None

    # Discrete PostgreSQL connection parameters
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "pakfind_dev"
    POSTGRES_TEST_DB: str = "pakfind_test"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _refuse_insecure_defaults_outside_dev(self) -> "Settings":
        """Fail fast when a non-development environment runs with development secrets (audit H-12)."""
        if self.AUTH_PROVIDER == "supabase":
            if not self.SUPABASE_URL or not self.SUPABASE_ANON_KEY:
                raise ValueError("SUPABASE_URL and SUPABASE_ANON_KEY are required when AUTH_PROVIDER='supabase'")
            if self.ENVIRONMENT.lower() not in _DEV_ENVIRONMENTS and not self.SUPABASE_URL.startswith("https://"):
                raise ValueError("SUPABASE_URL must use https:// outside development")
        if self.ENVIRONMENT.lower() in _DEV_ENVIRONMENTS:
            return self
        problems = []
        if self.SECRET_KEY == _DEV_SECRET_KEY or len(self.SECRET_KEY) < 32:
            problems.append("SECRET_KEY must be set to a random value of at least 32 characters")
        if self.CSRF_SECRET_KEY == _DEV_CSRF_SECRET_KEY or len(self.CSRF_SECRET_KEY) < 32:
            problems.append("CSRF_SECRET_KEY must be set to a random value of at least 32 characters")
        if not self.COOKIE_SECURE:
            problems.append("COOKIE_SECURE must be true")
        if "*" in self.cors_origins:
            problems.append("CORS_ORIGINS must list exact origins, not '*'")
        if not self.RATE_LIMIT_ENABLED:
            problems.append("RATE_LIMIT_ENABLED must be true")
        if self.EMAIL_BACKEND == "console":
            problems.append("EMAIL_BACKEND must be 'smtp' or 'disabled' (console would log reset links)")
        if self.EMAIL_BACKEND == "smtp" and not (self.SMTP_HOST and self.SMTP_SENDER):
            problems.append("SMTP_HOST and SMTP_SENDER are required when EMAIL_BACKEND is 'smtp'")
        if self.EMAIL_BACKEND == "smtp" and self.SMTP_SECURITY == "none":
            problems.append("SMTP_SECURITY must be 'starttls' or 'ssl'")
        if self.SMS_BACKEND == "console":
            problems.append("SMS_BACKEND must be 'twilio' or 'disabled' (console would log verification codes)")
        if self.SMS_BACKEND == "twilio" and not self.sms_delivery_enabled:
            problems.append(
                "TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID "
                "are required when SMS_BACKEND is 'twilio'"
            )
        if self.SMS_BACKEND == "twilio" and not self.TWILIO_API_BASE_URL.startswith("https://"):
            problems.append("TWILIO_API_BASE_URL must be an https URL")
        if not self.FRONTEND_BASE_URL.startswith("https://"):
            problems.append("FRONTEND_BASE_URL must be an https URL")
        if problems:
            raise ValueError(f"Unsafe configuration for ENVIRONMENT={self.ENVIRONMENT!r}: " + "; ".join(problems))
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def email_delivery_enabled(self) -> bool:
        """True only when e-mails can actually reach users."""
        return self.EMAIL_BACKEND == "smtp" and bool(self.SMTP_HOST and self.SMTP_SENDER)

    @property
    def supabase_auth_enabled(self) -> bool:
        return self.AUTH_PROVIDER == "supabase" and bool(self.SUPABASE_URL and self.SUPABASE_ANON_KEY)

    @property
    def sms_delivery_enabled(self) -> bool:
        """True only when SMS can actually be handed to a provider."""
        return self.SMS_BACKEND == "twilio" and bool(
            self.TWILIO_ACCOUNT_SID
            and self.TWILIO_AUTH_TOKEN
            and (self.TWILIO_FROM_NUMBER or self.TWILIO_MESSAGING_SERVICE_SID)
        )

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT.lower() in _DEV_ENVIRONMENTS

    @property
    def api_docs_enabled(self) -> bool:
        return self.is_development if self.ENABLE_API_DOCS is None else self.ENABLE_API_DOCS

    @staticmethod
    def _normalize_async_uri(uri: str) -> str:
        """Normalize PostgreSQL URLs for the asyncpg SQLAlchemy driver."""
        if uri.startswith("postgresql://"):
            uri = uri.replace("postgresql://", "postgresql+asyncpg://", 1)
        elif uri.startswith("postgresql+psycopg://"):
            uri = uri.replace("postgresql+psycopg://", "postgresql+asyncpg://", 1)

        if not uri.startswith("postgresql+asyncpg://"):
            return uri

        parts = urlsplit(uri)
        query = parse_qsl(parts.query, keep_blank_values=True)
        has_ssl = any(name == "ssl" for name, _ in query)
        normalized_query = []
        for name, value in query:
            if name == "sslmode":
                if not has_ssl:
                    normalized_query.append(("ssl", value))
            else:
                normalized_query.append((name, value))
        return urlunsplit(parts._replace(query=urlencode(normalized_query)))

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        """Resolve primary SQLAlchemy database connection URI."""
        if self.DATABASE_URL:
            return self._normalize_async_uri(self.DATABASE_URL)
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@"
            f"{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def SQLALCHEMY_TEST_DATABASE_URI(self) -> str:
        """Resolve test SQLAlchemy database connection URI for isolated integration testing."""
        if self.TEST_DATABASE_URL:
            return self._normalize_async_uri(self.TEST_DATABASE_URL)
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@"
            f"{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_TEST_DB}"
        )


settings = Settings()
