.PHONY: validate-trl5 setup infra generate-data train train-real-response train-gse325315-cfrna fetch-gse325315 fetch-gse200296 qc-gse200296 fetch-gse269379-metadata fetch-gse216005-metadata fetch-haematologica-2026-mirna-metadata validate-toxicity-metadata evaluate api worker test lint migrate

setup:
	pip install -e ".[dev]"

infra:
	docker compose up -d postgres redis minio minio-init

generate-data:
	python scripts/generate_data.py --patients 300

# Legacy synthetic demo model; not a real-data or clinical model.
train:
	python scripts/train_model.py

# Exploratory GSE267097 research baseline; not connected to the production API.
train-real-response:
	python scripts/train_real_response_baseline.py

# Download and integrity-check the public GSE325315 cfRNA count matrix and sample metadata.
fetch-gse325315:
	python scripts/download_geo325315.py

# Reconcile public subject aliases and run a Cohort-3-held-out cfRNA research baseline.
train-gse325315-cfrna:
	python scripts/train_gse325315_cfrna_baseline.py

# Download and integrity-check the public GSE200296 NanoString RCC CRS cohort.
# This is exploratory only; the published cohort has 40 CRS and 3 no-CRS samples.
fetch-gse200296:
	python scripts/download_geo200296.py

# Descriptive NanoString raw-count and sample-level QC; no outcome modelling.
qc-gse200296:
	python scripts/qc_geo200296.py

# Public ICANS sample metadata only; does not download the large single-cell archive.
fetch-gse269379-metadata:
	python scripts/download_toxicity_metadata.py --accession GSE269379

# Public ICAHT GEO Series Matrix only; restricted/large supplementary data are not downloaded.
fetch-gse216005-metadata:
	python scripts/download_toxicity_metadata.py --accession GSE216005

# Audit the public BioSample metadata for the Haematologica plasma-miRNA cohort.
# The 61-to-53 patient discrepancy blocks expression-matrix construction and model training.
fetch-haematologica-2026-mirna-metadata:
	python scripts/download_haematologica_2026_mirna_metadata.py

# Check source/extract hashes and prove toxicity metadata remains non-clinical.
validate-toxicity-metadata:
	python scripts/validate_toxicity_metadata.py

evaluate:
	python scripts/evaluate_model.py

api:
	uvicorn barekat_cell_therapy.api.main:app --reload --host 0.0.0.0 --port 8000

worker:
	celery -A barekat_cell_therapy.tasks.celery_app worker --loglevel=info

migrate:
	alembic upgrade head

test:
	pytest tests/ -v

lint:
	ruff check src tests scripts

validate-trl5:
	python scripts/validate_trl5.py

# Run only after Alembic revision 007 and after a verified immutable backup.
# Requires a managed KMS/Secrets Manager key ring in staging/production.
migrate-phi-objects:
	python scripts/migrate_phi_object_storage.py

dry-run-phi-objects:
	python scripts/migrate_phi_object_storage.py --dry-run

# Run only after Alembic revision 007 and after a verified immutable backup.
# Requires a managed KMS/Secrets Manager key ring in staging/production.
migrate-phi-objects:
	python scripts/migrate_phi_object_storage.py

dry-run-phi-objects:
	python scripts/migrate_phi_object_storage.py --dry-run
