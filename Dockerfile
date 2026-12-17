FROM python:3.12-slim AS builder

ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && python -m venv "$VIRTUAL_ENV" \
    && "$VIRTUAL_ENV/bin/pip" install --no-cache-dir --upgrade pip setuptools wheel \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-cache-dir .

FROM python:3.12-slim AS runtime

ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONPATH=/app/src
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DEBIAN_FRONTEND=noninteractive

# Strict repository signature checks: any unverifiable index stops the build.
RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends libpq5 libgomp1 \
    && apt-get purge -y --auto-remove \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/*

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY alembic/ alembic/
COPY alembic.ini .
COPY static/ static/
COPY src/ src/

RUN groupadd --system --gid 10001 cellforge \
    && useradd --system --uid 10001 --gid cellforge --create-home cellforge \
    && mkdir -p /data/uploads /data/models /data/processed \
    && chown -R cellforge:cellforge /app /data /opt/venv

USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
