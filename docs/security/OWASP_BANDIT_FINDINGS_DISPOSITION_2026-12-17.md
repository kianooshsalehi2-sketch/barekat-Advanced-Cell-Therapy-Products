# Automated security scan findings and disposition — 17 December 2026

## Scope and evidence source

This report documents the exact artifacts produced by GitHub Actions Push CI run **#953** on commit
`fb5ec2a39273a8b3139d39a48bcf34c007b5cbfc`.

- Push CI: https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49972643444
- PR CI: https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49972649200
- ZAP report artifact ID: `17078254464`
- Bandit / pip-audit artifact ID: `17078698448`

Both Push #953 and PR #954 completed **9/9 jobs successfully**, including unit tests, lint, static/dependency audit, OWASP ZAP API scan, Docker, dashboard E2E/accessibility, TRL-5 simulation checks, real-data cohort audit and full Compose integration. The scan ran against the ephemeral GitHub-hosted CI Compose service at `http://127.0.0.1:8000`; it is not a production or independent third-party penetration test.

## Dependency audit

- `pip-audit` inspected **72 installed dependencies**.
- **0 known vulnerabilities** were reported in the scanned environment at scan time.
- The artifact contains the complete dependency/version list and zero vulnerability entries.
- This is a point-in-time scan of the installed environment, not a guarantee against future advisories, malicious packages, lockfile drift or vulnerabilities in the host/container base image.

## Bandit static analysis

Bandit found **0 High, 0 Medium and 2 Low** findings, both High-confidence:

| ID | Location | Finding | Disposition |
|---|---|---|---|
| B404 | `src/barekat_cell_therapy/validation/runner.py:8` | Import of the subprocess module | Retained as Low; required for a bounded internal validation subprocess. |
| B603 | `src/barekat_cell_therapy/validation/runner.py:43` | Subprocess execution | Retained as Low; command is a fixed `sys.executable -m barekat_cell_therapy.validation.system_check` invocation, fixed repository working directory, controlled environment variables, `shell=False`, captured output and 600-second timeout. |

The subprocess is used by the TRL-5 system-check runner, not constructed from a user-controlled command or shell string. The findings are not suppressed; they remain visible in the report. Residual risk is limited to the validation runner's process invocation and its environment/configuration boundary. Revisit if the command, environment or input contract changes.

## OWASP ZAP API active scan

ZAP reported four alert entries:

| Risk/category | Count | Disposition |
|---|---:|---|
| Low — Timestamp Disclosure - Unix (rule 10096, CWE-497) | 1 alert entry / 4 instances | Triage as false positive: all four exposed values are public DOI suffixes, not runtime timestamps. |
| Informational — Client Error response code returned by server | 131 instances | Informational probe results; mostly expected 401/404 on protected routes or invalid paths, with some 405/422/429 responses to unsupported methods, malformed parameters and rate limiting. Not a vulnerability finding by itself. |
| Informational — Authentication Request Identified | 2 instances | ZAP identified login and user-creation authentication request shapes; this does not demonstrate authenticated role-bypass testing. |
| Informational — Non-Storable Content | 5 instances | `Cache-Control: no-store` on health/login/register responses; expected privacy-preserving cache behavior. |

### Low timestamp alert — exact values

The four instances were returned from the read-only cohort registry:

- `2024024381` — DOI suffix of GSE273170 (`10.1182/blood.2024024381`)
- `2025016689` — DOI suffix of the Dutch 245-patient cohort (`10.1182/bloodadvances.2025016689`)
- `2025028833` — DOI suffix of the T-ICAHT article (`10.1182/blood.2025028833`)
- `2026019953` — DOI suffix of the 444-patient consortium study (`10.1182/bloodadvances.2026019953`)

ZAP interpreted these strings as Unix-like timestamps (all resolving to dates in 2034). They are DOI identifiers embedded in public research metadata. They are not server clock values, request timestamps, secrets, or patient data. The alert is documented as a false positive, not suppressed or hidden.

### Coverage limitation: unauthenticated probing

The ZAP report includes an informational insight that approximately 98% of responses were 4xx. The scan exercised routes without an authenticated researcher/admin session and received many 401/404/405/422 responses. That is consistent with the access controls rejecting unauthenticated or malformed requests; however, it also means this run **does not establish the absence of authenticated authorization flaws**. The two authentication-request detections are not a substitute for a complete authenticated role/project test plan.

## Automated scan conclusion

For this exact CI snapshot:

- Dependency audit: **PASS**, 72 dependencies, 0 known vulnerabilities.
- Bandit: **PASS**, 0 High/Medium and 2 retained Low findings.
- ZAP: **PASS**, 0 Fail entries, 0 High/Medium alerts, 1 Low false-positive DOI/timestamp alert and the informational entries described above.
- Full application CI: **9/9 jobs passed** on both Push #953 and PR #954 for `fb5ec2a`.

“PASS” means the automated CI gates completed within the defined policy. It does **not** mean zero findings, external certification, production security approval, or a completed authenticated penetration test.

## Remaining security work for TRL 5

The operations/security TRL-5 gate remains **PARTIAL**. The following evidence remains outstanding:

1. Independent authenticated penetration test covering viewer/scientist/admin roles, object/project ownership, cross-workspace access, credential lifecycle and abuse/rate-limit paths, with a signed report and remediation closure.
2. Target-environment recovery test from off-site immutable backup, with measured RPO/RTO and restore evidence.
3. Incident-response tabletop, alert delivery/escalation verification, audit-trace retention and operational monitoring exercise.
4. Separate PHI production gate: managed KMS/secrets hierarchy, key rotation/recovery drill, encrypted database/object/backup migration and independent review. No live PHI is authorized by the current CI results.

No High/Medium automated findings were observed in the cited run, but the missing authenticated and target-environment evidence prevents TRL-5 security acceptance.
