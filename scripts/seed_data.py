"""Seed development and demo data safely into the database.

Usage:
    python scripts/seed_data.py [--demo]
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "Backend"
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(ROOT_DIR / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=False)

from app import app  # noqa: E402
from database import (Complaint, DepartmentAdmin, Feedback, User, db, password_hash_for_import)  # noqa: E402


def seed_admin_from_env() -> None:
    email = os.getenv("SEED_DEPARTMENT_ADMIN_EMAIL")
    password = os.getenv("SEED_DEPARTMENT_ADMIN_PASSWORD")
    department = os.getenv("SEED_DEPARTMENT_ADMIN_DEPARTMENT", "Education")

    if not email or not password:
        return

    existing = db.session.scalar(db.select(DepartmentAdmin).where(DepartmentAdmin.email == email))
    if existing:
        print(f"Department admin '{email}' already exists; skipping.")
        return

    admin = DepartmentAdmin(
        email=email,
        password_hash=password_hash_for_import(password),
        department=department,
        role="dept_admin",
    )
    db.session.add(admin)
    db.session.commit()
    print(f"Seeded department admin: {email} ({department})")


def seed_demo_data() -> None:
    print("Seeding demo data for development...")
    # Demo User
    demo_phone = "9876543210"
    user = db.session.scalar(db.select(User).where(User.phone == demo_phone))
    if not user:
        user = User(
            phone=demo_phone,
            password_hash=password_hash_for_import("demo_password_123"),
            name="Demo Citizen",
            profile_photo=None,
        )
        db.session.add(user)
        db.session.commit()
        print(f"Seeded demo user: {demo_phone}")

    # Demo Complaint
    existing_c = db.session.scalar(db.select(Complaint).where(Complaint.user_phone == demo_phone))
    if not existing_c:
        complaint = Complaint(
            user_phone=demo_phone,
            name="Demo Citizen",
            phone=demo_phone,
            district="Khordha",
            block="Bhubaneswar",
            gp="Chandrasekharpur",
            village="Patia",
            landmark="Near Technology Park",
            pincode="751024",
            department="Roads & Transport",
            complaint="Potholes on main connector road need urgent resurfacing.",
            status="Pending",
            updated_at=datetime.now(timezone.utc),
            latitude=20.3540,
            longitude=85.8190,
        )
        db.session.add(complaint)
        db.session.commit()
        print(f"Seeded demo complaint for user: {demo_phone}")

    # Demo Feedback
    existing_f = db.session.scalar(db.select(Feedback).where(Feedback.email == "citizen@demo.org"))
    if not existing_f:
        feedback = Feedback(
            name="Demo Citizen",
            email="citizen@demo.org",
            type="Roads & Transport",
            rating=5,
            message="Prompt resolution and transparent tracking. Very satisfied!",
            created_at=datetime.now(timezone.utc),
        )
        db.session.add(feedback)
        db.session.commit()
        print("Seeded demo feedback.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="seed demo citizen, complaint, and feedback records")
    args = parser.parse_args()

    with app.app_context():
        seed_admin_from_env()
        if args.demo:
            seed_demo_data()

    print("Seed complete.")


if __name__ == "__main__":
    main()
