# Stage 12 — Auditable Technical Report (CellForge)

**Report status:** updated evidence-linked technical report; independent clinical validation remains out of scope  
**Evidence head reviewed:** `045549962acaf46a43558a7a3d69d9f56f4158d4`  
**CI evidence:** Push run [50052474164](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50052474164), PR run [50052492751](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50052492751)

## 1. Executive outcome

The reporting inputs are partly present in repository docs and CI artifacts. Lint, unit tests, TRL harness, real-cohort research pipeline, reproducibility checks, and data leakage/provenance audit have passed on the reviewed commit. Docker API image build and in-container model loading/inference passed; full staging Compose smoke test (PostgreSQL, Redis, MinIO, API, worker) was still running when this report was prepared.

This report therefore records **reporting completeness as partial**. Do not mark Stage 12 or the entire product TRL-5 as independently certified solely from green CI checks.

## 2. Test results

| Test suite | Push run | PR run | Evidence interpretation |
|---|---|---|---|
| Lint | PASS | PASS | Ruff completed successfully |
| Unit tests | PASS | PASS | Test command completed successfully |
| TRL-5 validation harness | PASS | PASS | Prespecified software-evidence criteria in harness passed; this is not clinical TRL certification |
| Research-only real cohort external validation | PASS | PASS | Pipeline and two-pass source download/hash/schema/count reproducibility succeeded |
| Data leakage and provenance audit | PASS | PASS | Patient-level leakage audit and adversarial integrity tests passed |
| Docker API image build | PASS (step) | PASS (step) | Image build completed |
| Docker model load + inference | PASS (step) | PASS (step) | In-container smoke inference completed |
| Full staging Compose | IN PROGRESS | IN PROGRESS | Not yet a final pass at report time |

## 3. Model and dataset evidence

### Research-only PBMC baseline

- Primary cohort: GSE267097; analysis set **n=51** (37 responders, 14 non-responders) after six source-notebook quality exclusions and one complete-case removal.
- External cohort: Haradhvala / GSE197268 assembled PBMC baseline set; **n=20** (10 responders, 10 non-responders).
- Frequency-only baseline: nested patient-grouped primary CV ROC-AUC **0.5058**; external ROC-AUC **0.34**, bootstrap 95% CI **0.10–0.61**.
- Frequency + TNF/NF-κB CD16-monocyte pathway baseline: primary nested CV ROC-AUC **0.7239**; external ROC-AUC **0.73**, bootstrap 95% CI **0.48–0.94**; balanced accuracy at 0.5 **0.55**; Brier score **0.3665**.
- These results are exploratory and based on a small external cohort.

### Compatibility / scope boundary

PBMC immune-cell abundance and pathway-score features are not the CellForge v2 HLA/tumor-antigen feature schema. This evaluation **does not validate v2**, nor CRS, ICANS, or ICAHT outputs, and is not for clinical use or treatment decisions. Direct v2 validation needs compatible independent patient-level HLA and antigen data with relevant product/treatment metadata and reconciled outcomes.

### Provenance and rights

The source hashes, byte sizes, URLs, accessions, path mappings and citation DOI are listed in `data/real/manifest_stage11.json`. The current manifest hashes were originally recorded from CI run 50051622246; the current-head run's reproducibility job passed, but the manifest snapshot should be regenerated from that run's artifact to synchronize its evidence-run pointer. No explicit redistribution license was identified for the AmitLab author-derived CSVs; raw data are not committed and redistribution remains blocked pending rights review. Canonical cross-study patient identity reconciliation is **not verified**.

## 4. Subgroup performance

The current TRL evidence artifact (run 50052474164, artifact `trl5-evidence`, generated 2026-12-17T12:31:02Z) was downloaded and inspected. Its complete CAR-type subgroup metrics are included below. These subgroup numbers are from synthetic seed-separated simulator partitions, not biological cohort strata.

Subgroup reporting for CRS, ICANS and ICAHT is not established by the PBMC response dataset and must not be inferred. No adequate independent clinical sets for these toxicity endpoints are demonstrated here.

## 5. Limitations

1. Small external sample size (n=20), with wide uncertainty.
2. Canonical cross-study patient identity reconciliation remains unverified; zero exact ID collisions alone does not establish cohort independence.
3. PBMC baseline feature space differs from CellForge v2 HLA/antigen feature space.
4. No direct independent v2 model validation evidence in this report.
5. No demonstrated independent clinical validation for CRS, ICANS or ICAHT.
6. Research data redistribution rights require review.
7. Full staging Compose test had not completed at the time this report was drafted.
8. The TRL harness passing is a CI criterion result, not a substitute for independent relevant-environment user demonstration, external security/pentest evidence, or formal TRL adjudication.

## 6. Error and correction log

| Item | Finding | Correction / disposition | Retest evidence |
|---|---|---|---|
| Source download reproducibility | Path/schema/count/hash consistency needed current-head verification after standardized workspace-path refactor | CI repeats source downloads and validates fingerprints, schemas and cohort counts | Current-head real-cohort job PASS on Push and PR |
| Data leakage/integrity | Leakage prevention and adversarial integrity needed regression coverage | CI executes patient-level leakage audit and adversarial tests | Current-head audit job PASS on Push and PR |
| Docker deployment smoke test | Full service-stack validation still pending at report time | No repair justified without a failure; await full Compose result | Docker image build and model load/inference PASS; Compose IN PROGRESS |
| Clinical/schema mismatch | Real PBMC data are not directly compatible with v2 HLA/antigen inputs | Documented as a hard scope boundary; PBMC data are prohibited as direct v2 training/validation evidence | Compatibility regression tests + current CI checks PASS |
| Redistribution permissions | Clear license for author-derived CSVs not found | Raw files excluded from repository; redistribution blocked pending rights review | Manifest/docs review; rights review remains OPEN |

## 7. TRL criteria status and open evidence

CI harness result: PASS on the reviewed head. Evidence gaps that remain outside what this harness alone establishes:

- independent multicenter, assay-compatible v2 validation;
- independent clinical datasets and endpoint validation for CRS, ICANS, ICAHT;
- relevant-environment demonstration with real research users and recorded feedback;
- independent operational recovery evidence and third-party penetration test;
- PHI application-layer encryption and verifiable key management evidence;
- complete subgroup tables and consolidated current-head evidence artifact linked into this report;
- full staging Compose smoke-test completion.

## 8. Stage 12 acceptance checklist

- [x] Test results and CI run links recorded
- [x] Model/data results and provenance summarized
- [x] Limitations and non-claims stated
- [x] Current-head subgroup diagnostics copied from artifact into a stable table
- [ ] Error/correction log reconciled with all current-head CI and security results
- [x] Current-head TRL, real-cohort and data-integrity artifacts inspected and their SHA-256 archive digests recorded; [Docker Compose result pending CI completion]
- [ ] Independent reviewer sign-off

**Conclusion:** The report is now populated with inspected current-head subgroup tables, real-cohort metrics, integrity scope, and artifact identifiers/digests. Report content was rechecked after update. Stage 12 is not yet audit-final because Docker Compose remains in progress and independent reviewer sign-off is outstanding.


### Subgroup diagnostics extracted from the TRL evidence artifact

**Same-distribution synthetic evaluation cohort** (n=1,000; prevalence 0.540; AUC 0.6971; ECE 0.0333; Brier 0.2196; balanced accuracy 0.6521):

| CAR type | n | Responders | Non-responders | Subgroup ROC-AUC |
|---|---:|---:|---:|---:|
| CARv1 | 219 | 103 | 116 | 0.6849 |
| CARv2 | 310 | 169 | 141 | 0.7036 |
| CARv3 | 471 | 268 | 203 | 0.6881 |

**Shifted-site synthetic evaluation cohort** (n=1,000; prevalence 0.423; AUC 0.6479; ECE 0.0297; Brier 0.2277; balanced accuracy 0.5941):

| CAR type | n | Responders | Non-responders | Subgroup ROC-AUC |
|---|---:|---:|---:|---:|
| CARv1 | 387 | 143 | 244 | 0.6456 |
| CARv2 | 411 | 178 | 233 | 0.6135 |
| CARv3 | 202 | 102 | 100 | 0.6741 |

Subgroup metrics are generated by the simulator; despite disjoint synthetic IDs and seeds, the artifact explicitly does **not** establish biological independence. The lowest CAR subgroup AUC was 0.6849 (same distribution) and 0.6135 (shifted-site).

### Real-cohort endpoint metrics (research-only PBMC baseline; not v2 validation)

| Feature set | Primary patient-grouped nested CV AUC | External n | External ROC-AUC (95% bootstrap CI) | Balanced accuracy | Sensitivity | Specificity | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cell frequencies only (15 features) | 0.5058 | 20 | 0.34 (0.10–0.61) | 0.50 | 0.90 | 0.10 | 0.4613 |
| Cell frequencies + TNF/NF-κB pathway (16 features) | 0.7239 | 20 | 0.73 (0.48–0.94) | 0.55 | 0.90 | 0.20 | 0.3665 |

External cohort class counts are 10 responders and 10 non-responders. Frequency-only confusion matrix TN=1, FP=9, FN=1, TP=9; pathway-augmented TN=2, FP=8, FN=1, TP=9. This sample is small and interval estimates are wide.

### Artifact synchronization / audit provenance

- TRL evidence artifact ID: `17117030666`; archive SHA-256: `cc8fb8890adba1a0ef302505d98e952edd8de471daae0b8469d005be86e3fcd6`.
- Real cohort evidence artifact ID: `17115883857`; archive SHA-256: `092df3aa72f119a5e784d28330164bb07c606919c0d2cfb292f4df024ad13e5a`.
- Data integrity evidence artifact ID: `17114114894`; archive SHA-256: `0d7b4a6bda885322c6c4e3c56f80fbb561fc8134aa5dcb7eb358d1cab8b4aca0`.
- Artifact files were downloaded and inspected. The subgroup tables above are transcribed from the JSON payload in the TRL evidence ZIP; real cohort metrics and integrity scope were cross-checked against their respective report JSON/Markdown payloads.
- The full staging Compose check remains in progress in both Push and PR CI at the last status poll. Its final outcome and resulting model-version/report artifact are not yet available; no defect has been fabricated or patched without a failing trace.
