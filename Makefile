.PHONY: validate-trl5 validate-real-cohort staging-smoke-test setup infra generate-data train evaluate api worker test lint migrate

setup:
	pip install -e ".[dev]"

infra:
	docker compose up -d postgres redis minio storage-init

generate-data:
	python scripts/generate_data.py --patients 300

train:
	python scripts/train_model.py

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

validate-real-cohort:
	python scripts/validate_real_immune_cohort.py --out-dir real-cohort-evidence

staging-smoke-test:
	bash scripts/staging_smoke_test.sh
