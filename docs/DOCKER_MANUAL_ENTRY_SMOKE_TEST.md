# Docker manual-entry smoke test

The `Docker Compose manual patient entry E2E` workflow builds the API image and starts PostgreSQL and Redis on a GitHub-hosted Docker runner. It applies Alembic migrations, checks that the dashboard serves the manual-entry form, submits a de-identified synthetic test profile to `POST /api/v1/patients/`, and reads it back through `GET /api/v1/patients/{patient_id}` to verify persistence.

The workflow uses local object storage and disables authentication only for this isolated CI test environment. It does not change deployment security settings or validate clinical performance.

Run it from GitHub Actions with `workflow_dispatch`, or let it run for pull requests that touch the application, Docker, migrations, or this workflow.
