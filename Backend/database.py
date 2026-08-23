"""PostgreSQL persistence layer for the Citizen Grievance System.

Application code accesses this module instead of opening database connections
directly.  The small query adapter keeps legacy route result access compatible
(`row['status']` and `row[0]`) while SQLAlchemy owns connections, transactions,
models, and PostgreSQL configuration.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd
from flask import current_app
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, SmallInteger, String, Text, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(os.path.dirname(BACKEND_DIR), "Frontend", "static", "uploads")


class User(db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(String(255))
    profile_photo: Mapped[str | None] = mapped_column(Text)
    complaints: Mapped[list["Complaint"]] = relationship(back_populates="user")


class Complaint(db.Model):
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Pending', 'In Progress', 'Resolved', 'Rejected', 'Escalated')",
            name="ck_complaints_status",
        ),
        CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="ck_complaints_latitude"),
        CheckConstraint("longitude IS NULL OR longitude BETWEEN -180 AND 180", name="ck_complaints_longitude"),
        Index("ix_complaints_user_phone_status", "user_phone", "status"),
        Index("ix_complaints_department_status", "department", "status"),
        Index("ix_complaints_updated_at", "updated_at"),
        Index("ix_complaints_district", "district"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_phone: Mapped[str] = mapped_column(
        String(20), ForeignKey("users.phone", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(20))
    district: Mapped[str | None] = mapped_column(String(120))
    block: Mapped[str | None] = mapped_column(String(120))
    gp: Mapped[str | None] = mapped_column(String(120))
    village: Mapped[str | None] = mapped_column(String(120))
    landmark: Mapped[str | None] = mapped_column(Text)
    pincode: Mapped[str | None] = mapped_column(String(12))
    department: Mapped[str | None] = mapped_column(String(120))
    complaint: Mapped[str | None] = mapped_column(Text)
    proof: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Pending", server_default="Pending")
    admin_proof: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voice_proof: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    user: Mapped[User] = relationship(back_populates="complaints")


class Feedback(db.Model):
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_feedback_rating"),
        Index("ix_feedback_type_rating", "type", "rating"),
        Index("ix_feedback_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    type: Mapped[str] = mapped_column(String(120), nullable=False)
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP")
    )


class DepartmentAdmin(db.Model):
    __tablename__ = "department_admins"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    department: Mapped[str | None] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="dept_admin", server_default="dept_admin")


def configure_database(app) -> None:
    """Configure Flask-SQLAlchemy from DATABASE_URL without local DB fallback."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set; use a PostgreSQL URL for the application database.")

    # psycopg is the supported SQLAlchemy PostgreSQL 3 driver.
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    testing = app.config.get("TESTING", False)
    if not testing and not database_url.startswith("postgresql+"):
        raise RuntimeError("DATABASE_URL must use PostgreSQL in non-test environments.")

    app.config.update(
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 1800},
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()


class DbRow(dict):
    """Mapping row that also supports SQLite-style numeric column access."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class DbResult:
    def __init__(self, result):
        self._result = result

    @staticmethod
    def _row(row) -> DbRow:
        return DbRow(dict(row._mapping))

    def fetchone(self):
        row = self._result.fetchone()
        return self._row(row) if row is not None else None

    def fetchall(self) -> list[DbRow]:
        return [self._row(row) for row in self._result.fetchall()]


def _bind_legacy_parameters(statement: str, parameters: Sequence[Any] | Mapping[str, Any] | None):
    """Translate positional `?` parameters once, at the persistence boundary."""
    if parameters is None:
        return statement, {}
    if isinstance(parameters, Mapping):
        return statement, dict(parameters)

    values = list(parameters)
    placeholder_count = statement.count("?")
    if placeholder_count != len(values):
        raise ValueError(f"Expected {placeholder_count} SQL parameters but received {len(values)}.")
    names = iter(range(len(values)))
    converted = re.sub(r"\?", lambda _: f":p{next(names)}", statement)
    return converted, {f"p{index}": value for index, value in enumerate(values)}


class DatabaseConnection:
    """Transaction-aware adapter used by existing route-level query code."""

    def __init__(self):
        self._session = db.session
        self._last_result: DbResult | None = None

    def execute(self, statement: str, parameters: Sequence[Any] | Mapping[str, Any] | None = None) -> DbResult:
        statement, parameters = _bind_legacy_parameters(statement, parameters)
        self._last_result = DbResult(self._session.execute(text(statement), parameters))
        return self._last_result

    def cursor(self):
        return self

    def fetchone(self):
        return self._last_result.fetchone() if self._last_result else None

    def fetchall(self):
        return self._last_result.fetchall() if self._last_result else []

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()

    def close(self) -> None:
        self._session.remove()


def get_db_connection() -> DatabaseConnection:
    return DatabaseConnection()


def get_db_df() -> pd.DataFrame:
    with db.engine.connect() as connection:
        return pd.read_sql(text("SELECT * FROM complaints"), connection)


def get_all_complaints():
    return get_db_connection().execute("SELECT * FROM complaints ORDER BY id DESC").fetchall()


def get_user_complaints(user_phone: str):
    return get_db_connection().execute(
        "SELECT * FROM complaints WHERE user_phone = ? ORDER BY id DESC", (user_phone,)
    ).fetchall()


def get_complaint_by_id(cid: int):
    return get_db_connection().execute("SELECT * FROM complaints WHERE id = ?", (cid,)).fetchone()


def update_complaint_status(cid: int, status: str, admin_proof_filename: str | None = None) -> None:
    complaint = db.session.get(Complaint, cid)
    if complaint is None:
        return
    complaint.status = status
    complaint.updated_at = datetime.now(timezone.utc)
    if admin_proof_filename:
        complaint.admin_proof = admin_proof_filename
    db.session.commit()


def update_complaint_proof(cid: int, proof_filename: str) -> None:
    complaint = db.session.get(Complaint, cid)
    if complaint is not None:
        complaint.proof = proof_filename
        db.session.commit()


def update_complaint_details(cid: int, data: Mapping[str, Any]) -> None:
    complaint = db.session.get(Complaint, cid)
    if complaint is None:
        return
    fields = ("name", "phone", "district", "block", "gp", "village", "landmark", "pincode", "department", "complaint")
    for field in fields:
        if field in data:
            setattr(complaint, field, data[field])
    complaint.updated_at = datetime.now(timezone.utc)
    db.session.commit()


def create_complaint(**values: Any) -> Complaint:
    complaint = Complaint(**values)
    db.session.add(complaint)
    db.session.commit()
    return complaint


def create_user(name: str | None, phone: str, password: str) -> User:
    user = User(name=name, phone=phone, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    return user


def authenticate_user(phone: str, password: str) -> User | None:
    user = db.session.scalar(db.select(User).where(User.phone == phone))
    if user is None:
        return None
    if _looks_like_werkzeug_hash(user.password_hash):
        valid = check_password_hash(user.password_hash, password)
    else:
        # Transition safety for data imported before hashing was introduced.
        valid = user.password_hash == password
        if valid:
            user.password_hash = generate_password_hash(password)
            db.session.commit()
    return user if valid else None


def _looks_like_werkzeug_hash(value: str) -> bool:
    method = value.split("$", 1)[0] if isinstance(value, str) else ""
    return method.startswith(("scrypt:", "pbkdf2:")) and value.count("$") >= 2


def password_hash_for_import(value: str) -> str:
    """Keep a valid existing Werkzeug hash or convert a legacy plaintext value."""
    if _looks_like_werkzeug_hash(value):
        try:
            check_password_hash(value, "__invalid_password__")
        except (ValueError, TypeError):
            return generate_password_hash(value)
        return value
    return generate_password_hash(value)
