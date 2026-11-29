"""Live state in a real browser: changes arrive without polling, and the page falls back to polling
while the stream is refused (spec live-updates; design D3)."""

from __future__ import annotations

import re
from pathlib import Path

import psutil
from playwright.sync_api import expect

import database
from core import runtime
from core.runtime import State

POLLING = re.compile(r"/servers/\d+/controls$|/api/stats/\d+$")


def _polls(page) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda request: seen.append(request.url) if POLLING.search(request.url) else None)
    return seen


def test_a_start_from_elsewhere_reaches_the_server_page_and_the_dashboard(page, panel):
    # Scenario: Started from another browser
    sid = panel.create_mock_server("Elsewhere")
    polls = _polls(page)
    page.goto(f"/servers/{sid}")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "stopped")
    assert panel.http.post(f"/servers/{sid}/start").status_code == 200          # "another browser"
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "running", timeout=2_000)
    expect(page.locator("#btn-stop")).to_be_enabled()
    page.goto("/")
    assert panel.http.post(f"/servers/{sid}/stop").status_code == 200
    expect(page.locator(f"#dash-status-{sid} [data-state]")).to_have_attribute("data-state", "stopped", timeout=2_000)
    assert polls == [] and page.evaluate("document.documentElement.dataset.live") == "on"


def test_a_crash_reaches_the_dashboard_card(page, panel, monkeypatch):
    # Scenario: A crash reaches the dashboard (the game is killed from outside the panel)
    sid = panel.create_mock_server("Crashy")
    page.goto("/")
    assert panel.http.post(f"/servers/{sid}/start").status_code == 200
    expect(page.locator(f"#dash-status-{sid} [data-state]")).to_have_attribute("data-state", "running", timeout=2_000)
    monkeypatch.setattr(database, "_db_path", str(Path(panel.config["paths"]["data"]) / "hub.db"))
    game = psutil.Process(runtime.get_runtime(sid, initial=State.STOPPED)["pid"])
    for process in [*game.children(recursive=True), game]:
        process.kill()
    expect(page.locator(f"#dash-status-{sid} [data-state]")).to_have_attribute("data-state", "crashed", timeout=2_000)


def test_with_the_stream_refused_the_page_polls_and_says_so_then_goes_live_again(page, panel):
    # Scenarios: Connection refused; Connection back
    sid = panel.create_mock_server("Fallback")
    page.route(re.compile(r".*/servers/\d+/events$"), lambda route: route.fulfill(status=503, body=""))
    polls = _polls(page)
    page.goto(f"/servers/{sid}")
    expect(page.locator("#live-note")).to_be_visible()
    page.wait_for_function("document.documentElement.dataset.live === 'delayed'")
    assert panel.http.post(f"/servers/{sid}/start").status_code == 200
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "running", timeout=7_000)
    assert any(url.endswith(f"/servers/{sid}/controls") for url in polls)
    page.unroute(re.compile(r".*/servers/\d+/events$"))
    expect(page.locator("#live-note")).to_be_hidden(timeout=15_000)                # the retry got through
    asked = len(polls)
    panel.http.post(f"/servers/{sid}/stop")
    expect(page.locator("#server-status [data-state]")).to_have_attribute("data-state", "stopped", timeout=2_000)
    page.wait_for_timeout(5_500)                                                    # one old polling interval
    assert len(polls) == asked                                                      # no more polling
