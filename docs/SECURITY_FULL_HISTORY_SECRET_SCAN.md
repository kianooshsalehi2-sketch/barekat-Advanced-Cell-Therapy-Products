# CellForge full-history secret scan triage

**Assessment date:** 2026-12-18  
**Branch:** `security/stage-9-hardening`  
**Scan run:** [Security workflow run 50289741008](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50289741008)  
**Scanned history:** 1,731 commits across fetched refs  
**Scanner:** Gitleaks v8.30.1  
**Result:** **FAIL — 21 findings require triage**  
**Evidence artifact:** `cellforge-full-history-gitleaks`, artifact ID `17224301077`

## Finding inventory

All 21 SARIF results use the generic `generic-api-key` detector. The report's match snippets are redacted; no credential values are copied into this document.

| Repository path | Findings |
|---|---:|
| `data/real/candidate_studies.json` | 12 |
| `tests/test_security_controls.py` | 2 |
| `scripts/security_dast_retest.py` | 2 |
| `tests/test_integration.py` | 2 |
| `docs/P0_02_IMMUNOCAR_ATLAS_SCREENING.md` | 1 |
| `scripts/download_moffitt_assay_cohorts.py` | 1 |
| `tests/test_model_governance.py` | 1 |
| **Total** | **21** |

A generic detector can flag test fixtures, placeholder values, accessions, and other high-entropy strings as well as credentials. Therefore, a finding is not automatically proof that an active credential was exposed. Equally, a generic detector result must not be dismissed without checking the commit and source context that introduced it.

## Existing allowlist context

The repository already has a narrow commit-based allowlist documenting historical non-production test values and deterministic encryption test keys. The 21 findings above remain outside the effective allowlist and the full-history job correctly fails. No broad path exclusion or blanket rule suppression is authorized by this report.

## Triage procedure

For each result, record only the rule ID, commit SHA, path, line, classification, owner, and remediation evidence. Never copy a matched secret into logs, issues, reports, or chat.

1. Locate the introducing commit and inspect the redacted match context.
2. Classify as **confirmed credential**, **test-only fixture**, **documented placeholder**, **public identifier/accession**, or **unresolved**.
3. For a confirmed credential, ask the credential owner to revoke/rotate it and confirm the replacement is stored outside Git. Treat it as compromised until the owner verifies revocation.
4. For a proven false positive, add only a narrow, evidence-backed exception for the exact commit or exact match. Keep the default detector and all other history scanned.
5. For any historical secret removal requiring Git history rewrite, obtain explicit repository-owner approval first; this is a destructive, coordination-sensitive operation.

## Exit criteria

This finding set closes only when all 21 results are individually classified, all confirmed credentials have verified rotation/revocation, any false-positive exceptions are narrowly documented and tested, and a fresh full-history scan has no unresolved findings.

A successful incremental scan of the latest commit is not a substitute for the full-history scan. Internal application-layer tests passing does not close this secret-history finding.
