# Citizen Grievance System

Production-ready Flask application for citizen grievance registration, administrative dispatch, analytics dashboards, spatial heatmaps, CSV data export, email notification pipelines, and AI chatbot assistance. 

The application is architected for **PostgreSQL** in production, with schema versioning managed by **Alembic**, modular file storage abstractions, and containerization ready for **Microsoft Azure** (Azure Container Apps / App Service & Azure Database for PostgreSQL Flexible Server).

---

## Architecture Overview

```text
Citizen / Admin Web Client
           │ (HTTP / HTTPS)
           ▼
     Flask App (3.1.2)
  ├── Blueprints (API, Uploads, Chatbot, Admin Features)
  ├── Storage Layer (LocalStorageProvider / Pluggable Blob Provider)
  ├── View & Template Engine (Jinja2, Matplotlib, Folium Maps)
  └── Persistence Layer (SQLAlchemy 2.0 & psycopg3)
           │
           ▼
   PostgreSQL Database (Alembic Managed)
```

---

## Directory Structure

```text
Citizen-Gravience-System/
│
├── Backend/
│   ├── app.py                     # Application entry point & core routes
│   ├── config.py                  # Class-based environment configs (Dev, Test, Prod)
│   ├── database.py                # SQLAlchemy models & query layer
│   ├── chatbot.py                 # Citizen conversational chatbot
│   ├── admin_chatbot.py           # Admin analytical chatbot
│   ├── email_service.py           # Notification & escalation email dispatcher
│   ├── features.py                # CSV export & API routes
│   ├── piu.py                     # Heatmap & static charts engine
│   ├── uploads.py                 # File upload endpoints
│   ├── storage/                   # Storage provider abstraction (Local, Azure Blob)
│   ├── requirements.txt           # Production dependencies
│   └── tests/                     # Unit and integration test suite
│
├── Frontend/
│   ├── static/                    # CSS, JS, uploads, and generated charts
│   └── templates/                 # Jinja2 HTML templates
│
├── migrations/                    # Alembic migration scripts
│   ├── versions/                  # Database revision history
│   └── env.py                     # Migration runner configuration
│
├── scripts/
│   ├── init_db.py                 # Database initialization / migration runner
│   ├── migrate_sqlite_to_postgres.py # SQLite-to-PostgreSQL import tool
│   ├── seed_data.py               # Development seed utility
│   └── validate_migration.py      # Database parity & integrity validation
│
├── docs/                          # Architecture audit, validation & Azure guides
├── Dockerfile                     # Production multi-stage container build
├── .dockerignore                  # Docker exclusion rules
├── .gitignore                     # Git tracking exclusions
├── .env.example                   # Environment configuration template
├── alembic.ini                    # Alembic configuration
└── README.md                      # Project documentation
```

---

## Getting Started (Local Development)

### 1. Prerequisites
- Python 3.11+
- PostgreSQL 14+ (or SQLite for automated unit tests)

### 2. Clone & Virtual Environment Setup
```powershell
# Create virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r Backend/requirements.txt
pip install pytest
```

### 3. Environment Configuration
Copy the template and configure your environment:
```powershell
cp .env.example .env
```
Fill in the variables in `.env`:
- `DATABASE_URL`: e.g. `postgresql+psycopg://postgres:password@localhost:5432/citizen_db`
- `SECRET_KEY`: A secure random string for Flask sessions
- `ADMIN_EMAIL` and `ADMIN_PASSWORD`: Administrator credentials

### 4. Database Setup & Migrations
```powershell
# Run Alembic migrations to create/upgrade schema
python scripts/init_db.py
# Or directly via Alembic:
alembic upgrade head
```

### 5. Run the Application
```powershell
python Backend/app.py
```
Visit `http://localhost:8000` in your web browser.

---

## SQLite to PostgreSQL Migration

If migrating existing data from `Backend/civic.db`:
```powershell
# 1. Run migrations on PostgreSQL target
python scripts/init_db.py

# 2. Run data migration (read-only on SQLite)
python scripts/migrate_sqlite_to_postgres.py

# 3. Validate database integrity
python scripts/validate_migration.py
```

---

## Running Automated Tests

```powershell
python -m pytest Backend/tests -v
```

---

## Docker Containerization

```powershell
# Build Docker image
docker build -t citizen-grievance-system:latest .

# Run container
docker run -p 8000:8000 --env-file .env -e PORT=8000 citizen-grievance-system:latest
```

Health endpoint:
```powershell
curl http://localhost:8000/health
```

---

## Azure Production Deployment

Refer to [`docs/azure-deployment-guide.md`](docs/azure-deployment-guide.md) for full Azure deployment procedures, container registry publishing, and PostgreSQL Flexible Server configuration.
