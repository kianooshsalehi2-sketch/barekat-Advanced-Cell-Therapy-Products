FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 cellforge \
    && useradd --system --uid 10001 --gid cellforge --create-home cellforge

# Editable installation needs both the declared README and the src package tree.
COPY --chown=10001:10001 pyproject.toml README.md ./
COPY --chown=10001:10001 src/ src/
RUN pip install -e ".[dev]" \
    && mkdir -p /app/data /tmp \
    && chown -R 10001:10001 /app /tmp

COPY --chown=10001:10001 alembic/ alembic/
COPY --chown=10001:10001 alembic.ini .
COPY --chown=10001:10001 static/ static/
COPY --chown=10001:10001 scripts/ scripts/

ENV PYTHONPATH=/app/src
EXPOSE 8000

USER 10001:10001

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
