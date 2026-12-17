FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-cache-dir -e ".[dev]"
COPY alembic/ alembic/
COPY alembic.ini .
COPY static/ static/
# Keep the non-patient cohort source/readiness catalog available in standalone images.
COPY data/real/candidate_studies.json data/real/candidate_studies.json
COPY data/trl/TRL5_READINESS.json data/trl/TRL5_READINESS.json

# Run application processes as a dedicated non-root identity. Writable data paths
# are explicit and receive persistent named volumes from Docker Compose.
RUN groupadd --system --gid 10001 cellforge \
    && useradd --system --uid 10001 --gid 10001 --home-dir /nonexistent \
       --shell /usr/sbin/nologin cellforge \
    && install -d -o 10001 -g 10001 \
       /app/data/uploads /app/data/models /data/processed

ENV PYTHONPATH=/app/src
ENV PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
