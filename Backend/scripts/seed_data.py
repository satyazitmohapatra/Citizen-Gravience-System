"""Optionally seed one department-admin record from environment variables."""

from pathlib import Path
import os
import sys

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env")

from app import app  # noqa: E402
from database import DepartmentAdmin, db, password_hash_for_import  # noqa: E402


def main() -> None:
    email = os.getenv("SEED_DEPARTMENT_ADMIN_EMAIL")
    password = os.getenv("SEED_DEPARTMENT_ADMIN_PASSWORD")
    department = os.getenv("SEED_DEPARTMENT_ADMIN_DEPARTMENT")
    if not email or not password:
        raise SystemExit("Set SEED_DEPARTMENT_ADMIN_EMAIL and SEED_DEPARTMENT_ADMIN_PASSWORD to seed an admin.")

    with app.app_context():
        existing = db.session.scalar(db.select(DepartmentAdmin).where(DepartmentAdmin.email == email))
        if existing:
            print("Department admin already exists; no record created.")
            return
        db.session.add(DepartmentAdmin(
            email=email,
            password_hash=password_hash_for_import(password),
            department=department,
        ))
        db.session.commit()
    print("Department admin created.")


if __name__ == "__main__":
    main()
