FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir 'google-auth>=2,<4' 'requests>=2,<3' 'cryptography>=46,<47'
COPY ai_neo /app/ai_neo
COPY scripts/export_legacy_film.py scripts/workflow_archive.py /app/scripts/

EXPOSE 8000
CMD ["python", "-m", "ai_neo.server", "--host", "0.0.0.0", "--db", "/data/ai-neo.sqlite3"]

FROM runtime AS test
COPY tests /app/tests
COPY scripts/deploy-local.sh /app/scripts/deploy-local.sh
COPY scripts/deploy_port.py /app/scripts/deploy_port.py
COPY scripts/deploy_storage.py /app/scripts/deploy_storage.py
CMD ["python", "-m", "unittest", "discover", "-s", "tests", "-q"]

# Keep tests out of the default application image.
FROM runtime AS production
