"""Import SQLite database (civic.db) into PostgreSQL without modifying the SQLite file.

The target must be an initialized PostgreSQL database specified by DATABASE_URL.
By default, existing target primary keys are skipped, making reruns safe.
Use --upsert to update existing rows.

Usage:
    python scripts/migrate_sqlite_to_postgres.py [--sqlite-path Backend/civic.db] [--upsert]
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import text

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "Backend"
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(ROOT_DIR / ".env")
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
    except ValueError:
        try:
            # Fallback for standard SQL timestamp string format
            parsed = datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S")
        except ValueError as exc:
            raise ValueError(f"invalid timestamp format {value!r}") from exc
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
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 1), true)"
        ))


def migrate(sqlite_path: Path, upsert: bool) -> tuple[dict[str, int], list[str]]:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite database not found at: {sqlite_path}")

    # Read-only URI mode ensures source SQLite file is never altered
    uri_path = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    source = sqlite3.connect(uri_path, uri=True)
    source.row_factory = sqlite3.Row
    imported = {"users": 0, "department_admins": 0, "complaints": 0, "feedback": 0}
    failures: list[str] = []

    try:
        # 1. Users table (Parent)
        for row in table_rows(source, "users"):
            payload = {
                "phone": str(row["phone"]).strip(),
                "password_hash": password_hash_for_import(row["password"]),
                "name": row["name"],
                "profile_photo": row["profile_photo"],
            }
            imported["users"] += int(existing_or_write(User, row["id"], payload, upsert))

        # 2. Department Admins table
        for row in table_rows(source, "department_admins"):
            payload = {
                "email": str(row["email"]).strip(),
                "password_hash": password_hash_for_import(row["password"]),
                "department": row["department"],
                "role": row["role"] or "dept_admin",
            }
            imported["department_admins"] += int(existing_or_write(DepartmentAdmin, row["id"], payload, upsert))
        db.session.commit()

        # 3. Complaints table (Child of users)
        known_phones = {phone for (phone,) in db.session.execute(text("SELECT phone FROM users"))}
        for row in table_rows(source, "complaints"):
            user_phone = str(row["user_phone"]).strip() if row["user_phone"] else None
            if not user_phone or user_phone not in known_phones:
                failures.append(f"complaints id={row['id']}: missing parent user with phone {user_phone!r}")
                continue
            try:
                lat = float(row["latitude"]) if row["latitude"] is not None and str(row["latitude"]).strip() != "" else None
                lon = float(row["longitude"]) if row["longitude"] is not None and str(row["longitude"]).strip() != "" else None
                payload = {
                    "user_phone": user_phone,
                    "name": row["name"],
                    "phone": row["phone"],
                    "district": row["district"],
                    "block": row["block"],
                    "gp": row["gp"],
                    "village": row["village"],
                    "landmark": row["landmark"],
                    "pincode": row["pincode"],
                    "department": row["department"],
                    "complaint": row["complaint"],
                    "proof": row["proof"],
                    "status": row["status"] or "Pending",
                    "admin_proof": row["admin_proof"],
                    "updated_at": parse_timestamp(row["updated_at"]),
                    "voice_proof": row["voice_proof"],
                    "latitude": lat,
                    "longitude": lon,
                }
                imported["complaints"] += int(existing_or_write(Complaint, row["id"], payload, upsert))
            except (ValueError, KeyError) as exc:
                failures.append(f"complaints id={row['id']}: {exc}")

        # 4. Feedback table
        for row in table_rows(source, "feedback"):
            try:
                payload = {
                    "name": row["name"],
                    "email": row["email"],
                    "type": row["type"],
                    "rating": int(row["rating"]) if row["rating"] is not None else 5,
                    "message": row["message"],
                    "created_at": parse_timestamp(row["created_at"]) or datetime.now(timezone.utc),
                }
                imported["feedback"] += int(existing_or_write(Feedback, row["id"], payload, upsert))
            except (ValueError, KeyError) as exc:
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
    parser.add_argument("--sqlite-path", default=str(BACKEND_DIR / "civic.db"), help="path to source SQLite database")
    parser.add_argument("--upsert", action="store_true", help="update target rows with matching primary keys")
    args = parser.parse_args()

    sqlite_path = Path(args.sqlite_path)
    if not sqlite_path.exists():
        print(f"Notice: SQLite source database not found at {sqlite_path}. Skipping migration.")
        return

    with app.app_context():
        imported, failures = migrate(sqlite_path, args.upsert)
        source = sqlite3.connect(f"file:{sqlite_path.resolve().as_posix()}?mode=ro", uri=True)
        source_counts = {table: source.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in imported}
        source.close()

        target_counts = {
            "users": db.session.query(User).count(),
            "department_admins": db.session.query(DepartmentAdmin).count(),
            "complaints": db.session.query(Complaint).count(),
            "feedback": db.session.query(Feedback).count(),
        }

    print("\n--- SQLite to PostgreSQL Migration Results ---")
    for table in imported:
        print(f"  {table:<20}: imported={imported[table]:<4} sqlite_total={source_counts[table]:<4} pg_total={target_counts[table]:<4}")

    if failures:
        print("\nWarnings / Data issues detected during migration:")
        for failure in failures:
            print(f"  - {failure}")

    print("\nMigration process completed.")


if __name__ == "__main__":
    main()
