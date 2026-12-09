FROM python:3.10-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    portaudio19-dev \
    ffmpeg \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements-api.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements-api.txt

# Copy application code
COPY . .

# Create dedicated non-root runtime user and grant writable workspace permissions
RUN groupadd --gid 10001 vidur && \
    useradd --uid 10001 --gid vidur --create-home --shell /bin/bash vidur && \
    chown -R vidur:vidur /app

USER vidur

# Expose port
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

# Initialize base schema, apply Alembic migrations, then start the API server
CMD ["sh", "-c", "python -c \"from app.db.database import init_db; init_db()\" && python -m alembic upgrade head && python api_server.py"]
