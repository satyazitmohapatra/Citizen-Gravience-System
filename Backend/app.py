# app.py - Citizen Grievance System (Production Hardened)
from __future__ import annotations

import logging
import os
import random
from datetime import datetime, timedelta, timezone

import matplotlib
import pandas as pd
from dotenv import load_dotenv
from flask import (Flask, flash, jsonify, make_response, redirect,
                   render_template, request, send_from_directory, session,
                   url_for)
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

# Use non-interactive backend for matplotlib server generation
matplotlib.use('Agg')
import matplotlib.pyplot as plt

import sys

# Ensure backend directory is in sys.path
_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if _CURRENT_DIR not in sys.path:
    sys.path.insert(0, _CURRENT_DIR)

# --- Config and Persistence ---
from config import Config, get_config
from database import (authenticate_user, configure_database, create_user,
                      get_all_complaints, get_complaint_by_id, get_db_connection,
                      get_db_df, get_user_complaints, update_complaint_details,
                      update_complaint_proof, update_complaint_status)
from piu import generate_odisha_heatmap, generate_charts
from storage.local_storage import LocalStorageProvider

# --- Modular Blueprints ---
from chatbot import chat_bp
from uploads import upload_bp
from features import api_bp, admin_features_bp
from admin_chatbot import get_chatbot_response

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("citizen_grievance")

# Load environment variables
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"), override=False)
load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)

# Determine config profile
config_class = get_config()

app = Flask(
    __name__,
    template_folder=config_class.TEMPLATES_DIR,
    static_folder=config_class.STATIC_DIR,
    static_url_path="/static",
)
app.config.from_object(config_class)
if hasattr(config_class, "init_app"):
    config_class.init_app(app)

# Ensure upload folders exist
for folder_key in ("UPLOAD_FOLDER", "ADMIN_PROOF_FOLDER", "CHART_FOLDER", "PROFILE_PHOTOS_FOLDER"):
    folder_path = app.config.get(folder_key)
    if folder_path:
        os.makedirs(folder_path, exist_ok=True)

# Initialize storage provider
storage_provider = LocalStorageProvider(base_directory=app.config["STATIC_DIR"])

# Initialize Database
configure_database(app)


# ==================== JINJA FILTERS ====================
@app.template_filter('datetimeformat')
def datetimeformat(value, format="%d %b %Y"):
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt.strftime(format)
        except (ValueError, TypeError):
            return value
    elif isinstance(value, datetime):
        return value.strftime(format)
    return value


# ==================== HEALTH & READINESS ====================
@app.route("/health")
def health():
    """Lightweight health check endpoint for container orchestrators (Azure / Docker)."""
    return jsonify({"status": "ok"}), 200


@app.route("/ready")
def readiness():
    """Readiness probe validating database connectivity."""
    try:
        conn = get_db_connection()
        conn.execute("SELECT 1")
        conn.close()
        return jsonify({"status": "ready", "database": "connected"}), 200
    except Exception as e:
        logger.error("Readiness check failed: %s", e)
        return jsonify({"status": "unhealthy", "error": "Database unreachable"}), 503


# ==================== ERROR HANDLERS ====================
def _wants_json_response() -> bool:
    return (
        request.path.startswith("/api/")
        or request.path.startswith("/chat")
        or request.accept_mimetypes.accept_json
        and not request.accept_mimetypes.accept_html
    )


@app.errorhandler(400)
def bad_request_error(e):
    if _wants_json_response():
        return jsonify({"success": False, "error": getattr(e, "description", "Bad Request")}), 400
    return render_template("home.html", error="Bad request"), 400


@app.errorhandler(401)
def unauthorized_error(e):
    if _wants_json_response():
        return jsonify({"success": False, "error": "Unauthorized"}), 401
    flash("Authentication required to access this page.", "warning")
    return redirect(url_for("user_login"))


@app.errorhandler(403)
def forbidden_error(e):
    if _wants_json_response():
        return jsonify({"success": False, "error": "Forbidden"}), 403
    flash("You do not have permission to perform this action.", "danger")
    return redirect(url_for("home"))


@app.errorhandler(404)
def not_found_error(e):
    if _wants_json_response():
        return jsonify({"success": False, "error": "Resource not found"}), 404
    return render_template("home.html", error="Page not found"), 404


@app.errorhandler(405)
def method_not_allowed_error(e):
    if _wants_json_response():
        return jsonify({"success": False, "error": "Method Not Allowed"}), 405
    return render_template("home.html", error="Method not allowed"), 405


@app.errorhandler(500)
def internal_server_error(e):
    logger.error("Internal Server Error: %s", e, exc_info=True)
    if _wants_json_response():
        return jsonify({"success": False, "error": "Internal Server Error"}), 500
    return render_template("home.html", error="An internal server error occurred."), 500


# ==================== RANKING & CIVIC SCORE ====================
def calculate_civic_score(complaints):
    total = len(complaints)
    if total == 0:
        return 0
    
    rejected = sum(1 for c in complaints if (c['status'] or '').lower() == 'rejected')
    rejection_rate = rejected / total
    score = total * (1 - rejection_rate)
    return score


# ==================== AUTH & ACCESS CONTROL ====================
def admin_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access required", "danger")
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper


# ==================== CITIZEN ROUTES ====================
@app.route("/")
def home():
    user_name = None
    if "user" in session:
        user_phone = session["user"]
        conn = get_db_connection()
        user_data = conn.execute("SELECT name FROM users WHERE phone = ?", (user_phone,)).fetchone()
        conn.close()
        user_name = user_data['name'] if user_data and user_data['name'] else f"User#{random.randint(1000, 9999)}"

    return render_template("home.html", user_name=user_name)


@app.route("/report")
def report():
    if not session.get("user"):
        flash("Please login first to submit a report.", "warning")
        return redirect(url_for("user_login", next="report"))
    return render_template("report.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/community_complaints")
def community_complaints():
    conn = get_db_connection()
    complaints = conn.execute(
        "SELECT id, department, complaint, status, district, village, updated_at FROM complaints ORDER BY id DESC"
    ).fetchall()
    conn.close()
    return render_template("community_complaints.html", complaints=complaints)


@app.route("/profile")
def profile():
    if "user" not in session:
        flash("You need to be logged in to view your profile.", "warning")
        return redirect(url_for("user_login"))

    user_phone = session["user"]
    conn = get_db_connection()
    
    user_data = conn.execute("SELECT name, profile_photo FROM users WHERE phone = ?", (user_phone,)).fetchone()
    complaints = conn.execute("SELECT status FROM complaints WHERE user_phone = ?", (user_phone,)).fetchall()
    
    user_name = user_data['name'] if user_data and user_data['name'] else f"User#{random.randint(1000, 9999)}"
    profile_photo = user_data['profile_photo'] if user_data else None

    user_score = calculate_civic_score(complaints)

    all_users = conn.execute("SELECT phone, name FROM users").fetchall()
    scores = []
    for user in all_users:
        user_complaints = conn.execute("SELECT status FROM complaints WHERE user_phone = ?", (user['phone'],)).fetchall()
        score = calculate_civic_score(user_complaints)
        scores.append({'phone': user['phone'], 'score': score})
    
    sorted_scores = sorted(scores, key=lambda x: x['score'], reverse=True)
    user_rank = -1
    for i, score_data in enumerate(sorted_scores):
        if score_data['phone'] == user_phone:
            user_rank = i + 1
            break
            
    conn.close()

    total_complaints = len(complaints)
    stats = {
        'total': total_complaints, 'pending': 0, 'resolved': 0, 'in_progress': 0,
        'rejected': 0, 'escalated': 0
    }
    for c in complaints:
        status = (c['status'] or 'Pending').lower().replace(' ', '_')
        if status in stats:
            stats[status] += 1

    return render_template(
        "profile.html", 
        user_name=user_name,
        user_phone=user_phone,
        profile_photo=profile_photo,
        stats=stats,
        civic_score=user_score,
        rank=user_rank,
    )


@app.route("/leaderboard")
def leaderboard():
    conn = get_db_connection()
    users = conn.execute("SELECT phone, name, profile_photo FROM users").fetchall()
    
    leaderboard_data = []
    for user in users:
        complaints = conn.execute("SELECT status FROM complaints WHERE user_phone = ?", (user['phone'],)).fetchall()
        score = calculate_civic_score(complaints)
        
        user_display_name = user['name'] or f"User#{random.randint(1000, 9999)}"
        leaderboard_data.append({
            'name': user_display_name,
            'score': score,
            'profile_photo': user['profile_photo']
        })
    
    conn.close()
    
    sorted_leaderboard = sorted(leaderboard_data, key=lambda x: x['score'], reverse=True)[:10]
    return render_template("leaderboard.html", leaderboard=sorted_leaderboard)


@app.route("/update_profile", methods=["POST"])
def update_profile():
    if "user" not in session:
        return redirect(url_for("user_login"))

    new_name = request.form.get("name")
    user_phone = session["user"]
    
    if new_name and new_name.strip():
        conn = get_db_connection()
        conn.execute("UPDATE users SET name = ? WHERE phone = ?", (new_name.strip(), user_phone))
        conn.execute("UPDATE complaints SET name = ? WHERE user_phone = ?", (new_name.strip(), user_phone))
        conn.commit()
        conn.close()
        flash("Profile updated successfully!", "success")
    else:
        flash("Name cannot be empty.", "danger")
        
    return redirect(url_for("profile"))


@app.route("/update_profile_photo", methods=["POST"])
def update_profile_photo():
    if "user" not in session:
        flash("You must be logged in to update your photo.", "danger")
        return redirect(url_for("user_login"))

    user_phone = session["user"]
    if 'profile_photo' not in request.files:
        flash('No file selected', 'danger')
        return redirect(url_for('profile'))
        
    file = request.files['profile_photo']
    if not file or file.filename == '':
        flash('No selected file', 'danger')
        return redirect(url_for('profile'))

    filename = secure_filename(f"{user_phone}_{file.filename}")
    saved_filename = storage_provider.save_file(file, filename, subfolder="profile_photos")
    
    conn = get_db_connection()
    conn.execute("UPDATE users SET profile_photo = ? WHERE phone = ?", (saved_filename, user_phone))
    conn.commit()
    conn.close()
    
    flash("Profile photo updated successfully!", "success")
    return redirect(url_for("profile"))


@app.route("/generate_certificate/<username>")
def generate_certificate(username):
    today_date = datetime.now(timezone.utc).strftime("%B %d, %Y")
    return render_template("certificate.html", username=username, date=today_date)


@app.route("/generate_welcome_certificate/<username>")
def generate_welcome_certificate(username):
    today_date = datetime.now(timezone.utc).strftime("%B %d, %Y")
    return render_template("welcome_certificate.html", username=username, date=today_date)


# ==================== AUTHENTICATION ====================
@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        configured_email = os.getenv("ADMIN_EMAIL")
        configured_password = os.getenv("ADMIN_PASSWORD")

        if configured_email and configured_password and email == configured_email and password == configured_password:
            session["role"] = "admin"
            flash("Admin login successful!", "success")
            return redirect(url_for("admin_dashboard"))
        else:
            flash("Invalid admin credentials", "danger")
            return redirect(url_for("admin_login"))
    return render_template("admin_login.html")


@app.route("/user_login", methods=["GET", "POST"])
def user_login():
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        user = authenticate_user(phone, password)
        if user:
            session["user"] = phone
            session["role"] = "user"
            flash("Login successful!", "success")
            next_page = request.args.get("next")
            return redirect(url_for("report")) if next_page == "report" else redirect(url_for("home"))
        else:
            flash("Invalid credentials", "danger")
            return redirect(url_for("user_login"))
    return render_template("user_login.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name")
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        try:
            create_user(name, phone, password)
            flash("Account created successfully! Please log in.", "success")
            return redirect(url_for("user_login"))
        except IntegrityError:
            flash("Phone number already registered.", "danger")
            return redirect(url_for("signup"))
    return render_template("signup_page.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for("home"))


# ==================== COMPLAINTS ====================
@app.route("/submit_complaint", methods=["POST"])
def submit_complaint():
    if session.get("role") != "user":
        flash("Please log in to submit a complaint.", "danger")
        return redirect(url_for("user_login"))

    form_data = {
        k: request.form.get(k)
        for k in ["name", "phone", "district", "block", "gp", "village", "landmark", "pincode", "department", "complaint", "latitude", "longitude"]
    }
    current_time = datetime.now(timezone.utc)

    # Proof file
    proof_file = request.files.get("proof")
    proof_filename = None
    if proof_file and proof_file.filename:
        filename = secure_filename(f"proof_{form_data['phone']}_{proof_file.filename}")
        proof_filename = storage_provider.save_file(proof_file, filename, subfolder="uploads")

    # Voice proof file
    voice_file = request.files.get("voice_complaint")
    voice_filename = None
    if voice_file and voice_file.filename:
        filename = secure_filename(f"voice_{form_data['phone']}_{voice_file.filename}")
        voice_filename = storage_provider.save_file(voice_file, filename, subfolder="uploads")
        
    lat = float(form_data["latitude"]) if form_data.get("latitude") else None
    lon = float(form_data["longitude"]) if form_data.get("longitude") else None

    conn = get_db_connection()
    conn.execute('''INSERT INTO complaints 
                   (user_phone, name, phone, district, block, gp, village, landmark, pincode, department, complaint, proof, voice_proof, updated_at, latitude, longitude) 
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
              (session["user"], form_data['name'], form_data['phone'], form_data['district'], form_data['block'],
               form_data['gp'], form_data['village'], form_data['landmark'], form_data['pincode'], form_data['department'],
               form_data['complaint'], proof_filename, voice_filename, current_time, lat, lon))
    conn.commit()
    conn.close()

    flash("Complaint submitted successfully!", "success")
    return redirect(url_for("mycomplaints"))


@app.route("/api/complaint/<int:cid>", methods=["DELETE", "PUT"])
def manage_complaint(cid):
    if session.get("role") != "user":
        return jsonify({"success": False, "error": "Authentication required."}), 401
    
    conn = get_db_connection()
    complaint = conn.execute("SELECT user_phone, status FROM complaints WHERE id = ?", (cid,)).fetchone()

    if not complaint:
        conn.close()
        return jsonify({"success": False, "error": "Complaint not found."}), 404
    if complaint["user_phone"] != session["user"]:
        conn.close()
        return jsonify({"success": False, "error": "Authorization failed."}), 403

    if request.method == "DELETE":
        if (complaint["status"] or "Pending").lower() != "pending":
            conn.close()
            return jsonify({"success": False, "error": "Only pending complaints can be deleted."}), 400
        conn.execute("DELETE FROM complaints WHERE id = ?", (cid,))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Complaint deleted successfully."}), 200

    if request.method == "PUT":
        if (complaint["status"] or "Pending").lower() != "pending":
            conn.close()
            return jsonify({"success": False, "error": "Only pending complaints can be edited."}), 400
        
        data = request.get_json()
        if not data:
            conn.close()
            return jsonify({"success": False, "error": "Invalid data."}), 400
            
        allowed_fields = ['department', 'name', 'phone', 'district', 'block', 'gp', 'village', 'landmark', 'pincode', 'complaint']
        update_query = "UPDATE complaints SET "
        update_values = []
        
        for field in allowed_fields:
            if field in data:
                update_query += f"{field} = ?, "
                update_values.append(data[field])

        if not update_values:
            conn.close()
            return jsonify({"success": False, "error": "No valid fields to update."}), 400
            
        update_query += "updated_at = ? WHERE id = ?"
        update_values.extend([datetime.now(timezone.utc), cid])

        conn.execute(update_query, tuple(update_values))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Complaint updated successfully."}), 200


@app.route("/submit_feedback", methods=["POST"])
def submit_feedback():
    name = request.form.get("name")
    email = request.form.get("email")
    ftype = request.form.get("type")
    rating = request.form.get("rating")
    message = request.form.get("message")
    if not all([name, email, ftype, rating, message]):
        flash("All fields are required.", "danger")
        return redirect(url_for("mycomplaints"))
    
    conn = get_db_connection()
    conn.execute('''INSERT INTO feedback (name, email, type, rating, message, created_at)
                 VALUES (?, ?, ?, ?, ?, ?)''',
              (name, email, ftype, int(rating), message, datetime.now(timezone.utc)))
    conn.commit()
    conn.close()
    flash("Thank you for your feedback!", "success")
    return redirect(url_for("mycomplaints"))


@app.route("/mycomplaints")
def mycomplaints():
    if session.get("role") != "user":
        return redirect(url_for("home"))
    user_phone = session.get("user")
    conn = get_db_connection() 
    complaints = conn.execute("SELECT * FROM complaints WHERE user_phone = ? ORDER BY id DESC", (user_phone,)).fetchall()
    conn.close()
    return render_template("mycomplaints.html", complaints=complaints)


@app.route("/community")
def community():
    department = request.args.get("department", "all")
    rating = request.args.get("rating", "all")
    sort = request.args.get("sort", "newest")
    query = "SELECT id, name, email, type, rating, message, created_at FROM feedback WHERE 1=1"
    params = []
    if department != "all":
        query += " AND type = ?"
        params.append(department)
    if rating != "all":
        query += " AND rating >= ?"
        params.append(int(rating))
    if sort == "newest": query += " ORDER BY id DESC"
    elif sort == "oldest": query += " ORDER BY id ASC"
    elif sort == "highest": query += " ORDER BY rating DESC"
    elif sort == "lowest": query += " ORDER BY rating ASC"
    conn = get_db_connection()
    feedbacks = conn.execute(query, params).fetchall()
    conn.close()
    return render_template(
        "community.html",
        feedbacks=feedbacks,
        selected_department=department,
        selected_rating=rating,
        selected_sort=sort,
    )


@app.route("/api/complaints")
def get_complaints_for_map():
    conn = get_db_connection()
    complaints = conn.execute("SELECT latitude, longitude, department, status FROM complaints WHERE latitude IS NOT NULL AND longitude IS NOT NULL").fetchall()
    conn.close()
    complaints_list = [dict(row) for row in complaints]
    return jsonify(complaints_list)


# ==================== ADMIN ROUTES ====================
@app.route("/api/ask", methods=["POST"])
def ask_chatbot():
    if session.get("role") != "admin":
        return jsonify({"error": "Unauthorized"}), 403
    data = request.get_json()
    if not data or "question" not in data:
        return jsonify({"error": "No question provided"}), 400
    question = data["question"]
    answer = get_chatbot_response(question)
    return jsonify({"answer": answer})


@app.route("/admin_dashboard")
@admin_required
def admin_dashboard():
    conn = get_db_connection()
    
    ESCALATION_DAYS = 10
    escalation_threshold = datetime.now(timezone.utc) - timedelta(days=ESCALATION_DAYS)
    conn.execute("""
        UPDATE complaints
        SET status = 'Escalated'
        WHERE status = 'Pending' AND updated_at IS NOT NULL
        AND updated_at <= ?
    """, (escalation_threshold,))
    conn.commit()

    q = request.args.get("q", "").strip()
    page = request.args.get('page', 1, type=int)

    df = get_db_df()
    charts = generate_charts()
    charts['odisha_map'] = generate_odisha_heatmap()
    
    total = len(df)
    by_status = df['status'].fillna('Pending').value_counts().to_dict() if not df.empty else {}
    by_dept = df['department'].fillna('Unknown').value_counts().to_dict() if not df.empty else {}

    base_query = "FROM complaints"
    count_query = "SELECT COUNT(id) " + base_query
    select_query = "SELECT * " + base_query
    params = []

    if q:
        like_q = f"%{q}%"
        where_clause = """
            WHERE user_phone LIKE ? OR phone LIKE ? OR department LIKE ? 
            OR pincode LIKE ? OR district LIKE ? OR village LIKE ? OR complaint LIKE ?
        """
        count_query += where_clause
        select_query += where_clause
        params = [like_q] * 7
    
    total_complaints = conn.execute(count_query, params).fetchone()[0]
    
    select_query += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([app.config['PER_PAGE'], (page - 1) * app.config['PER_PAGE']])
    
    complaints_page = conn.execute(select_query, params).fetchall()

    class Pagination:
        def __init__(self, page, per_page, total_count):
            self.page, self.per_page, self.total_count = page, per_page, total_count
        @property
        def pages(self): return -(-self.total_count // self.per_page) if self.per_page else 1
        @property
        def has_prev(self): return self.page > 1
        @property
        def has_next(self): return self.page < self.pages
        @property
        def prev_num(self): return self.page - 1
        @property
        def next_num(self): return self.page + 1
        def iter_pages(self, left_edge=1, left_current=2, right_current=2, right_edge=1):
            last = 0
            for num in range(1, self.pages + 1):
                if num <= left_edge or \
                   (self.page - left_current - 1 < num < self.page + right_current) or \
                   num > self.pages - right_edge:
                    if last + 1 != num: yield None
                    yield num
                    last = num

    complaints_pagination = Pagination(page, app.config['PER_PAGE'], total_complaints)
    complaints_pagination.items = complaints_page

    feedbacks = conn.execute("SELECT id, name, email, type, rating, message, created_at FROM feedback ORDER BY id DESC").fetchall()

    five_days_ago = datetime.now(timezone.utc) - timedelta(days=5)
    alerts = conn.execute("""SELECT id, district, department, complaint, updated_at
                 FROM complaints
                 WHERE status='Pending' AND updated_at IS NOT NULL 
                       AND updated_at <= ?""", (five_days_ago,)).fetchall()
    
    escalated_complaints = conn.execute("""SELECT id, district, department, complaint, updated_at
                                          FROM complaints
                                          WHERE status='Escalated' ORDER BY updated_at ASC""").fetchall()

    conn.close()

    return render_template(
        "admin_dashboard.html",
        charts=charts, total=total,
        by_status=by_status, by_dept=by_dept,
        complaints_pagination=complaints_pagination,
        feedbacks=feedbacks,
        alerts=alerts,
        escalated_complaints=escalated_complaints,
        q=q,
    )


@app.route("/admin_update_status", methods=["POST"])
@admin_required
def admin_update_status_route():
    cid = request.form.get("cid")
    new_status = request.form.get("status")
    proof_file = request.files.get("admin_proof")
    admin_proof_filename = None
    if proof_file and proof_file.filename:
        filename = secure_filename(proof_file.filename)
        admin_proof_filename = storage_provider.save_file(proof_file, filename, subfolder="admin_proofs")

    if new_status and new_status.lower().strip() == "resolved" and not admin_proof_filename:
        flash("Please attach proof when marking resolved.", "danger")
        return redirect(request.referrer or url_for("admin_dashboard"))

    update_complaint_status(int(cid), new_status, admin_proof_filename)
    flash("Complaint status updated.", "success")
    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route('/admin_charts/<path:filename>')
@admin_required
def admin_charts(filename):
    return send_from_directory(app.config["CHART_FOLDER"], filename)


@app.route('/admin_proofs/<path:filename>')
def admin_proofs(filename):
    return send_from_directory(app.config["ADMIN_PROOF_FOLDER"], filename)


@app.route("/admin/user/<user_phone>")
@admin_required
def admin_user_view(user_phone):
    complaints = get_user_complaints(user_phone)
    return render_template("admin_user_view.html", user_phone=user_phone, complaints=complaints)


@app.route("/admin/complaint/<int:cid>")
@admin_required
def admin_complaint_view(cid):
    complaint = get_complaint_by_id(cid)
    if not complaint:
        flash("Complaint not found", "danger")
        return redirect(url_for("admin_dashboard"))
    return render_template("admin_complaint_view.html", complaint=complaint)


# ==================== BLUEPRINT REGISTRATION ====================
app.register_blueprint(api_bp)
app.register_blueprint(admin_features_bp)
app.register_blueprint(chat_bp)
app.register_blueprint(upload_bp)

# ==================== MAIN ENTRYPOINT ====================
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    app.run(host="0.0.0.0", port=port)
