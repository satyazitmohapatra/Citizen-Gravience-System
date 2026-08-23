# Citizen Grievance System

Flask application for citizen complaints, administration, analytics, CSV
exports, email notifications, uploads, and chatbots. The production database is
PostgreSQL accessed through SQLAlchemy.

## Layout

```
Frontend/     Jinja templates and browser-facing static assets
Backend/      Flask application, PostgreSQL models, geodata, dependencies
scripts/      PostgreSQL initialization, migration, and optional seed commands
tests/        Focused database and critical-route tests
docs/         Migration plan and validation record
```

`Backend/civic.db` is retained as a read-only SQLite migration source. It is not
used by normal application execution.

## Prerequisites

- Python 3.11+
- A PostgreSQL 14+ database (Azure Database for PostgreSQL Flexible Server is
  supported)
- A PostgreSQL connection string using psycopg, for example:
  `postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require`

## Environment configuration

Copy `.env.example` to `Backend/.env` for local development and fill in the
values. Do not commit that file.

Required variables:

- `DATABASE_URL` – PostgreSQL SQLAlchemy URL.
- `SECRET_KEY` – long random value used to sign Flask sessions.
- `ADMIN_EMAIL`, `ADMIN_PASSWORD` – administrator login credentials.

Email notification variables are `SMTP_SERVER`, `SMTP_PORT`, `SENDER_EMAIL`,
`SENDER_PASSWORD`, `EDUCATION_EMAIL`, `EDUCATION_PASSWORD`, `ROADS_EMAIL`,
`ROADS_PASSWORD`, `ELECTRICITY_EMAIL`, `ELECTRICITY_PASSWORD`,
`SANITATION_EMAIL`, `SANITATION_PASSWORD`, `WATER_SUPPLY_EMAIL`, and
`WATER_SUPPLY_PASSWORD`.

## Local development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r Backend/requirements-dev.txt

# Set DATABASE_URL and SECRET_KEY in Backend/.env before these commands.
python scripts/init_db.py
python Backend/app.py
```

The app listens on Flask's local development port. Production containers use
Gunicorn and the `PORT` environment variable.

## SQLite to PostgreSQL migration

1. Back up `Backend/civic.db`.
2. Set `DATABASE_URL` and `SECRET_KEY` in the environment or `Backend/.env`.
3. Initialize the empty PostgreSQL target and run the importer:

   ```powershell
   python scripts/init_db.py
   python scripts/migrate_sqlite_to_postgres.py
   ```

The importer preserves IDs, imports users before complaints, converts legacy
passwords to secure hashes, preserves file metadata only, resets PostgreSQL
sequences, and compares table row counts. It never changes the SQLite source.
Reruns skip existing primary keys by default; use `--upsert` only when you
intend to overwrite imported target rows.

Use `python scripts/seed_data.py` only when the optional
`SEED_DEPARTMENT_ADMIN_*` environment variables are configured.

## Tests

```powershell
python -m pytest tests -q
```

The test suite uses an isolated in-memory SQLite database only under the
explicit `FLASK_TESTING` setting. Normal and production startup reject non-
PostgreSQL database URLs.

## Docker

Build from the repository root so templates and static files are included:

```powershell
docker build -f Backend/Dockerfile -t citizen-grievance-system .
docker run --rm -p 8000:8000 --env-file Backend/.env -e PORT=8000 citizen-grievance-system
```

The image runs `gunicorn app:app` on `0.0.0.0:$PORT`; `.dockerignore` prevents
local secrets, SQLite data, generated uploads, and caches from being copied to
the image.

## Azure prerequisites

1. Provision Azure Database for PostgreSQL Flexible Server and a database.
2. Allow the application network to reach PostgreSQL and require TLS.
3. Set `DATABASE_URL` (with `sslmode=require`), `SECRET_KEY`, administrator,
   and SMTP values as App Service/Container App secret settings—not image
   values.
4. Run `scripts/init_db.py` and the SQLite importer once from a trusted
   environment with network access to PostgreSQL.
5. Deploy the root-context image and configure `PORT` to match the platform.
6. Persist or replace local uploads with Azure Blob Storage before relying on
   uploaded files across restarts or replicas.

See [the migration plan](docs/postgresql-migration-plan.md) and
[validation record](docs/postgresql-validation.md) for schema and sign-off
details.
