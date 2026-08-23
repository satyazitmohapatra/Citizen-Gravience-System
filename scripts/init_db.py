"""Initialize PostgreSQL schema using Alembic migrations.

Run from repository root or Backend/:
    python scripts/init_db.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "Backend"
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

# Do not overwrite already set environment variables
load_dotenv(ROOT_DIR / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=False)

from Backend.config import normalize_database_url  # noqa: E402


def main() -> None:
    ini_path = ROOT_DIR / "alembic.ini"
    alembic_cfg = Config(str(ini_path))
    alembic_cfg.set_main_option("script_location", str(ROOT_DIR / "migrations"))
    raw_url = os.getenv("DATABASE_URL")
    database_url = normalize_database_url(raw_url)
    if database_url:
        alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    print(f"Running database migrations (alembic upgrade head)...")
    command.upgrade(alembic_cfg, "head")
    print("Database schema is up to date.")


if __name__ == "__main__":
    main()
