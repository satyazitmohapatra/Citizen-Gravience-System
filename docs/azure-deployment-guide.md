# Azure Deployment Guide — Citizen Grievance System

This guide outlines the production deployment workflow for running the **Citizen Grievance System** on Microsoft Azure using **Azure Container Apps** or **Azure App Service (Linux Containers)** with **Azure Database for PostgreSQL Flexible Server**.

---

## 1. Architecture Overview

```text
[ Citizen / Admin Browsers ]
             │ (HTTPS)
             ▼
[ Azure App Service / Container Apps ]
   ├─ Gunicorn WSGI Server (0.0.0.0:$PORT)
   ├─ Flask Application
   └─ Local / Pluggable Storage
             │ (TLS 1.2 / 1.3)
             ▼
[ Azure Database for PostgreSQL Flexible Server ]
   (Managed PostgreSQL 14+, Automated Backups, High Availability)
```

---

## 2. Environment Variables Configuration

Configure the following application settings in the **Azure App Service Configuration** or **Container App Environment Secrets**:

| Variable Name | Required | Description / Example |
| :--- | :--- | :--- |
| `DATABASE_URL` | **Yes** | `postgresql+psycopg://<user>:<password>@<server-name>.postgres.database.azure.com:5432/<dbname>?sslmode=require` |
| `SECRET_KEY` | **Yes** | 64+ character random string for session cryptographic signing. |
| `FLASK_ENV` | **Yes** | `production` |
| `PORT` | **Yes** | Set automatically by Azure (typically `80` or `8000`). Gunicorn binds to `0.0.0.0:$PORT`. |
| `ADMIN_EMAIL` | **Yes** | Primary administrative login email. |
| `ADMIN_PASSWORD` | **Yes** | Secure administrator password. |
| `SMTP_SERVER` | Optional | e.g. `smtp.gmail.com` or `smtp.sendgrid.net` |
| `SMTP_PORT` | Optional | `587` |
| `SENDER_EMAIL` | Optional | Outgoing notification email address. |
| `SENDER_PASSWORD` | Optional | SMTP authentication password / App token. |
| `ESCALATION_ADMIN_EMAIL` | Optional | Target email for ticket escalation notifications. |

> [!IMPORTANT]
> Never set real secrets inside the Docker image or `.env` files committed to source control. Always inject them via Azure Key Vault references or App Service Application Settings.

---

## 3. Database Preparation & Migration Lifecycle

1. **Provision PostgreSQL Flexible Server:**
   - Create an Azure Database for PostgreSQL Flexible Server.
   - In **Networking**, ensure "Allow public access from any Azure service within Azure to this server" is enabled, or configure a private virtual network.
   - Require SSL/TLS connections (`sslmode=require`).

2. **Run Alembic Migrations:**
   Before or during initial deployment, execute database migrations from an administrative terminal or CI pipeline with network access to the PostgreSQL server:
   ```bash
   export DATABASE_URL="postgresql+psycopg://<user>:<password>@<server>.postgres.database.azure.com:5432/<dbname>?sslmode=require"
   alembic upgrade head
   ```

3. **Validate Migration:**
   ```bash
   python scripts/validate_migration.py
   ```

---

## 4. Container Build & Push (Azure Container Registry)

```bash
# 1. Log in to Azure Container Registry
az acr login --name <acr_registry_name>

# 2. Build and Tag Docker Image
docker build -t <acr_registry_name>.azurecr.io/citizen-grievance-system:latest .

# 3. Push Image to ACR
docker push <acr_registry_name>.azurecr.io/citizen-grievance-system:latest
```

---

## 5. App Service / Container App Configuration

1. Set the image URI to `<acr_registry_name>.azurecr.io/citizen-grievance-system:latest`.
2. Configure **Health Probes**:
   - Path: `/health`
   - Port: `$PORT` (8000)
   - Interval: 30s
3. Verify the deployment:
   ```bash
   curl -I https://<your-app-name>.azurewebsites.net/health
   ```

---

## 6. Future File Storage Evolution (Azure Blob Storage)

The application includes a `StorageProvider` abstraction (`Backend/storage/base.py`). In high-concurrency multi-replica Azure deployments, implement `AzureBlobStorageProvider` using `azure-storage-blob` to persist uploaded proofs and photos directly in an Azure Storage container.
