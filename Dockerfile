# Build dependencies and package wheels in an isolated stage.
FROM ghcr.io/multi-py/python-uvicorn:py3.12-slim-LATEST AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ src/

# Install runtime dependencies only. Developer/test tools are not copied into the runtime image.
RUN pip install --no-cache-dir --prefix=/install .

# Minimal runtime stage: no compiler, headers, pip cache or development extras.
FROM ghcr.io/multi-py/python-uvicorn:py3.12-slim-LATEST

# Upgrade the final runtime OS layer too. Updating only the builder stage would
# leave inherited Debian/glibc/OpenSSL packages vulnerable in the shipped image.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get dist-clean

WORKDIR /app

COPY --from=builder /install /usr/local
COPY alembic/ alembic/
COPY alembic.ini .
COPY static/ static/
COPY scripts/ scripts/

EXPOSE 8000

RUN groupadd --system --gid 10001 cellforge \
    && useradd --system --uid 10001 --gid 10001 --create-home --home-dir /home/cellforge --shell /usr/sbin/nologin cellforge \
    && mkdir -p /data \
    && chown -R 10001:10001 /app /data /home/cellforge

USER 10001:10001

CMD ["python", "-m", "uvicorn", "barekat_cell_therapy.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
