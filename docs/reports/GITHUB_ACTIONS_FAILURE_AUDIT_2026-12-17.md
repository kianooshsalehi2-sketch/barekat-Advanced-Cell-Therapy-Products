# GitHub Actions Failure Audit — 2026-12-17

## Scope and access limitation

This audit covers the repository's GitHub Actions history, workflow job logs and artifacts, open pull requests, open issues, PR comments, and review threads.

The authenticated GitHub connector in this session does not expose the account-level Notifications/Inbox endpoint, and the connected browser context was unavailable. Therefore, this document is a repository-side audit of CellForge CI/PR signals; it is **not** a claim that every notification in the user's personal GitHub Inbox was read, dismissed, or archived.

## Current result

Repository: `kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products`

Branch: `data/real-cohort-ingestion`

Reviewed HEAD: `995b945b9cb9e3ed03b98c9150a85e953e6451a8`

- Push workflow run [#745](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49911045701): **success**.
- Pull-request workflow run [#746](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49911062161): **success**, all 9 jobs passed on the reviewed HEAD.
- Unit tests: **176 passed, 1 skipped**.
- Ruff: **All checks passed**.
- Dashboard browser E2E/accessibility: **1 passed**.
- TRL simulation validation: all reported model, robustness, and system checks passed in the isolated synthetic validation environment.
- Real-data cohort audit, Docker build, OWASP ZAP API scan, and full Compose integration: successful.
- No open repository Issues, PR comments, or review threads were returned by the available repository endpoints.
- PR [#1](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/pull/1) remains Draft/open and unmerged. The `main` branch was not modified.

## Failure analysis and resolution evidence

| Historical signal | Root cause found in logs | Resolution evidence | Current status |
|---|---|---|---|
| Runs #739–#740: Ruff lint failed | Two auto-fixable Ruff findings in the JCI ingestion script | Commit `c5114e9b` reformatted/split imports and corrected the download redirect handling | Resolved; current lint passes |
| Runs #741–#742: static security gate failed | Bandit identified four medium-confidence-high XML parser findings (B314) in the JCI XLSX reader, plus low findings. pip-audit itself reported no known dependency vulnerabilities. | Commit `b023db63` replaced stdlib ElementTree with `defusedxml.ElementTree` for workbook XML parsing | Resolved at medium/high severity; latest strict Bandit gate passes |
| Runs #733–#734: unit test returned HTTP 429 | Development Redis-unavailable fallback state leaked across tests and repeatedly counted attempts | Commit `55852630` added a short development Redis backoff and per-test reset fixture; `f68f6af7` made the route-order test independent of the shared client fixture | Resolved; current suite 176 passed, 1 skipped |
| Runs #656–#657: dashboard browser test failed | Playwright locator matched both Workspace and Project description fields; later nested Workspace/archive assertions also needed disambiguation | Commits `edad41b4`, `9d160036`, and `269b3b75` narrowed selectors and corrected nested article assertions | Resolved; current browser E2E passes |
| Runs #686–#687: TRL system check and browser bootstrap failed | Isolated validation/admin bootstrap and workspace-role setup produced HTTP 403 or left the E2E admin session unestablished | Commits `962a052a`, `1c5f7337`, `b6640ba0`, `a621b12a`, and `f0d58bdb` corrected isolated bootstrap/authentication and managed-admin setup | Resolved in current simulation and browser jobs |
| Runs #743–#744 and other cancelled attempts | Rapid follow-on commits superseded older in-progress workflow runs | The latest exact-HEAD Push and PR runs completed successfully | Historical cancellation, not an active code failure |

## Security scan findings on the latest successful run

### Bandit and pip-audit

The latest full Bandit inventory contains two **LOW** findings (B404/B603) in `src/barekat_cell_therapy/validation/runner.py`. They relate to use of `subprocess` for the fixed internal validation module. The call uses `sys.executable`, a literal argument vector, `shell=False`, a fixed repository working directory, and a timeout; no request-derived command or shell string is passed. These residual low-severity findings are documented in `docs/SECURITY.md` and are not suppressed.

The latest blocking Bandit scan reports no medium/high findings. The latest pip-audit report lists no known vulnerabilities for the resolved Python dependency set.

### OWASP ZAP API scan

The latest ZAP report scanned 121 URLs. The report contains informational alerts only:
- 128 client-error observations, predominantly expected 401/404 responses from unauthenticated or invalid-path probes;
- 2 authentication-request identification notices;
- 5 non-storable-content notices, including authenticated/health responses marked `no-store`;
- 1 storable/cacheable-content notice for the public `/openapi.json` document.

No actionable High/Medium/Low risk vulnerability alert was present in this report. This was an automated OpenAPI-driven scan against an isolated test stack; it is not an independent authenticated penetration test or a security certification.

## Important interpretation limits

- A successful TRL simulation job means its isolated, synthetic engineering checks passed. It does **not** establish clinical validity, independent multi-site biological validation, GMP readiness, production approval, or whole-product TRL 5. PR #1 continues to define the bounded research-software maturity and exclusions.
- Historical failed runs remain visible in GitHub Actions history and may continue to appear as old Inbox notifications. Their existence does not mean the current HEAD is failing.
- Cancelled runs should not be treated as failed test results when a newer commit superseded them.
- Non-blocking tool/runtime notices (for example pytest-asyncio fixture-loop deprecation and Node's punycode deprecation) remain informational; they did not fail the current workflow.

## Final disposition

The repository-side CI failures investigated in this audit are resolved on reviewed HEAD `995b945b`, and the latest Push and PR workflows are green. No additional application-code change or retry of stale failed runs is required on the evidence reviewed.

This audit file is placed on the feature branch for traceability. It does not alter `main`, merge PR #1, dismiss personal Inbox notifications, or authorize a clinical/production deployment.
