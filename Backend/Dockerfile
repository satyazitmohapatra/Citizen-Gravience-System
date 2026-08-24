FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    libgdal-dev \
    libgeos-dev \
    libproj-dev \
    proj-data \
    proj-bin \
    && rm -rf /var/lib/apt/lists/*

COPY Backend/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

# Application
COPY Backend /app/Backend

# Alembic configuration and migrations
COPY alembic.ini /app/alembic.ini
COPY migrations /app/migrations

# Required application files
COPY Frontend /app/Frontend

WORKDIR /app/Backend

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120", "app:app"]