# ============================================================
# DataPilot :: App image
# Runs the Streamlit application. Talks to a separate Postgres
# container (see docker/postgres.Dockerfile + docker-compose.yml) —
# this image contains no database.
# ============================================================
FROM python:3.12-slim

WORKDIR /app

# psycopg2-binary bundles its own libpq, so no system Postgres client
# libraries are needed here.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8501

# Python-based health check — avoids adding curl/wget just for this.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

ENTRYPOINT ["streamlit", "run", "app/Home.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
