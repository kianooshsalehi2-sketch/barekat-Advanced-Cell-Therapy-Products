#!/usr/bin/env python3
"""Build a SHA-pinned release evidence index from actual GitHub Actions artifacts."""
from __future__ import annotations
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

API = "https://api.github.com"
REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GH_TOKEN"]
TARGET_SHA = os.environ["TARGET_SHA"]
OUT = Path("release-evidence")
WAIT_SECONDS = int(os.environ.get("EVIDENCE_WAIT_SECONDS", "1500"))

def request_bytes(url):
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "cellforge-release-evidence-index",
    })
    with urllib.request.urlopen(req, timeout=90) as response:
        return response.read()

def get_json(url):
    return json.loads(request_bytes(url))

def download_artifact_archive(archive_api_url):
    """Fetch artifact ZIP through an authenticated API redirect without leaking the token."""
    request = urllib.request.Request(archive_api_url, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "cellforge-release-evidence-index",
    })

    class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            # Handle the redirect manually so the bearer token never leaves api.github.com.
            return None

    opener = urllib.request.build_opener(NoRedirectHandler())
    try:
        with opener.open(request, timeout=90) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code not in {301, 302, 303, 307, 308}:
            raise
        signed_url = exc.headers.get("Location")
        if not signed_url:
            raise RuntimeError(
                f"Artifact API returned HTTP {exc.code} without a signed Location URL"
            ) from exc

    parsed = urllib.parse.urlsplit(signed_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RuntimeError("Artifact API returned a non-HTTPS redirect URL")

    # Signed object-storage URL already carries scoped authorization; never send GH_TOKEN.
    storage_request = urllib.request.Request(
        signed_url,
        headers={
            "User-Agent": "cellforge-release-evidence-index",
            "Accept": "application/zip",
        },
    )
    with urllib.request.urlopen(storage_request, timeout=120) as response:
        return response.read()



def latest_runs():
    payload = get_json(f"{API}/repos/{REPO}/actions/runs?head_sha={TARGET_SHA}&per_page=100")
    result = {}
    for run in payload.get("workflow_runs", []):
        if run.get("head_sha") != TARGET_SHA:
            continue
        key = (run.get("name"), run.get("event"))
        if key[0] not in {"CI", "Security"} or key[1] not in {"push", "pull_request"}:
            continue
        old = result.get(key)
        if old is None or run.get("created_at", "") > old.get("created_at", ""):
            result[key] = run
    return result

def wait_for_runs():
    required = {("CI", "push"), ("CI", "pull_request"), ("Security", "push"), ("Security", "pull_request")}
    deadline = time.monotonic() + WAIT_SECONDS
    latest = {}
    while time.monotonic() < deadline:
        latest = latest_runs()
        if required.issubset(latest):
            failed = [(key, run) for key, run in latest.items()
                      if key in required and run.get("status") == "completed"
                      and run.get("conclusion") != "success"]
            if failed:
                desc = "; ".join(f"{key[0]}/{key[1]} run {run['id']}={run.get('conclusion')}" for key, run in failed)
                raise RuntimeError("Latest SHA-specific run failed: " + desc)
            if all(latest[key].get("status") == "completed" and latest[key].get("conclusion") == "success" for key in required):
                return latest
        time.sleep(15)
    state = {f"{k[0]}:{k[1]}": {"id": v.get("id"), "status": v.get("status"), "conclusion": v.get("conclusion")} for k, v in latest.items()}
    raise TimeoutError(f"Timed out waiting for four successful runs: {state}")

def archive_for(run_id, name):
    payload = get_json(f"{API}/repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")
    matches = [a for a in payload.get("artifacts", []) if a.get("name") == name and not a.get("expired")]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one unexpired artifact {name} in run {run_id}; found {len(matches)}")
    a = matches[0]
    data = download_artifact_archive(a["archive_download_url"])
    info = {
        "artifact_id": a["id"], "name": name, "run_id": run_id,
        "size_bytes": len(data), "archive_sha256": hashlib.sha256(data).hexdigest(),
        "url": f"https://github.com/{REPO}/actions/runs/{run_id}/artifacts/{a['id']}",
    }
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    return info, files

def find_json(files, basename):
    found = [data for name, data in files.items() if Path(name).name == basename]
    if len(found) != 1:
        raise RuntimeError(f"Expected exactly one {basename}, found {len(found)}")
    return json.loads(found[0])

def main():
    runs = wait_for_runs()
    ci_push = runs[("CI", "push")]
    sec_push = runs[("Security", "push")]
    run_records = {}
    for (name, event), run in sorted(runs.items()):
        run_records[f"{name.lower()}_{event}"] = {
            "run_id": run["id"], "event": event, "workflow": name,
            "status": run["status"], "conclusion": run["conclusion"],
            "head_sha": run["head_sha"], "url": run["html_url"],
            "created_at": run["created_at"],
            "pull_request_numbers": [x.get("number") for x in run.get("pull_requests", [])],
        }
    specs = {
        "pip_audit": (sec_push["id"], "cellforge-dependency-audit"),
        "bandit": (sec_push["id"], "cellforge-bandit-report"),
        "gitleaks": (sec_push["id"], "gitleaks-results.sarif"),
        "internal_pentest": (sec_push["id"], "cellforge-internal-pentest-evidence"),
        "data_integrity": (ci_push["id"], "data-integrity-evidence"),
        "staging_compose_recovery": (ci_push["id"], "cellforge-staging-compose-recovery-evidence"),
        "trivy": (ci_push["id"], "cellforge-trivy-security-evidence"),
        "model_release": (ci_push["id"], "cellforge-v2-model-release-evidence"),
        "trl5_supporting": (ci_push["id"], "trl5-evidence"),
        "real_cohort": (ci_push["id"], "real-cohort-evidence"),
        "gse325315": (ci_push["id"], "gse325315-cfrna-research-evidence"),
        "gse248835": (ci_push["id"], "gse248835-tumor-intake-evidence"),
    }
    artifacts, file_sets = {}, {}
    for key, (run_id, name) in specs.items():
        info, files = archive_for(run_id, name)
        artifacts[key] = info
        if key in {"model_release", "data_integrity"}:
            file_sets[key] = files

    model_files = file_sets["model_release"]
    model_names = [n for n in model_files if Path(n).name == "response_predictor_v2.pkl"]
    if len(model_names) != 1:
        raise RuntimeError("Model artifact must contain exactly one response_predictor_v2.pkl")
    model_name = model_names[0]
    model_sha = hashlib.sha256(model_files[model_name]).hexdigest()
    report = find_json(model_files, "training_validation_report_v2.json")
    registry = find_json(model_files, "registry.json")
    data_manifest = find_json(model_files, "dataset_manifest_v2.json")
    v2 = [v for v in registry.get("versions", []) if v.get("version") == "v2"]
    if len(v2) != 1:
        raise RuntimeError("Model registry must contain exactly one v2 entry")
    expected = report.get("artifact_sha256")
    registry_hash = v2[0].get("artifact_sha256")
    if model_sha != expected or model_sha != registry_hash:
        raise RuntimeError(f"Model checksum mismatch: actual={model_sha}, report={expected}, registry={registry_hash}")
    if report.get("dataset_sha256") != data_manifest.get("dataset_sha256"):
        raise RuntimeError("Model report and dataset manifest SHA-256 do not match")

    audit = find_json(file_sets["data_integrity"], "data_integrity_audit.json")
    if audit.get("status") != "PASS":
        raise RuntimeError("Data-integrity evidence did not record PASS")

    index = {
        "schema_version": "1.0", "repository": REPO,
        "branch": "security/stage-9-hardening", "commit_sha": TARGET_SHA,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "workflow_runs": run_records, "artifacts": artifacts,
        "model": {
            "filename": Path(model_name).name, "sha256": model_sha,
            "training_report_sha256": expected, "registry_sha256": registry_hash,
            "dataset_sha256": report.get("dataset_sha256"),
            "research_only": report.get("research_only"),
            "clinical_use_allowed": report.get("clinical_use_allowed"),
            "production_eligible": report.get("production_eligible"),
        },
        "data_integrity": {
            "status": audit.get("status"),
            "rows": audit.get("data_audit", {}).get("rows"),
            "unique_patients": audit.get("data_audit", {}).get("unique_patients"),
            "train_test_patient_overlap": audit.get("split_audit", {}).get("train_test_patient_overlap"),
            "cross_study_identity_limit": audit.get("independence_limits", {}).get("pbmc_cross_study_canonical_patient_identity_reconciliation"),
        },
        "limits": [
            "The internal penetration artifact is an automated in-repository suite, not a third-party independent pentest.",
            "TRL-5 supporting software verification on synthetic data is not clinical/biological validation.",
            "Production KMS/HSM integration and target-environment performance remain separate gates.",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    (OUT / "model-checksum.txt").write_text(f"{model_sha}  {Path(model_name).name}\n", encoding="utf-8")
    lines = [
        "# Consolidated Release Evidence Index", "",
        f"Repository: {REPO}", "Branch: security/stage-9-hardening",
        f"Commit SHA: {TARGET_SHA}", f"Generated UTC: {index['generated_at_utc']}", "",
        "## Four SHA-specific workflow runs", "",
        "| Workflow | Event | Run ID | Result |", "|---|---|---:|---|",
    ]
    for record in run_records.values():
        lines.append(f"| {record['workflow']} | {record['event']} | [{record['run_id']}]({record['url']}) | {record['conclusion']} |")
    lines += ["", "## Artifact inventory", "", "| Evidence | Run ID | Artifact ID | Size | Archive SHA-256 | Link |",
              "|---|---:|---:|---:|---|---|"]
    for key, a in artifacts.items():
        lines.append(f"| {key} | {a['run_id']} | {a['artifact_id']} | {a['size_bytes']} | {a['archive_sha256']} | [artifact]({a['url']}) |")
    lines += ["", "## Verified model binary", "",
              f"File: {Path(model_name).name}", f"SHA-256: {model_sha}",
              f"Training report hash: {expected}", f"Registry hash: {registry_hash}",
              f"Dataset hash: {report.get('dataset_sha256')}",
              f"research_only={report.get('research_only')}; clinical_use_allowed={report.get('clinical_use_allowed')}; production_eligible={report.get('production_eligible')}",
              "", "## Data-integrity audit", "",
              f"Status: {audit.get('status')}",
              f"Rows: {audit.get('data_audit', {}).get('rows')}",
              f"Unique patients: {audit.get('data_audit', {}).get('unique_patients')}",
              f"Train/test patient overlap: {audit.get('split_audit', {}).get('train_test_patient_overlap')}",
              "", "## Scope limits", ""] + [f"- {note}" for note in index["limits"]]
    (OUT / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Release evidence index generated for {TARGET_SHA}")
    print(f"Verified model SHA-256: {model_sha}")
    print(f"Indexed {len(run_records)} runs and {len(artifacts)} artifacts")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Release evidence index FAILED: {exc}", file=sys.stderr)
        raise
