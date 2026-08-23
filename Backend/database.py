"""PostgreSQL persistence layer for the Citizen Grievance System.

Application code accesses this module instead of opening direct database connections.
SQLAlchemy owns connections, transactions, models, and PostgreSQL configuration.
Schema management is handled via Alembic migrations rather than automatic create_all on startup.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

import pandas as pd
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import (CheckConstraint, DateTime, Float, ForeignKey, Index,
                        SmallInteger, String, Text, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

logger = logging.getLogger("citizen_grievance.database")

db = SQLAlchemy()
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
UPLOAD_FOLDER = os.path.join(PROJECT_ROOT, "Frontend", "static", "uploads")


# ==========================================
# SQLALCHEMY MODELS
# ==========================================

class User(db.Model):
    """Citizen user model."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    profile_photo: Mapped[str | None] = mapped_column(Text, nullable=True)
    complaints: Mapped[list["Complaint"]] = relationship("Complaint", back_populates="user")

    def __repr__(self) -> str:
        return f"<User id={self.id} phone={self.phone}>"


class Complaint(db.Model):
    """Citizen complaint model.
    
    Note for future migrations: While complaints currently references users via
    `user_phone -> users.phone` (with ON DELETE RESTRICT), a future non-breaking
    migration may add a direct foreign key `user_id -> users.id` with sequence backfill.
    """
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Pending', 'In Progress', 'Resolved', 'Rejected', 'Escalated')",
            name="ck_complaints_status",
        ),
        CheckConstraint("latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)", name="ck_complaints_latitude"),
        CheckConstraint("longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)", name="ck_complaints_longitude"),
        Index("ix_complaints_user_phone_status", "user_phone", "status"),
        Index("ix_complaints_department_status", "department", "status"),
        Index("ix_complaints_updated_at", "updated_at"),
        Index("ix_complaints_district", "district"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_phone: Mapped[str] = mapped_column(
        String(20), ForeignKey("users.phone", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    block: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gp: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village: Mapped[str | None] = mapped_column(String(120), nullable=True)
    landmark: Mapped[str | None] = mapped_column(Text, nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(12), nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    complaint: Mapped[str | None] = mapped_column(Text, nullable=True)
    proof: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Pending", server_default="Pending")
    admin_proof: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voice_proof: Mapped[str | None] = mapped_column(Text, nullable=True)
    # DOUBLE PRECISION (Float) for geographic coordinates
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    user: Mapped[User] = relationship("User", back_populates="complaints")

    def __repr__(self) -> str:
        return f"<Complaint id={self.id} user_phone={self.user_phone} status={self.status}>"


class Feedback(db.Model):
    """Citizen feedback model."""
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("rating >= 1 AND rating <= 5", name="ck_feedback_rating"),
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
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<Feedback id={self.id} rating={self.rating}>"


class DepartmentAdmin(db.Model):
    """Department administrator model."""
    __tablename__ = "department_admins"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="dept_admin", server_default="dept_admin")

    def __repr__(self) -> str:
        return f"<DepartmentAdmin id={self.id} email={self.email} dept={self.department}>"


# ==========================================
# DATABASE CONFIGURATION & STARTUP
# ==========================================

def configure_database(app) -> None:
    """Configure Flask-SQLAlchemy without running schema creation during normal startup.
    
    Schema management is explicitly handled by Alembic migrations in production.
    """
    database_url = app.config.get("SQLALCHEMY_DATABASE_URI") or os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set; use a PostgreSQL URL for the application database.")

    # Normalize standard postgresql:// prefixes to SQLAlchemy psycopg3 driver
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)

    is_prod = not app.config.get("TESTING", False) and (
        os.getenv("FLASK_ENV", "").lower() == "production" or not app.config.get("DEBUG", True)
    )
    if is_prod and not database_url.startswith("postgresql+"):
        raise RuntimeError("DATABASE_URL must use PostgreSQL in production environments.")

    app.config.setdefault("SQLALCHEMY_TRACK_MODIFICATIONS", False)
    app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS", {
        "pool_pre_ping": True,
        "pool_recycle": 1800,
    })
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url

    db.init_app(app)
    logger.info("Database initialized with URL prefix: %s", database_url.split("://")[0])


# ==========================================
# QUERY COMPATIBILITY LAYER
# ==========================================

class DbRow(dict):
    """Mapping row that also supports legacy numeric and dictionary column access."""

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class DbResult:
    def __init__(self, result: Any):
        self._result = result

    @staticmethod
    def _row(row: Any) -> DbRow:
        return DbRow(dict(row._mapping))

    def fetchone(self) -> DbRow | None:
        row = self._result.fetchone()
        return self._row(row) if row is not None else None

    def fetchall(self) -> list[DbRow]:
        return [self._row(row) for row in self._result.fetchall()]


def _bind_legacy_parameters(statement: str, parameters: Sequence[Any] | Mapping[str, Any] | None):
    """Translate positional `?` parameters to named parameters for SQLAlchemy."""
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
    """Transaction-aware adapter used by existing query code."""

    def __init__(self):
        self._session = db.session
        self._last_result: DbResult | None = None

    def execute(self, statement: str, parameters: Sequence[Any] | Mapping[str, Any] | None = None) -> DbResult:
        statement, parameters = _bind_legacy_parameters(statement, parameters)
        self._last_result = DbResult(self._session.execute(text(statement), parameters))
        return self._last_result

    def cursor(self) -> DatabaseConnection:
        return self

    def fetchone(self) -> DbRow | None:
        return self._last_result.fetchone() if self._last_result else None

    def fetchall(self) -> list[DbRow]:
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


def get_complaint_by_id(cid: int | str):
    cid_val = int(cid) if isinstance(cid, str) else cid
    return get_db_connection().execute("SELECT * FROM complaints WHERE id = ?", (cid_val,)).fetchone()


def update_complaint_status(cid: int | str, status: str, admin_proof_filename: str | None = None) -> None:
    cid_val = int(cid) if isinstance(cid, str) else cid
    complaint = db.session.get(Complaint, cid_val)
    if complaint is None:
        return
    complaint.status = status
    complaint.updated_at = datetime.now(timezone.utc)
    if admin_proof_filename:
        complaint.admin_proof = admin_proof_filename
    db.session.commit()


def update_complaint_proof(cid: int | str, proof_filename: str) -> None:
    cid_val = int(cid) if isinstance(cid, str) else cid
    complaint = db.session.get(Complaint, cid_val)
    if complaint is not None:
        complaint.proof = proof_filename
        complaint.updated_at = datetime.now(timezone.utc)
        db.session.commit()


def update_complaint_details(cid: int | str, data: Mapping[str, Any]) -> None:
    cid_val = int(cid) if isinstance(cid, str) else cid
    complaint = db.session.get(Complaint, cid_val)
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
        # Transition safety for legacy plaintext data; rehash immediately upon successful verification
        valid = user.password_hash == password
        if valid:
            user.password_hash = generate_password_hash(password)
            db.session.commit()
    return user if valid else None


def _looks_like_werkzeug_hash(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    method = value.split("$", 1)[0]
    return method.startswith(("scrypt:", "pbkdf2:")) and value.count("$") >= 2


def password_hash_for_import(value: Any) -> str:
    """Keep a valid existing Werkzeug hash or convert a legacy plaintext value to a secure hash."""
    if not value:
        return generate_password_hash("")
    str_val = str(value)
    if _looks_like_werkzeug_hash(str_val):
        try:
            check_password_hash(str_val, "__invalid_password__")
            return str_val
        except (ValueError, TypeError):
            return generate_password_hash(str_val)
    return generate_password_hash(str_val)
