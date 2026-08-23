"""Application configuration classes for Citizen Grievance System.

Provides distinct configurations for Development, Testing, and Production
environments. Reads parameters from environment variables and enforces
PostgreSQL in production.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "Frontend"
STATIC_DIR = FRONTEND_DIR / "static"
TEMPLATES_DIR = FRONTEND_DIR / "templates"


def normalize_database_url(url: str | None) -> str | None:
    """Normalize PostgreSQL and SQLite URLs consistently."""
    if not url:
        return None
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("sqlite:///"):
        subpath = url[len("sqlite:///"):]
        if not os.path.isabs(subpath) and not subpath.startswith(":memory:"):
            # Resolve relative SQLite paths to Backend directory
            abs_path = (BASE_DIR / subpath).resolve().as_posix()
            return f"sqlite:///{abs_path}"
    return url


class Config:
    """Base configuration."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-insecure-replace-in-env")
    TESTING = False
    DEBUG = False
    PER_PAGE = int(os.getenv("PER_PAGE", "10"))

    # Paths
    BASE_DIR = BASE_DIR
    PROJECT_ROOT = PROJECT_ROOT
    FRONTEND_DIR = FRONTEND_DIR
    STATIC_DIR = STATIC_DIR
    TEMPLATES_DIR = TEMPLATES_DIR

    # Upload subdirectories
    UPLOAD_FOLDER = os.path.join(STATIC_DIR, "uploads")
    ADMIN_PROOF_FOLDER = os.path.join(STATIC_DIR, "admin_proofs")
    CHART_FOLDER = os.path.join(STATIC_DIR, "admin_charts")
    PROFILE_PHOTOS_FOLDER = os.path.join(STATIC_DIR, "profile_photos")

    # SQLAlchemy
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 1800,
    }

    # Security settings
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    @classmethod
    def get_database_uri(cls) -> str:
        raw_url = os.getenv("DATABASE_URL")
        normalized = normalize_database_url(raw_url)
        if not normalized:
            raise RuntimeError("DATABASE_URL environment variable is required.")
        return normalized


class DevelopmentConfig(Config):
    """Development configuration."""

    DEBUG = True

    @classmethod
    def init_app(cls, app):
        raw_url = os.getenv("DATABASE_URL") or "sqlite:///civic.db"
        app.config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(raw_url)


class TestingConfig(Config):
    """Testing configuration."""

    TESTING = True
    DEBUG = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    WTF_CSRF_ENABLED = False


class ProductionConfig(Config):
    """Production configuration enforcing PostgreSQL and secure settings."""

    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "true").lower() in {"true", "1", "yes"}

    @classmethod
    def init_app(cls, app):
        secret = os.getenv("SECRET_KEY")
        if not secret or secret == "dev-secret-key-insecure-replace-in-env":
            raise RuntimeError("A secure, non-default SECRET_KEY environment variable is required in production.")

        uri = normalize_database_url(os.getenv("DATABASE_URL"))
        if not uri or not uri.startswith("postgresql+"):
            raise RuntimeError(f"Production requires a PostgreSQL database URL (postgresql+psycopg://...), but got: {uri}")
        app.config["SQLALCHEMY_DATABASE_URI"] = uri


CONFIG_BY_NAME = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(env_name: str | None = None) -> type[Config]:
    """Retrieve configuration class based on environment."""
    if not env_name:
        env_name = os.getenv("FLASK_ENV")
        if not env_name:
            is_testing = os.getenv("FLASK_TESTING", "").lower() in {"1", "true", "yes"}
            env_name = "testing" if is_testing else "development"
    return CONFIG_BY_NAME.get(env_name.lower(), DevelopmentConfig)
