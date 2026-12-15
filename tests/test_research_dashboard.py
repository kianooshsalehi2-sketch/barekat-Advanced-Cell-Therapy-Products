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
