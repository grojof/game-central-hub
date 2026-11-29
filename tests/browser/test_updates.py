"""The page waits for the panel through an update and shows its outcome (spec panel-updates "The
operator sees the update through"; change panel-updates D7, task 6.2).

The panel runs in its own process, so the test plays the updater: it records an update in progress
in the panel's data folder (with the test process as the live updater), makes the status route
answer 503 twice as a restarting panel would, then records the outcome.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import psutil
from playwright.sync_api import expect

from core import i18n


def _result(panel, **fields) -> None:
    path = Path(panel.config["paths"]["data"]) / "update-result.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fields), encoding="utf-8")


def test_the_page_keeps_waiting_while_the_panel_restarts_and_shows_the_result(page, panel):
    # Scenario: Waiting for the restart
    me = psutil.Process()
    _result(panel, status="running", **{"from": "1.2.0"}, to="1.3.0", started_at="2026-12-01T10:00:00+01:00",
            log="C:/gamehub/logs/update-1.log", updater={"pid": me.pid, "create_time": me.create_time(), "exe": me.exe()})
    calls = []

    def restarting(route):
        calls.append(time.monotonic())
        if len(calls) <= 2:
            route.fulfill(status=503, body="")
        else:
            route.continue_()

    page.route("**/system/update/status", restarting)
    page.add_init_script("window.GH_UPDATE_POLL_MS = 200")
    page.goto("/system")
    expect(page.locator('[data-update-result="running"]')).to_be_visible()
    expect(page.locator("[data-update-progress] [data-update-note]")).to_have_text(i18n.t("en", "js.update.restarting"))
    deadline = time.monotonic() + 20
    while len(calls) < 4 and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    assert len(calls) >= 4, "the page kept polling through the restart"
    assert "/system" in page.url and page.locator('[data-update-result="running"]').is_visible()

    _result(panel, status="succeeded", **{"from": "1.2.0"}, to="1.3.0", started_at="2026-12-01T10:00:00+01:00",
            finished_at="2026-12-01T10:02:00+01:00", log="C:/gamehub/logs/update-1.log", updater=None)
    expect(page.locator('[data-update-result="succeeded"]')).to_be_visible(timeout=20000)
    assert page.url.endswith("/system#updates")
    expect(page.locator("[data-update-progress]")).to_have_count(0)


def test_the_updates_card_fits_a_phone_and_its_controls_show_focus(page, panel):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto("/system")
    card = page.locator("#updates")
    card.scroll_into_view_if_needed()
    expect(card).to_be_visible()
    widths = page.evaluate("""() => {
      const main = document.querySelector('main');
      return {doc: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
              main: [main.scrollWidth, main.clientWidth]};
    }""")
    assert widths["doc"][0] <= widths["doc"][1] and widths["main"][0] <= widths["main"][1], widths
    page.focus("#check-updates")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Tab")
    ring = page.evaluate("""() => { const s = getComputedStyle(document.activeElement);
      return document.activeElement.id + ':' + ((s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none'); }""")
    assert ring == "check-updates:true", ring
