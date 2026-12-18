# CellForge Isolated Staging DAST and TCP Surface Scan

## Scope and safety
This check is executed only inside the ephemeral GitHub Actions runner created for the repository workflow. The staging Compose stack uses synthetic records and randomized ephemeral credentials. The passive ZAP target is fixed to `http://127.0.0.1:8000/api/v1/health/ready`, a known HTTP 200 readiness route. The Nmap target is fixed to `127.0.0.1` and TCP port `8000`. No user production host, public IP, or third-party system is scanned, and no external tester is granted access.

## Checks
- OWASP ZAP Baseline Scan (`zap-baseline.py`): passive baseline checks starting from the locally running readiness route; JSON and HTML reports are written under `artifacts/security-dast/`. The current spider scope is intentionally limited to this route and does not imply authenticated coverage of all API operations.
- Nmap TCP connect check: `-sT -Pn --reason -p 8000` against loopback only. CI asserts that the expected local staging port is open.
- CI uploads scan reports as the `cellforge-local-dast-network-scan-evidence` artifact even when the workflow fails, where reports were generated.

## Limits
This is an automated, scoped, internal security check—not a full penetration test, not a comprehensive port sweep, and not an independent security attestation. ZAP baseline is passive and unauthenticated in this invocation; authenticated API coverage is separately provided by repository security regression/E2E tests. The Nmap invocation checks only the explicitly published API TCP port. Findings, warnings, scanner failures, and artifacts must be reviewed before claiming a security gate is cleared. A clean run does not establish absence of vulnerabilities or TRL 5.

## Reproduction
Run `bash scripts/staging_smoke_test.sh` on a Docker-capable isolated runner. The workflow's Docker staging build job invokes it and uploads `artifacts/security-dast/` as a CI artifact.
