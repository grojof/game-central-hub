"""Refusals and failures in a real browser (spec panel-ui "Refused and failed actions show their
reason where the operator acted", "Messages stay until dismissed", "Controls are usable again after
an error"; design D6)."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import expect

import database
from core import i18n, jobs, runtime
from core.runtime import State


@pytest.fixture
def panel_db(panel, monkeypatch):
    # Already migrated by the panel; asyncio.run() is not available while Playwright's loop runs.
    monkeypatch.setattr(database, "_db_path", str(Path(panel.config["paths"]["data"]) / "hub.db"))


def _not_installed_server(panel) -> int:
    """An Enshrouded server whose game is not installed (and SteamCMD is not installed either)."""
    install = panel.root / "gameservers" / "ensh"
    install.mkdir(parents=True, exist_ok=True)
    response = panel.http.post("/servers", data={"name": "Ensh", "driver_name": "enshrouded",
                                                "install_path": str(install)})
    return int(response.headers["location"].rsplit("/", 1)[1])


def _alert(page):
    return page.locator("#alerts [role=alert]")


def test_start_refused_shows_why_and_unlocks_the_buttons(page, panel):
    # Scenario: Start refused
    sid = _not_installed_server(panel)
    page.goto(f"/servers/{sid}")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "not_installed")
    page.click("#btn-start")
    expect(_alert(page)).to_contain_text(i18n.t("en", "server.start.not_installed"))
    expect(page.locator("#btn-start")).to_be_enabled()
    expect(page.locator("#btn-install")).to_be_enabled()
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "not_installed")


def _status_refreshed_live(page):
    """Hide and show the tab, as an operator switching tabs: the stream reopens and sends a fresh
    status snapshot, which replaces the status fragment."""
    page.evaluate("""() => new Promise(resolve => {
        document.addEventListener('panel:live', e => { if (e.detail.target === 'server-status') resolve(); });
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
        document.dispatchEvent(new Event('visibilitychange'));
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
        document.dispatchEvent(new Event('visibilitychange'));
    })""")


def test_refusal_survives_the_status_refresh(page, panel):
    # Scenario: Refusal survives the status refresh
    sid = _not_installed_server(panel)
    page.goto(f"/servers/{sid}")
    page.click("#btn-start")
    expect(_alert(page)).to_be_visible()
    _status_refreshed_live(page)                # the status is replaced by the live stream
    expect(_alert(page)).to_contain_text(i18n.t("en", "server.start.not_installed"))
    page.locator("#alerts [role=alert] button").click()          # dismissed by the operator
    expect(_alert(page)).to_have_count(0)


def test_install_request_fails_and_the_buttons_come_back(page, panel):
    # Scenario: Install request fails (no SteamCMD on this machine)
    sid = _not_installed_server(panel)
    page.goto(f"/servers/{sid}")
    page.on("dialog", lambda dialog: dialog.accept())
    page.click("#btn-install")
    expect(_alert(page)).to_contain_text(i18n.t("en", "steamcmd.not_detected"))
    expect(page.locator("#btn-install")).to_be_enabled()
    expect(page.locator("#btn-start")).to_be_enabled()


def test_delete_refused_stays_on_the_page(page, panel, panel_db):
    # Scenario: Delete refused
    sid = _not_installed_server(panel)
    job = jobs.create_job(sid, "install", owner_kind="cli")
    page.goto(f"/servers/{sid}")
    page.on("dialog", lambda dialog: dialog.accept())
    page.click("#btn-delete")
    expect(_alert(page)).to_contain_text(i18n.t("en", "job.busy.install", job=job["id"]))
    assert page.url.endswith(f"/servers/{sid}")
    expect(page.locator("#btn-delete")).to_be_enabled()


def test_delete_goes_to_the_dashboard(page, panel):
    sid = panel.create_mock_server("Short Lived")
    page.goto(f"/servers/{sid}")
    page.on("dialog", lambda dialog: dialog.accept())
    page.click("#btn-delete")
    page.wait_for_url(f"{panel.url}/")
    expect(page.get_by_text("Short Lived")).to_have_count(0)


def test_network_failure_says_the_panel_cannot_be_reached(page, panel):
    # Scenario: Network failure
    sid = panel.create_mock_server("Offline")
    page.goto(f"/servers/{sid}")
    page.route("**/servers/*/start", lambda route: route.abort())
    page.click("#btn-start")
    expect(_alert(page)).to_contain_text(i18n.t("en", "js.error.network"))
    expect(page.locator("#btn-start")).to_be_enabled()


def test_a_refused_htmx_action_goes_to_the_alerts_and_keeps_the_target(page, panel, tmp_path):
    # Restore refused while the game runs: the htmx button's normal target keeps its content.
    sid = panel.create_mock_server("Restore Me")
    (panel.root / "gameservers" / "restore-me" / "a.txt").write_text("a", encoding="utf-8")
    assert panel.http.post(f"/servers/{sid}/backup").status_code == 200
    assert panel.http.post(f"/servers/{sid}/start").status_code == 200
    page.goto(f"/servers/{sid}")
    page.click("#tab-btn-backups")
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name=i18n.t("en", "server.backup.restore")).click()
    expect(_alert(page)).to_contain_text(i18n.t("en", "backup.restore.stop_first"))
    expect(page.locator("#restore-msg")).to_be_empty()
    panel.http.post(f"/servers/{sid}/stop")


# --- Repair (spec game-install-jobs "Repair from the server page") ------------------------------

def _mark_installed(sid) -> None:
    """What a finished install leaves in the stored state (the page reads it, not the disk)."""
    runtime.transition(sid, State.INSTALLING)
    runtime.transition(sid, State.STOPPED)


def _installed_server(panel) -> int:
    sid = _not_installed_server(panel)
    panel.http.get(f"/servers/{sid}")            # the panel stores the state from the disk
    _mark_installed(sid)
    return sid


def test_repair_is_available_only_for_an_installed_game(page, panel, panel_db):
    sid = _not_installed_server(panel)
    page.goto(f"/servers/{sid}")
    expect(page.locator("#btn-repair")).to_be_disabled()
    _mark_installed(sid)
    page.goto(f"/servers/{sid}")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "stopped")
    expect(page.locator("#btn-repair")).to_be_enabled()


def test_repair_asks_first_and_sends_a_repair(page, panel, panel_db):
    # Scenarios "Repair an installed game" (the request; SteamCMD is not on this machine) and
    # "Cancel the confirmation"
    sid = _installed_server(panel)
    page.goto(f"/servers/{sid}")
    sent = []
    page.on("request", lambda request: sent.append(request.post_data) if request.url.endswith(f"/servers/{sid}/install") else None)
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.click("#btn-repair")
    page.wait_for_timeout(300)
    assert sent == [], "cancelled: nothing is sent"
    asked = []
    page.once("dialog", lambda dialog: (asked.append(dialog.message), dialog.accept()))
    page.click("#btn-repair")
    expect(_alert(page)).to_contain_text(i18n.t("en", "steamcmd.not_detected"))
    assert asked == [i18n.t("en", "js.repair.confirm")]
    assert sent and "kind=repair" in sent[-1]
    expect(page.locator("#btn-repair")).to_be_enabled()
