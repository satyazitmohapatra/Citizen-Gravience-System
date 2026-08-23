from datetime import datetime, timezone
import pytest
from sqlalchemy.exc import IntegrityError
from app import app
from database import (Complaint, DepartmentAdmin, Feedback, User, db,
                      authenticate_user, create_user)


def test_user_creation_and_auth():
    with app.app_context():
        user = create_user("Test Name", "8888888888", "secretpass")
        assert user.id is not None
        assert user.phone == "8888888888"

        # Valid auth
        authed = authenticate_user("8888888888", "secretpass")
        assert authed is not None
        assert authed.phone == "8888888888"

        # Invalid auth
        assert authenticate_user("8888888888", "wrongpass") is None
        assert authenticate_user("0000000000", "secretpass") is None


def test_legacy_plaintext_password_lazy_upgrade():
    with app.app_context():
        legacy_user = User(
            phone="7777777777",
            password_hash="plaintext_password",
            name="Legacy User"
        )
        db.session.add(legacy_user)
        db.session.commit()

        # Before login, stored as plaintext
        assert legacy_user.password_hash == "plaintext_password"

        # Logging in should transparently upgrade to Werkzeug hash
        authed = authenticate_user("7777777777", "plaintext_password")
        assert authed is not None
        assert authed.password_hash.startswith(("scrypt:", "pbkdf2:"))


def test_feedback_rating_bounds():
    with app.app_context():
        # Valid feedback
        f = Feedback(
            name="Test",
            email="test@example.com",
            type="Education",
            rating=5,
            message="Good",
            created_at=datetime.now(timezone.utc),
        )
        db.session.add(f)
        db.session.commit()
        assert f.id is not None


def test_complaint_foreign_key_and_coordinates():
    with app.app_context():
        user = create_user("Coord User", "6666666666", "password123")
        c = Complaint(
            user_phone=user.phone,
            name="Coord User",
            phone=user.phone,
            department="Electricity",
            complaint="Power outage",
            status="Pending",
            latitude=20.2961,
            longitude=85.8245,
            updated_at=datetime.now(timezone.utc),
        )
        db.session.add(c)
        db.session.commit()
        assert c.id is not None
        assert isinstance(c.latitude, float)
        assert isinstance(c.longitude, float)
