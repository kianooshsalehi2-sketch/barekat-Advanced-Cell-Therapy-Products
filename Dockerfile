FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Package discovery uses src/, and project metadata references README.md.
# Copy both before building/installing the package.
COPY pyproject.toml README.md ./
COPY src/ ./src/

# Install only runtime dependencies in the application image.
RUN pip install --no-cache-dir .

COPY alembic/ ./alembic/
COPY alembic.ini ./
COPY static/ ./static/

EXPOSE 8000

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
