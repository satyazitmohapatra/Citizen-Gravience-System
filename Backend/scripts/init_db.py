"""Create the PostgreSQL schema defined by the SQLAlchemy models.

Run from the repository root after setting DATABASE_URL and SECRET_KEY.
This command does not create, alter, or read the legacy SQLite database.
"""

from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import app  # noqa: E402
from database import db  # noqa: E402


def main() -> None:
    with app.app_context():
        db.create_all()
    print("PostgreSQL schema is ready.")


if __name__ == "__main__":
    main()
