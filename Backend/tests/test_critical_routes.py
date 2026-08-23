import app as app_module

from database import Complaint, User, db, password_hash_for_import
from werkzeug.security import check_password_hash
from email_service import EmailService


def register_and_login(client):
    response = client.post("/signup", data={"name": "Test User", "phone": "9999999999", "password": "password123"})
    assert response.status_code == 302
    response = client.post("/user_login", data={"phone": "9999999999", "password": "password123"})
    assert response.status_code == 302


def submit_complaint(client):
    return client.post("/submit_complaint", data={
        "name": "Test User", "phone": "9999999999", "district": "Cuttack", "block": "Test Block",
        "gp": "Test GP", "village": "Test Village", "landmark": "Test landmark", "pincode": "753001",
        "department": "Education", "complaint": "Test complaint", "latitude": "20.4625", "longitude": "85.8830",
    })


def test_citizen_complaint_feedback_and_chatbot_workflow(client):
    assert client.get("/").status_code == 200
    register_and_login(client)
    with app_module.app.app_context():
        assert db.session.scalar(db.select(User.password_hash)).startswith(("scrypt:", "pbkdf2:"))
    assert submit_complaint(client).status_code == 302
    assert client.get("/mycomplaints").status_code == 200
    assert client.get("/profile").status_code == 200
    assert client.get("/leaderboard").status_code == 200
    assert client.get("/api/complaints").status_code == 200

    with app_module.app.app_context():
        complaint_id = db.session.scalar(db.select(Complaint.id))

    edit_response = client.put(f"/api/complaint/{complaint_id}", json={"complaint": "Updated complaint"})
    assert edit_response.status_code == 200
    feedback = client.post("/submit_feedback", data={
        "name": "Test User", "email": "test@example.com", "type": "Education", "rating": "5", "message": "Great",
    })
    assert feedback.status_code == 302
    assert client.get("/community").status_code == 200

    greeting = client.post("/chat", json={"message": "initial_greeting"})
    assert greeting.status_code == 200
    status = client.post("/chat", json={"message": "check status"})
    assert status.status_code == 200
    result = client.post("/chat", json={"message": str(complaint_id)})
    assert f"#{complaint_id}" in result.get_json()["response"]


def test_admin_dashboard_status_csv_and_email_configuration(client, monkeypatch):
    register_and_login(client)
    assert submit_complaint(client).status_code == 302
    client.get("/logout")

    login = client.post("/admin_login", data={"email": "admin@test.local", "password": "test-admin-password"})
    assert login.status_code == 302

    monkeypatch.setattr(app_module, "generate_charts", lambda: {})
    monkeypatch.setattr(app_module, "generate_odisha_heatmap", lambda: "admin_charts/odisha_heatmap.html")
    assert client.get("/admin_dashboard").status_code == 200
    assert client.get("/admin/export/complaints.csv").status_code == 200
    assert client.post("/api/ask", json={"question": "total complaints"}).status_code == 200

    with app_module.app.app_context():
        complaint_id = db.session.scalar(db.select(Complaint.id))
    update = client.post("/admin_update_status", data={"cid": complaint_id, "status": "In Progress"})
    assert update.status_code == 302
    with app_module.app.app_context():
        assert db.session.get(Complaint, complaint_id).status == "In Progress"

    service = EmailService()
    assert service.get_department_email("Education") is not None or service.sender_email is None


def test_legacy_passwords_are_hashed_during_import():
    migrated_hash = password_hash_for_import("legacy-plaintext-password")
    assert migrated_hash != "legacy-plaintext-password"
    assert check_password_hash(migrated_hash, "legacy-plaintext-password")
