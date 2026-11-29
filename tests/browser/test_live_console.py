"""The live console in a real browser (spec server-console "The console is live only on request",
"The console reads only what it needs"; design D7). The test writes the server's console output."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import expect

import database
from core import i18n, runtime
from core.runtime import State


@pytest.fixture
def console(panel, monkeypatch):
    """A generic server whose last run's console output is a file the test appends to."""
    monkeypatch.setattr(database, "_db_path", str(Path(panel.config["paths"]["data"]) / "hub.db"))
    sid = panel.create_mock_server("Console")
    folder = Path(panel.config["paths"]["data"]) / "runs" / str(sid)
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / "20261129-120000.console.log"
    output.write_bytes(b"booting\n")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(output))

    def append(text: str):
        with open(output, "ab") as handle:
            handle.write(text.encode("utf-8"))
    return sid, append


def _go_live(page, sid):
    page.goto(f"/servers/{sid}")
    page.click("#console-live")
    expect(page.locator("#console-live")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#log-output")).to_contain_text("booting")


def test_live_shows_new_lines_as_they_are_written(page, console):
    # Scenario: Going live
    sid, append = console
    _go_live(page, sid)
    append("player joined\n")
    expect(page.locator("#log-output")).to_contain_text("player joined", timeout=2_000)


def test_a_hidden_tab_pauses_the_console(page, console):
    # Scenario: Tab hidden
    sid, append = console
    _go_live(page, sid)
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(page.locator("#console-live")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#console-state")).to_have_text(i18n.t("en", "js.console.paused.hidden"))
    append("written while hidden\n")
    page.wait_for_timeout(1_500)                          # longer than a read interval: nothing arrives
    expect(page.locator("#log-output")).not_to_contain_text("written while hidden")


def test_inactivity_pauses_the_console(page, console):
    # Scenario: Idle page (10 minutes, shortened for the test)
    sid, _ = console
    page.add_init_script("window.GH_CONSOLE_IDLE_MS = 1500;")
    _go_live(page, sid)
    expect(page.locator("#console-state")).to_have_text(i18n.t("en", "js.console.paused.idle"), timeout=5_000)
    expect(page.locator("#console-live")).to_have_attribute("aria-pressed", "false")


def test_the_page_keeps_at_most_two_thousand_lines(page, console):
    # Scenario: Burst of output (the page's line limit)
    sid, append = console
    _go_live(page, sid)
    append("".join(f"line {i}\n" for i in range(2500)))
    expect(page.locator("#log-output")).to_contain_text("line 2499", timeout=3_000)
    assert page.locator("#log-output .log-line").count() == 2000


def test_the_filters_apply_to_live_lines(page, console):
    sid, append = console
    _go_live(page, sid)
    page.click("#filter-error")
    append("LogNet: Error: connection lost\nall good here\n")
    expect(page.locator("#log-output")).to_contain_text("connection lost", timeout=2_000)
    expect(page.locator('#log-output .log-line[data-level="error"]')).to_be_visible()
    expect(page.locator("#log-output .log-line", has_text="all good here")).to_be_hidden()


def test_load_log_stops_following(page, console):
    sid, _ = console
    _go_live(page, sid)
    page.click("#log-reload-btn")
    expect(page.locator("#console-live")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#log-output")).to_contain_text("booting")
