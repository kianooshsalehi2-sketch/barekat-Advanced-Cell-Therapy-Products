from pathlib import Path


def test_dashboard_uses_cellforge_research_brand_and_safety_boundary():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "<title>CellForge — Research Workspace</title>" in html
    assert "CellForge · Research platform" in html
    assert "Research use only." in html
    assert "not a medical device" in html
    assert "do not enter" in html
    assert "barekat Advanced Cell Therapy" not in html


def test_dashboard_exposes_aggregate_research_cohort_workflow():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "/ml/research/cohorts" in html
    assert "/validation" in html
    assert "patient_level" not in html
    assert "prespecified_signature_analysis" in html
    assert "production promotion remains blocked" in html


def test_dashboard_shows_safe_aggregate_cohort_evidence_and_access_restrictions():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "external_validation_patient_count" in html
    assert "external_validation_cohorts" in html
    assert "reported_external_auc" in html
    assert "Source-reported external AUC (not a CellForge result)" in html
    assert "Data access:" in html
    assert "Quality gates and limitations" in html
    assert "Patient-level data: " in html
    assert "Not acquired" in html
    assert "Metadata only" in html
    assert "Data files present" in html
    assert "Registry status:" in html
    assert "item.status || \"not supplied\"" in html
    assert "noopener noreferrer" in html
    assert "aggregate metadata only; no patient records." in html
    assert "innerHTML" not in html


def test_dashboard_displays_patients_specimens_and_repository_records_separately():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert '["patient_count", "Patients"]' in html
    assert '["specimen_count", "Specimens"]' in html
    assert '["repository_sample_count", "Repository sample records (not patients)"]' in html
    assert '["linked_geo_sample_record_count", "Linked GEO records (subset)"]' in html
    assert '["wgs_sample_count", "WGS sample records"]' in html
    assert "Linked GEO series (related subset, not extra patients)" in html
    assert "Related repository accessions (overlap must be reconciled)" in html
    assert "Related dataset access and overlap details" in html


def test_dashboard_labels_published_model_results_separately_from_cellforge_results():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "Author-reported study metric (not a CellForge result)" in html
    assert "item.publication_model_result" in html
    assert "item.publication_date" in html
    assert "item.dataset_url" in html


def test_dashboard_authenticates_and_keeps_bearer_token_in_memory():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'id="loginEmail"' in html
    assert 'id="loginPassword"' in html
    assert 'request("/auth/login"' in html
    assert 'request("/auth/me"' in html
    assert "let accessToken = \"\"" in html
    assert "localStorage" not in html
    assert "sessionStorage" not in html


def test_dashboard_does_not_allow_user_controlled_api_origin():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'const apiBase = () => "/api/v1";' in html
    assert 'id="apiBase"' not in html
    assert 'id="apiToken"' not in html


def test_dashboard_gates_write_actions_by_authenticated_role():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "function updateRoleGates()" in html
    assert 'byId("registerDemo").disabled = !canWrite || !hasProject;' in html
    assert 'byId("runSimulation").disabled = !canWrite || !hasProject;' in html
    assert 'profile.role' in html
    assert 'profile.email' in html


def test_dashboard_exposes_research_model_registry_and_car_design_workflows():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'request("/ml/registry")' in html
    assert 'request("/designs/"' in html
    assert "scFv affinity is not measured/computed" in html


def test_dashboard_exposes_manual_batch_job_submission_and_status():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'request("/simulations/batch"' in html
    assert 'request("/jobs/" + encodeURIComponent(activeJobId) + "?project_id=" + encodeURIComponent(requiredProjectId() || ""))' in html
    assert 'id="refreshJob"' in html
    assert "Refresh status manually" in html


def test_dashboard_role_gates_all_write_actions():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'byId("createDesign").disabled = !canWrite || !hasProject;' in html
    assert 'byId("submitBatch").disabled = !canWrite || !hasProject;' in html


def test_dashboard_exposes_role_restricted_audit_and_user_directory():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert '"/audit/?project_id=" + encodeURIComponent(requiredProjectId())' in html
    assert '"/audit/?limit=50"' in html
    assert 'byId("loadAudit").disabled = !canAudit || (!canAdmin && !hasProject);' in html
    assert 'request("/auth/users")' in html
    assert 'byId("loadAudit").disabled = !canAudit || (!canAdmin && !hasProject);' in html
    assert 'byId("loadUsers").disabled = !canAdmin;' in html
    assert 'currentUser?.role === "admin"' in html


def test_dashboard_requires_a_signed_in_session_for_research_reads():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'byId("loadCohorts").disabled = !canRead;' in html
    assert 'byId("loadValidation").disabled = !canRead;' in html
    assert 'byId("loadRegistry").disabled = !canRead;' in html


def test_dashboard_clears_sensitive_views_when_session_ends():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "function clearPrivateViews()" in html
    assert "clearPrivateViews();" in html
    assert '"usersOutput"' in html
    assert '"auditOutput"' in html
    assert "Token and displayed private views cleared." in html



def test_dashboard_exposes_trl5_gate_readiness_report():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'id="trl5ReadinessPanel"' in html
    assert 'id="loadTRL5Readiness"' in html
    assert 'id="trl5GateCards"' in html
    assert 'request("/ml/research/trl5/readiness")' in html
    assert "Blocking gaps" in html
    assert "Next actions" in html


def test_docker_image_includes_trl5_readiness_register():
    root = Path(__file__).resolve().parents[1]
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    register = root / "data" / "trl" / "TRL5_READINESS.json"

    assert register.is_file()
    assert "COPY data/trl/TRL5_READINESS.json data/trl/TRL5_READINESS.json" in dockerfile


def test_dashboard_shows_latest_exact_head_ci_evidence_and_trusted_run_link():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'id="trl5CIStatus"' in html
    assert 'id="trl5CISummary"' in html
    assert 'id="trl5CIWorkflowLink"' in html
    assert 'ci.jobs_passed' in html
    assert 'ci.unit_tests_passed' in html
    assert 'ci.api_performance.p95_ms' in html
    assert 'ci.zap_medium_high_alerts' in html
    assert "trustedCiUrl" in html
    assert "ephemeral GitHub-hosted environment" in html
