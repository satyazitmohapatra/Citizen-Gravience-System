# ==============================================================================
# Citizen Grievance System - Production Dockerfile
# Optimized for Azure Container Apps / Azure App Service
# ==============================================================================

FROM python:3.12-slim AS base

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    FLASK_ENV=production

WORKDIR /app

# Install system dependencies needed for spatial data & compilation if needed
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY Backend/requirements.txt /app/Backend/requirements.txt
RUN pip install --no-cache-dir -r /app/Backend/requirements.txt

# Copy application source code
COPY Backend/ /app/Backend/
COPY Frontend/ /app/Frontend/
COPY migrations/ /app/migrations/
COPY alembic.ini /app/alembic.ini

# Create non-root user and setup permissions for upload directories
RUN useradd -m -u 1000 appuser && \
    mkdir -p /app/Frontend/static/uploads \
             /app/Frontend/static/admin_proofs \
             /app/Frontend/static/profile_photos \
             /app/Frontend/static/admin_charts && \
    chown -R appuser:appuser /app

USER appuser

# Expose container port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8000}/health || exit 1

# Production WSGI Server startup (migrations managed separately)
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8000} --workers 3 --timeout 120 --access-logfile - --error-logfile - --chdir /app/Backend app:app"]
