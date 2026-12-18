FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
COPY src/ src/
RUN pip install --no-cache-dir -e ".[dev]"

COPY alembic/ alembic/
COPY alembic.ini .
COPY static/ static/
COPY scripts/ scripts/

ENV PYTHONPATH=/app/src
EXPOSE 8000

RUN groupadd --system --gid 10001 cellforge \
    && useradd --system --uid 10001 --gid 10001 --create-home --home-dir /home/cellforge --shell /usr/sbin/nologin cellforge \
    && mkdir -p /data \
    && chown -R 10001:10001 /app /data /home/cellforge

USER 10001:10001

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
