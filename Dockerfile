FROM python:3.12-slim

WORKDIR /app

# Keep only runtime shared libraries in the final image. Build toolchains and
# development/test packages are intentionally excluded from the production image.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libgomp1 libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-cache-dir --disable-pip-version-check .

COPY alembic/ alembic/
COPY alembic.ini .
COPY static/ static/
COPY scripts/ scripts/

ENV PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
