"""Run synthetic supporting software verification and render evidence reports."""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404 - isolated validation harness invokes a fixed Python module only.
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from barekat_cell_therapy import __version__
from barekat_cell_therapy.validation.criteria import (
    MODEL_CRITERIA,
    ROBUSTNESS_CRITERIA,
    SYSTEM_CRITERIA,
)
from barekat_cell_therapy.validation.model_validation import run_model_validation


def run_system_check(model_dir: str, workdir: str) -> dict:
    env = {
        **os.environ,
        "APP_ENV": "development",
        "DATABASE_URL": f"sqlite:///{Path(workdir).as_posix()}/trl5.db",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": f"{Path(workdir).as_posix()}/uploads",
        "MODEL_PATH": model_dir,
        "AUTH_REQUIRED": "true",
        # Only the isolated development harness enables self-registration to
        # verify that a requested admin role is downgraded to viewer.
        "REGISTRATION_ENABLED": "true",
        "AUDIT_LOG_ENABLED": "true",
        "METRICS_ENABLED": "true",
        "LOG_LEVEL": "WARNING",
    }
    proc = subprocess.run(  # nosec B603 - fixed argv, no shell, no request-derived arguments.
        [sys.executable, "-m", "barekat_cell_therapy.validation.system_check"],
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"system check failed:\n{proc.stderr[-3000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _rows(criteria, values: dict[str, float], scope: str) -> list[dict]:
    return [
        {
            "scope": scope,
            "id": c.id,
            "description": c.description,
            "rule": f"{c.op} {c.threshold}",
            "measured": round(float(values[c.id]), 4),
            "pass": bool(c.check(values[c.id])),
        }
        for c in criteria
    ]


def evaluate(model: dict, system: dict) -> dict:
    rows: list[dict] = []
    for name, m in model["cohorts"].items():
        vals = {
            "M1": m["auc"],
            "M2": m["auc_over_oracle"],
            "M3": m["ece"],
            "M4": m["brier_minus_baseline"],
            "M5": m["balanced_accuracy"],
            "M6": m["worst_subgroup_auc"],
        }
        rows += _rows(MODEL_CRITERIA, vals, name)
    r = model["robustness"]
    rows += _rows(
        ROBUSTNESS_CRITERIA,
        {
            "R1": r["noise_auc_drop"],
            "R2": r["missing_auc_drop"],
            "R3": r["invalid_predictions"],
            "R4": r["prediction_mismatches"],
        },
        "robustness",
    )
    rows += _rows(
        SYSTEM_CRITERIA,
        {
            "S1": system["success_rate"],
            "S2": system["latency_p95_s"],
            "S3": system["audit_events_per_plan"],
            "S4": system["rbac_pass_fraction"],
            "S5": system["ml_model_fraction"],
            "S6": system["concurrent_success_rate"],
        },
        "system",
    )
    return {"criteria": rows, "all_passed": all(x["pass"] for x in rows)}


def build_maturity_assessment(evaluation: dict) -> dict:
    """Keep simulated engineering checks separate from the overall TRL-5 claim."""
    return {
        "supporting_software_verification": "PASS" if evaluation["all_passed"] else "FAIL",
        "overall_software_trl5_status": "NOT_VERIFIED",
        "overall_software_trl5_open_gates": [
            "Demonstration with real research users in a relevant CAR-T research environment.",
            "Evidence from the intended long-lived deployment environment, not only ephemeral CI.",
            "Independent third-party security assessment and retest evidence.",
            "Target-environment key custody, backup/restore and operational recovery evidence.",
        ],
        "predictive_validity_status": "NOT_ESTABLISHED",
        "predictive_validity_open_gates": [
            "No fully compatible, authorized patient-level cohort has been established for legacy v2 inputs.",
            "Independent multicentre validation of the v2 response predictor has not been completed.",
            "Independent endpoint-specific validation for CRS, ICANS and ICAHT remains insufficient.",
        ],
        "scope_note": (
            "Synthetic model metrics and hermetic software checks are supporting engineering evidence only; "
            "they cannot close external TRL gates or establish biological/clinical validity."
        ),
    }


def render_markdown(report: dict) -> str:
    ev = report["evaluation"]
    verdict = "ALL SUPPORTING SOFTWARE CRITERIA MET" if ev["all_passed"] else "SUPPORTING SOFTWARE CRITERIA NOT MET"
    out = [
        f"# CellForge Supporting Software Verification Evidence - v{report['version']}",
        f"\nGenerated: {report['generated_at']}  ",
        f"**Supporting software verification: {verdict}**\n",
        "**Overall software TRL-5 status: NOT VERIFIED.** Passing this automated harness does not close external evidence gates.\n",
        "**Predictive validity: NOT ESTABLISHED.** The synthetic cohorts are not independent biological or clinical validation data.\n",
        "> Scope: in-silico verification of an integrated software workflow in a simulated "
        "operational environment, on *synthetic* cohorts. These measurements are supporting "
        "engineering evidence only; they do NOT determine overall TRL 5 or clinical validity. "
        "See docs/TRL.md for the limits.\n",
        "| Scope | ID | Criterion | Rule | Measured | Result |",
        "|---|---|---|---|---|---|",
    ]
    for c in ev["criteria"]:
        res = "PASS" if c["pass"] else "**FAIL**"
        out.append(
            f"| {c['scope']} | {c['id']} | {c['description']} | {c['rule']} | "
            f"{c['measured']} | {res} |"
        )
    assessment = report["maturity_assessment"]
    out.append("\n## Open external evidence gates\n")
    for gate in assessment["overall_software_trl5_open_gates"]:
        out.append(f"- {gate}")
    out.append("\n## Open predictive-validity gates\n")
    for gate in assessment["predictive_validity_open_gates"]:
        out.append(f"- {gate}")
    raw = {k: report[k] for k in ("model", "system", "maturity_assessment")}
    out.append("\n## Raw measurements and assessment status\n")
    out.append("```json\n" + json.dumps(raw, indent=2, ensure_ascii=False) + "\n```\n")
    return "\n".join(out)


def run_all(out_dir: str = "docs/validation") -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        model_dir = str(Path(tmp) / "models")
        model = run_model_validation(model_dir)
        system = run_system_check(model_dir, tmp)
    report = {
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "system": system,
    }
    report["evaluation"] = evaluate(model, system)
    report["maturity_assessment"] = build_maturity_assessment(report["evaluation"])
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "trl5_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out / "TRL5_REPORT.md").write_text(render_markdown(report), encoding="utf-8")
    return report
