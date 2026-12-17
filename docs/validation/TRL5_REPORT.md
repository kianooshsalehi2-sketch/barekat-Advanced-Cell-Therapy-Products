# TRL-5 Validation Evidence - v0.3.0

Generated: 2026-12-17T04:55:35+00:00  
**Verdict: ALL CRITERIA MET**

> Scope: in-silico validation of an integrated decision-support system in a simulated operational environment, on *synthetic* cohorts. This is evidence against the repository's software-system TRL-5 criteria; it is **not clinical validation**. See docs/TRL.md for limitations.

| Scope | ID | Criterion | Rule | Measured | Result |
|---|---|---|---|---|---|
| same_distribution | M1 | ROC-AUC on independent cohort (absolute floor) | >= 0.6 | 0.6951 | PASS |
| same_distribution | M2 | AUC / oracle AUC (ceiling set by outcome noise) | >= 0.9 | 0.9897 | PASS |
| same_distribution | M3 | Expected calibration error | <= 0.1 | 0.0097 | PASS |
| same_distribution | M4 | Brier score minus prevalence baseline | <= 0.0 | -0.0279 | PASS |
| same_distribution | M5 | Balanced accuracy at 0.5 cut-off | >= 0.55 | 0.6415 | PASS |
| same_distribution | M6 | Worst CAR-type subgroup AUC | >= 0.58 | 0.6809 | PASS |
| shifted_site | M1 | ROC-AUC on independent cohort (absolute floor) | >= 0.6 | 0.6423 | PASS |
| shifted_site | M2 | AUC / oracle AUC (ceiling set by outcome noise) | >= 0.9 | 0.9795 | PASS |
| shifted_site | M3 | Expected calibration error | <= 0.1 | 0.0318 | PASS |
| shifted_site | M4 | Brier score minus prevalence baseline | <= 0.0 | -0.0145 | PASS |
| shifted_site | M5 | Balanced accuracy at 0.5 cut-off | >= 0.55 | 0.5892 | PASS |
| shifted_site | M6 | Worst CAR-type subgroup AUC | >= 0.58 | 0.6065 | PASS |
| robustness | R1 | AUC drop under 10% multiplicative input noise | <= 0.05 | 0.0036 | PASS |
| robustness | R2 | AUC drop with 20% antigen values missing | <= 0.08 | 0.0207 | PASS |
| robustness | R3 | Invalid (non-finite / out-of-range) predictions | <= 0.0 | 0.0 | PASS |
| robustness | R4 | Prediction mismatches between two seeded trainings | <= 0.0 | 0.0 | PASS |
| system | S1 | End-to-end plan success rate | >= 1.0 | 1.0 | PASS |
| system | S2 | p95 latency of /therapy/plan (seconds) | <= 2.0 | 0.0378 | PASS |
| system | S3 | Audit events per plan (design+simulation+protocol) | >= 3.0 | 3.0 | PASS |
| system | S4 | RBAC matrix checks passed (fraction) | >= 1.0 | 1.0 | PASS |
| system | S5 | Plans served by trained model (fraction) | >= 1.0 | 1.0 | PASS |
| system | S6 | Concurrent-request success rate | >= 1.0 | 1.0 | PASS |

## Key results

On the shifted-site synthetic cohort (n=1,000), the weakest subgroup was CARv2 with AUC 0.6065, above the pre-specified 0.58 threshold. Overall shifted-site AUC was 0.6423, with 0.9795 AUC/oracle, 0.0318 ECE, and 0.5892 balanced accuracy.

The integrated-system checks used 30 therapy plans: 100% end-to-end success, 37.8 ms p95 latency, three audit events per plan, full RBAC pass rate, 100% trained-model serving, and 100% concurrent-request success.

The complete machine-readable measurements and criterion results are in trl5_report.json. All cohorts remain synthetic; these results do not establish clinical validity, biological efficacy, or TRL 6.
