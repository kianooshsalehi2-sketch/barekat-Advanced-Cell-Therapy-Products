#!/usr/bin/env python3
"""Run supporting software verification; exit 1 if a pre-specified criterion fails."""

import argparse
import json
import sys

from barekat_cell_therapy.validation.runner import run_all


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="docs/validation")
    args = ap.parse_args()
    report = run_all(args.out_dir)
    for c in report["evaluation"]["criteria"]:
        status = "PASS" if c["pass"] else "FAIL"
        print(
            f"{status}  [{c['scope']}] {c['id']} {c['description']}: "
            f"{c['measured']} (need {c['rule']})"
        )
    # Emit subgroup-level evidence in CI logs so a failing aggregate criterion is
    # diagnosable without downloading the artifact.
    for cohort_name, cohort in report["model"]["cohorts"].items():
        print(f"\nDIAGNOSTICS [{cohort_name}] n={cohort['n']} prevalence={cohort['prevalence']}")
        for car_type, auc in sorted(cohort["subgroup_auc"].items()):
            counts = cohort["subgroup_counts"][car_type]
            print(
                f"  CAR subgroup {car_type}: ROC-AUC={auc} "
                f"n={counts['n']} responders={counts['responders']} "
                f"non_responders={counts['non_responders']}"
            )
        print(f"  calibration ECE={cohort['ece']} Brier-minus-baseline={cohort['brier_minus_baseline']}")

    if "concurrent_http_status_counts" in report["system"]:
        print(
            "Concurrent HTTP status counts:",
            json.dumps(report["system"]["concurrent_http_status_counts"], sort_keys=True),
        )

    ok = report["evaluation"]["all_passed"]
    assessment = report["maturity_assessment"]
    print("\nSupporting software verification criteria:", "ALL MET" if ok else "NOT MET")
    print("Overall software TRL-5 status:", assessment["overall_software_trl5_status"])
    print("Predictive validity status:", assessment["predictive_validity_status"])
    print("External evidence gates remain open; see TRL5_REPORT.md and docs/TRL5_EXECUTION_MASTER_PLAN.md.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
