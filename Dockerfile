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

ENV PYTHONPATH=/app/src
EXPOSE 8000

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
