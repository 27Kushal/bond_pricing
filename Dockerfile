# Base image digest must be pinned via @sha256:... once Docker is available.
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock

COPY pyproject.toml README.md ./
COPY src ./src
COPY data ./data

CMD ["python", "-m", "bondengine.cli", "--data-dir", "data/sample"]

FROM runtime AS test

COPY requirements-dev.lock .
RUN pip install --no-cache-dir -r requirements-dev.lock

COPY tests ./tests

CMD ["pytest", "-v"]
