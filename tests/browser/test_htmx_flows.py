"""The panel's htmx flows keep working on htmx 4 (task 5.2, design D7): status polling, the install
progress poll that stops when the job ends, saving a configuration and creating a backup."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import expect

import database
from core import i18n, jobs, messages


@pytest.fixture
def panel_db(panel, monkeypatch):
    """The test process talks to the running panel's database (the job lock is shared, like
    manage.py does)."""
    # Already migrated by the panel; asyncio.run() is not available while Playwright's loop runs.
    monkeypatch.setattr(database, "_db_path", str(Path(panel.config["paths"]["data"]) / "hub.db"))


def test_the_dashboard_and_server_page_follow_the_state_by_polling(page, panel):
    sid = panel.create_mock_server("Polled")
    page.goto("/")
    expect(page.locator(f"#dash-status-{sid} [data-state]")).to_have_attribute("data-state", "stopped")
    assert panel.http.post(f"/servers/{sid}/start").status_code == 200
    expect(page.locator(f"#dash-status-{sid} [data-state]")).to_have_attribute("data-state", "running", timeout=15_000)
    page.goto(f"/servers/{sid}")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "running")
    expect(page.locator("#btn-stop")).to_be_enabled()
    expect(page.locator("#btn-start")).to_be_disabled()
    panel.http.post(f"/servers/{sid}/stop")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "stopped", timeout=15_000)
    expect(page.locator("#btn-start")).to_be_enabled()


def test_the_install_progress_follows_the_job_live(page, panel, panel_db):
    # Scenario: Install progress from the command line (live-updates)
    sid = panel.create_mock_server("Installing")
    job = jobs.create_job(sid, "install", owner_kind="cli")
    jobs.start_job(job["id"])
    page.goto(f"/servers/{sid}")
    expect(page.locator('#install-progress [data-job-status="running"]')).to_be_visible()
    expect(page.locator("#install-progress[hx-get]")).to_have_count(0)        # live, not polling
    expect(page.locator("#btn-start")).to_be_disabled()
    jobs.update_progress(job["id"], progress=42, phase="downloading", force=True)
    expect(page.locator("#install-progress")).to_contain_text("42", timeout=2_000)
    jobs.finish_job(job["id"], "succeeded", messages.message("job.succeeded.installed"))
    expect(page.locator("#install-progress")).to_contain_text(i18n.t("en", "job.succeeded.installed"), timeout=2_000)
    expect(page.locator("#btn-start")).to_be_enabled(timeout=2_000)


def test_saving_a_configuration_shows_the_result(page, panel):
    sid = panel.create_mock_server("Configured")
    page.goto(f"/servers/{sid}")
    page.click("#tab-btn-config")
    page.fill("input[name=arguments]", "--port 7777")
    page.get_by_role("button", name=i18n.t("en", "server.config.save")).click()
    expect(page.locator("#config-msg")).to_have_text(i18n.t("en", "server.config.saved"))


def test_creating_a_backup_adds_its_row(page, panel):
    sid = panel.create_mock_server("Backed Up")
    (panel.root / "gameservers" / "backed-up" / "world.sav").write_text("save", encoding="utf-8")
    page.goto(f"/servers/{sid}")
    page.click("#tab-btn-backups")
    page.get_by_role("button", name=i18n.t("en", "server.backup.create")).click()
    expect(page.locator("#upload-status")).to_contain_text(i18n.t("en", "js.backup.created"))
    expect(page.locator("#backup-tbody tr")).to_have_count(1)
    expect(page.locator("table thead th").first).to_have_text(i18n.t("en", "server.backup.file"))


def test_a_crash_is_explained_once(page, panel):
    # The status names the reason while the page is open; once the crash report is on the page the
    # reason is not repeated under the status.
    sid = panel.create_mock_server("Crashing")
    panel.http.post(f"/servers/{sid}/config", data={"executable": str(Path(panel.root) / "missing.exe"), "arguments": ""})
    page.goto(f"/servers/{sid}")
    panel.http.post(f"/servers/{sid}/start")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "crashed", timeout=15_000)
    expect(page.locator("#server-status [data-crash-reason]")).to_be_visible()
    page.reload()
    expect(page.locator("#crash-report")).to_be_visible()
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "crashed")
    expect(page.locator("#server-status [data-crash-reason]")).to_be_hidden()
