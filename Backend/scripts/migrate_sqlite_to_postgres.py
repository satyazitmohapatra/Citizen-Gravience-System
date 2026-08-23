"""Import `Backend/civic.db` into PostgreSQL without modifying the SQLite file.

The target must be an initialized PostgreSQL database selected by DATABASE_URL.
By default existing PostgreSQL primary keys are skipped, making reruns safe.
Use --upsert only when intentionally refreshing existing records.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
SQLITE_PATH = BACKEND_DIR / "civic.db"
sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env")

from app import app  # noqa: E402
from database import (Complaint, DepartmentAdmin, Feedback, User, db, password_hash_for_import)  # noqa: E402


def parse_timestamp(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid timestamp {value!r}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def existing_or_write(model, record_id: int, payload: dict[str, Any], upsert: bool) -> bool:
    existing = db.session.get(model, record_id)
    if existing is not None:
        if not upsert:
            return False
        for key, value in payload.items():
            setattr(existing, key, value)
    else:
        db.session.add(model(id=record_id, **payload))
    return True


def table_rows(source: sqlite3.Connection, table: str):
    try:
        return source.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall()
    except sqlite3.OperationalError:
        return []


def set_sequence(table: str) -> None:
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text(
            "SELECT setval(pg_get_serial_sequence(:table_name, 'id'), "
            "COALESCE((SELECT MAX(id) FROM " + table + "), 1), true)"
        ), {"table_name": table})


def migrate(upsert: bool) -> tuple[dict[str, int], list[str]]:
    if not SQLITE_PATH.exists():
        raise FileNotFoundError(f"SQLite database not found: {SQLITE_PATH}")

    source = sqlite3.connect(SQLITE_PATH)
    source.row_factory = sqlite3.Row
    imported = {"users": 0, "department_admins": 0, "complaints": 0, "feedback": 0}
    failures: list[str] = []

    try:
        for row in table_rows(source, "users"):
            payload = {
                "phone": row["phone"],
                "password_hash": password_hash_for_import(row["password"]),
                "name": row["name"],
                "profile_photo": row["profile_photo"],
            }
            imported["users"] += int(existing_or_write(User, row["id"], payload, upsert))

        for row in table_rows(source, "department_admins"):
            payload = {
                "email": row["email"],
                "password_hash": password_hash_for_import(row["password"]),
                "department": row["department"],
                "role": row["role"] or "dept_admin",
            }
            imported["department_admins"] += int(existing_or_write(DepartmentAdmin, row["id"], payload, upsert))
        db.session.commit()

        known_phones = {phone for (phone,) in db.session.execute(text("SELECT phone FROM users"))}
        for row in table_rows(source, "complaints"):
            if row["user_phone"] not in known_phones:
                failures.append(f"complaints id={row['id']}: missing user {row['user_phone']!r}")
                continue
            try:
                payload = {
                    "user_phone": row["user_phone"], "name": row["name"], "phone": row["phone"],
                    "district": row["district"], "block": row["block"], "gp": row["gp"],
                    "village": row["village"], "landmark": row["landmark"], "pincode": row["pincode"],
                    "department": row["department"], "complaint": row["complaint"], "proof": row["proof"],
                    "status": row["status"] or "Pending", "admin_proof": row["admin_proof"],
                    "updated_at": parse_timestamp(row["updated_at"]), "voice_proof": row["voice_proof"],
                    "latitude": row["latitude"], "longitude": row["longitude"],
                }
                imported["complaints"] += int(existing_or_write(Complaint, row["id"], payload, upsert))
            except (ValueError, KeyError) as exc:
                failures.append(f"complaints id={row['id']}: {exc}")

        for row in table_rows(source, "feedback"):
            try:
                payload = {
                    "name": row["name"], "email": row["email"], "type": row["type"],
                    "rating": row["rating"], "message": row["message"],
                    "created_at": parse_timestamp(row["created_at"]) or datetime.now(timezone.utc),
                }
                imported["feedback"] += int(existing_or_write(Feedback, row["id"], payload, upsert))
            except ValueError as exc:
                failures.append(f"feedback id={row['id']}: {exc}")

        db.session.commit()
        for table in imported:
            set_sequence(table)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    finally:
        source.close()
    return imported, failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upsert", action="store_true", help="update target rows with matching primary keys")
    args = parser.parse_args()

    with app.app_context():
        db.create_all()
        imported, failures = migrate(args.upsert)
        source = sqlite3.connect(SQLITE_PATH)
        source_counts = {table: source.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in imported}
        source_ids = {
            table: {row[0] for row in source.execute(f"SELECT id FROM {table}")}
            for table in imported
        }
        source.close()
        target_counts = {
            "users": db.session.query(User).count(),
            "department_admins": db.session.query(DepartmentAdmin).count(),
            "complaints": db.session.query(Complaint).count(),
            "feedback": db.session.query(Feedback).count(),
        }
        target_ids = {
            "users": {row[0] for row in db.session.execute(text("SELECT id FROM users"))},
            "department_admins": {row[0] for row in db.session.execute(text("SELECT id FROM department_admins"))},
            "complaints": {row[0] for row in db.session.execute(text("SELECT id FROM complaints"))},
            "feedback": {row[0] for row in db.session.execute(text("SELECT id FROM feedback"))},
        }
        missing_owner_count = db.session.scalar(text(
            "SELECT COUNT(*) FROM complaints c LEFT JOIN users u ON u.phone = c.user_phone "
            "WHERE u.phone IS NULL"
        ))

    for table in imported:
        print(f"{table}: imported={imported[table]}, sqlite={source_counts[table]}, postgresql={target_counts[table]}")
    if failures:
        print("Migration completed with data issues:")
        for failure in failures:
            print(f"  - {failure}")
        raise SystemExit(1)
    if source_counts != target_counts or source_ids != target_ids or missing_owner_count:
        raise SystemExit("Validation failed; review row counts, primary keys, foreign keys, or duplicate/skipped rows.")
    print("Migration completed: row counts, primary keys, and complaint foreign keys match.")


if __name__ == "__main__":
    main()
