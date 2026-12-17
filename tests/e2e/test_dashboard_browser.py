"""Real-browser dashboard workflow and axe-core accessibility checks."""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def dashboard_server(tmp_path_factory):
    work = tmp_path_factory.mktemp("cellforge-dashboard-e2e")
    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "development",
            "DEBUG": "false",
            "AUTH_REQUIRED": "true",
            "BOOTSTRAP_ADMIN_TOKEN": "e2e-only-secret",
            "AUDIT_LOG_ENABLED": "true",
            "SECRET_KEY": "cellforge-e2e-only-secret-key-32-bytes-minimum",
            "DATABASE_URL": f"sqlite:///{(work / 'e2e.sqlite3').as_posix()}",
            "STORAGE_BACKEND": "local",
            "LOCAL_STORAGE_DIR": str(work / "uploads"),
            "MODEL_PATH": str(work / "models"),
            "METRICS_ENABLED": "false",
        }
    )
    subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    log_path = work / "uvicorn.log"
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "barekat_cell_therapy.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Dashboard API exited early:\n{log_path.read_text(encoding='utf-8')}")
            try:
                with urllib.request.urlopen(base_url + "/api/v1/health/live", timeout=1) as response:
                    if response.status == 200:
                        break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(0.25)
        else:
            raise RuntimeError(f"Dashboard API did not become ready:\n{log_path.read_text(encoding='utf-8')}")
        yield base_url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        log_file.close()


@pytest.mark.e2e
def test_dashboard_admin_and_workspace_browser_flow_with_accessibility(dashboard_server):
    axe_path = os.environ.get("AXE_CORE_JS")
    if not axe_path or not Path(axe_path).is_file():
        pytest.fail("AXE_CORE_JS must point to the installed axe-core browser bundle")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        try:
            page.goto(dashboard_server + "/dashboard/", wait_until="networkidle")

            bootstrap = page.request.post(
                dashboard_server + "/api/v1/auth/register",
                data={
                    "email": "admin@cellforge-e2e.test",
                    "password": "bootstrap-admin-password",
                    "full_name": "E2E Administrator",
                    "role": "admin",
                },
                headers={"X-Bootstrap-Token": "e2e-only-secret"},
            )
            assert bootstrap.status == 201, bootstrap.text()
            assert bootstrap.json()["role"] == "admin", bootstrap.text()

            page.locator("#loginEmail").fill("admin@cellforge-e2e.test")
            page.locator("#loginPassword").fill("bootstrap-admin-password")
            page.locator("#loginButton").click()
            page.get_by_text("role: admin", exact=False).wait_for()
            assert "admin@cellforge-e2e.test" in page.locator("#authStatus").inner_text()

            # Verify admin account creation and role mutation via the real dashboard.
            page.locator("#newUserEmail").fill("scientist@cellforge-e2e.test")
            page.locator("#newUserName").fill("E2E Scientist")
            page.locator("#newUserPassword").fill("initial-scientist-password")
            page.locator("#newUserRole").select_option("clinician")
            page.locator("#createUser").click()
            page.locator("#userList article").filter(
                has_text="scientist@cellforge-e2e.test"
            ).wait_for()
            card = page.locator("#userList article").filter(
                has_text="scientist@cellforge-e2e.test"
            )
            role_select = card.locator("select")
            role_select.select_option("scientist")
            card.get_by_role("button", name="Save role").click()
            role_select = page.locator("#userList article").filter(
                has_text="scientist@cellforge-e2e.test"
            ).locator("select")
            assert role_select.input_value() == "scientist"

            # Create a workspace, then use its project lifecycle controls.
            page.locator("#workspaceName").fill("E2E CAR-T Research")
            page.locator("#workspaceDescription").fill("Browser acceptance workspace")
            page.locator("#createWorkspace").click()
            workspace_card = page.locator("#workspaceList article").filter(
                has_text="E2E CAR-T Research"
            )
            workspace_card.wait_for()

            workspace_card.get_by_label("Project name").fill("E2E CAR-T Project")
            workspace_card.get_by_label("Project description").fill("Scoped synthetic research records")
            workspace_card.get_by_role("button", name="Create project").click()
            project_card = workspace_card.locator("article").filter(has_text="E2E CAR-T Project")
            project_card.wait_for()
            project_card.get_by_role("button", name="Use project").click()
            page.wait_for_function(
                "document.querySelector('#activeProjectStatus').textContent.includes('Active project:')"
            )

            # Data-entry and CAR design controls must send the selected project ID.
            page.locator("#demoPatient").fill("CT_DEMO_E2E_PROJECT_001")
            page.locator("#registerDemo").click()
            page.get_by_text("Synthetic demo profile submitted.", exact=False).wait_for()
            page.locator("#designPatient").fill("CT_DEMO_E2E_PROJECT_001")
            page.locator("#createDesign").click()
            page.get_by_text("Research design created", exact=False).wait_for()

            workspace_card.get_by_label("Description", exact=True).fill("Updated from browser E2E")
            workspace_card.get_by_role("button", name="Save changes").click()
            workspace_card = page.locator("#workspaceList article").filter(
                has_text="E2E CAR-T Research"
            )
            workspace_card.wait_for()
            assert workspace_card.get_by_label("Description", exact=True).input_value() == "Updated from browser E2E"
            # Archiving the selected project clears the dashboard selection.
            project_card = page.locator("#workspaceList article").filter(has_text="E2E CAR-T Project")
            project_card.get_by_role("button", name="Archive project").click()
            page.get_by_text("No active project selected", exact=False).wait_for()
            assert page.locator("#registerDemo").is_disabled()

            workspace_card = page.locator("#workspaceList article").filter(has_text="E2E CAR-T Research")
            workspace_card.get_by_role("button", name="Archive", exact=True).click()
            # A workspace contains nested project articles; wait for the
            # specific workspace card to disappear, not every nested article.
            workspace_card.wait_for(state="detached")
            assert page.locator("#workspaceList article.cohort").count() == 0

            # The deactivation control must revoke the user's existing authorization.
            page.locator("#loadUsers").click()
            scientist_card = page.locator("#userList article").filter(
                has_text="scientist@cellforge-e2e.test"
            )
            scientist_card.get_by_role("button", name="Deactivate account").click()
            page.locator("#userList article").filter(
                has_text="scientist@cellforge-e2e.test"
            ).get_by_text("Inactive", exact=False).wait_for()
            denied = page.request.post(
                dashboard_server + "/api/v1/auth/login",
                data={
                    "email": "scientist@cellforge-e2e.test",
                    "password": "initial-scientist-password",
                },
            )
            assert denied.status == 401

            page.add_script_tag(path=axe_path)
            axe = page.evaluate(
                """async () => {
                  const result = await axe.run(document, {
                    runOnly: {
                      type: "tag",
                      values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]
                    }
                  });
                  return {
                    violations: result.violations.map(item => ({
                      id: item.id,
                      impact: item.impact,
                      description: item.help,
                      nodes: item.nodes.map(node => ({
                        target: node.target,
                        summary: node.failureSummary
                      }))
                    }))
                  };
                }"""
            )
            assert axe["violations"] == [], axe["violations"]
        finally:
            browser.close()
