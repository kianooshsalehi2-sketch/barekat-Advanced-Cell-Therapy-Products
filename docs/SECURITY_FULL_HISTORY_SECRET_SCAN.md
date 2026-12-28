# CellForge full-history secret scan triage

**Assessment date:** 2026-12-18  
**Branch:** `security/stage-9-hardening`  
**Scan run:** [Security workflow run 50289741008](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50289741008)  
**Scanned history:** 1,731 commits across fetched refs  
**Scanner:** Gitleaks v8.30.1  
**Initial result:** 21 `generic-api-key` detections  
**Triage result:** **21/21 individually classified as non-credential false positives**  
**Evidence artifact:** `cellforge-full-history-gitleaks`, artifact ID `17224301077`

## Finding inventory and disposition

| Repository path | Findings | Reviewed classification |
|---|---:|---|
| `data/real/candidate_studies.json` | 12 | Research/publication/catalogue accession labels (including study identifiers and public repository record identifiers); not credentials |
| `docs/P0_02_IMMUNOCAR_ATLAS_SCREENING.md` | 1 | SHA-256 content fingerprint recorded as data-integrity evidence |
| `tests/test_security_controls.py` | 2 | Deterministic base64-encoded test key used only in unit-test settings; not a deployed key |
| `scripts/security_dast_retest.py` | 2 | Deliberately invalid test login values for negative authentication probes |
| `tests/test_integration.py` | 2 | Fixed test-account password used by isolated integration tests |
| `scripts/download_moffitt_assay_cohorts.py` | 1 | Clinical phenotype/column mapping label for severe neurotoxicity, not a credential |
| `tests/test_model_governance.py` | 1 | Research cohort accession alias, not a credential |
| **Total** | **21** | **No live credential identified in the matched lines** |

The Gitleaks SARIF report redacts match snippets. Each location was re-opened at its exact introducing commit and checked in source context. The accession strings are metadata identifiers; the 64-hex string is explicitly used as a SHA-256 fingerprint; the test key is a deterministic non-production fixture; and the password-like strings are in negative-authentication or local integration tests. None was configured as an application, cloud, storage, database, or KMS credential.

## Exception policy

The `.gitleaks.toml` allowlist now contains **16 exact, start-to-end anchored regex exceptions** for the reviewed values only. It adds no path exclusions and no new commit-wide exclusions. The repository's default Gitleaks detectors remain enabled, and all other history and refs continue to be scanned.

## Follow-up full-history scan

The pull-request Security run [50297551446](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50297551446) scanned 1,779 commits. Its incremental scan found no leaks; the full-history scan reported two additional occurrences of the same deterministic test-only key fixture in `tests/test_security_controls.py` (introducing commits `099be3d97abbc28e58b5af0d0a7a7b09775beaf9` and `f0bbc5af8b29e244cdb7da9c5fcf1877cda6fbd8`). The fixture decodes to the fixed byte string `01234567890123456789012345678901` and is used only in settings-validation tests that assert production mode rejects static PHI encryption keys. It is not a deployed or operational key.

The existing exact exception covered the unpadded base64 representation but not the padded representation found in these two historical test lines. The regex is now anchored to the same exact fixture with an optional single base64 padding character: `^MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=?# CellForge full-history secret scan triage

**Assessment date:** 2026-12-18  
**Branch:** `security/stage-9-hardening`  
**Scan run:** [Security workflow run 50289741008](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50289741008)  
**Scanned history:** 1,731 commits across fetched refs  
**Scanner:** Gitleaks v8.30.1  
**Initial result:** 21 `generic-api-key` detections  
**Triage result:** **21/21 individually classified as non-credential false positives**  
**Evidence artifact:** `cellforge-full-history-gitleaks`, artifact ID `17224301077`

## Finding inventory and disposition

| Repository path | Findings | Reviewed classification |
|---|---:|---|
| `data/real/candidate_studies.json` | 12 | Research/publication/catalogue accession labels (including study identifiers and public repository record identifiers); not credentials |
| `docs/P0_02_IMMUNOCAR_ATLAS_SCREENING.md` | 1 | SHA-256 content fingerprint recorded as data-integrity evidence |
| `tests/test_security_controls.py` | 2 | Deterministic base64-encoded test key used only in unit-test settings; not a deployed key |
| `scripts/security_dast_retest.py` | 2 | Deliberately invalid test login values for negative authentication probes |
| `tests/test_integration.py` | 2 | Fixed test-account password used by isolated integration tests |
| `scripts/download_moffitt_assay_cohorts.py` | 1 | Clinical phenotype/column mapping label for severe neurotoxicity, not a credential |
| `tests/test_model_governance.py` | 1 | Research cohort accession alias, not a credential |
| **Total** | **21** | **No live credential identified in the matched lines** |

The Gitleaks SARIF report redacts match snippets. Each location was re-opened at its exact introducing commit and checked in source context. The accession strings are metadata identifiers; the 64-hex string is explicitly used as a SHA-256 fingerprint; the test key is a deterministic non-production fixture; and the password-like strings are in negative-authentication or local integration tests. None was configured as an application, cloud, storage, database, or KMS credential.

## Exception policy

The `.gitleaks.toml` allowlist now contains **16 exact, start-to-end anchored regex exceptions** for the reviewed values only. It adds no path exclusions and no new commit-wide exclusions. . No path, directory, or commit-wide exception was added. This follow-up finding remains open until a fresh 1,779-commit full-history scan passes.

A regression test asserts that exceptions remain exact-match-scoped and that no path or stopword allowlist is introduced for these findings.

## Exit criteria

This particular 21-finding set may be closed only after the updated full-history run succeeds with the exact-match exceptions, the secret-scan artifact is uploaded, and the rest of the security workflow completes. A later new match must be triaged independently; this disposition does not whitelist new values or future findings.

A successful incremental scan of the latest commit is not a substitute for the full-history scan. Internal application-layer tests passing does not close independent external security assessment.
