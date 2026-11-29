"""Keyboard focus, reduced motion and phone width in a real browser (spec panel-ui "Keyboard focus",
"Reduced motion", "Phone width"; design D10)."""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import expect

import database
from core import jobs, messages
from tests.browser.conftest import ADMIN_PASSWORD

FOCUS = """() => {
  const el = document.activeElement;
  if (!el || el === document.body) return null;
  const style = getComputedStyle(el);
  const box = el.getBoundingClientRect();
  return {
    tag: el.tagName, id: el.id, text: (el.textContent || '').trim().slice(0, 40),
    inMain: !!el.closest('main'), top: box.top + window.scrollY + (el.closest('main')?.scrollTop || 0),
    ring: (style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) || style.boxShadow !== 'none',
  };
}"""


def test_tab_shows_a_focus_ring_on_every_control_in_layout_order(page, panel):
    # Scenario: Keyboard focus (one column, so the layout order is top to bottom)
    sid = panel.create_mock_server("Keyboard")
    page.set_viewport_size({"width": 1024, "height": 900})
    page.goto(f"/servers/{sid}")
    expect(page.locator("#server-status [data-state]")).to_be_visible()
    seen, last_top = [], None
    for _ in range(80):
        page.keyboard.press("Tab")
        focused = page.evaluate(FOCUS)
        if focused is None:
            break
        assert focused["ring"], f"no visible focus ring on {focused}"
        if focused["inMain"]:
            if last_top is not None:
                assert focused["top"] >= last_top - 4, f"focus went back up the page at {focused}"
            last_top = focused["top"]
            seen.append(focused["id"] or focused["text"])
        if len(seen) > 3 and not focused["inMain"]:
            break   # out of the page content (the browser's own controls come next)
    assert {"btn-start", "tab-btn-console"} <= set(seen), seen


RUNNING_ANIMATIONS = """() => document.getAnimations()
    .filter(a => a.playState === 'running')
    .filter(a => { const t = a.effect && a.effect.getTiming(); return t && (t.iterations > 1 || t.duration > 10); })
    .map(a => String((a.effect.target && a.effect.target.getAttribute('class')) || a.animationName))"""


@pytest.fixture
def installing(panel, monkeypatch):
    """A server with an install job in progress: its page shows a spinning progress icon."""
    monkeypatch.setattr(database, "_db_path", str(Path(panel.config["paths"]["data"]) / "hub.db"))
    sid = panel.create_mock_server("Calm")
    job = jobs.create_job(sid, "install", owner_kind="cli")
    jobs.start_job(job["id"])
    yield sid
    jobs.finish_job(job["id"], "cancelled", messages.message("job.cancel.requested"))


@pytest.mark.parametrize("motion, still", [("reduce", True), ("no-preference", False)])
def test_nothing_moves_when_reduced_motion_is_asked(edge, panel, installing, motion, still):
    # Scenario: Reduced motion (and, as a control, the same page does animate otherwise)
    context = edge.new_context(base_url=panel.url, locale="en-US", reduced_motion=motion)
    page = context.new_page()
    try:
        page.goto("/login")
        page.fill("input[name=username]", "admin")
        page.fill("input[name=password]", ADMIN_PASSWORD)
        page.click("button[type=submit]")
        page.goto(f"/servers/{installing}")
        expect(page.locator("#install-progress .animate-spin")).to_be_visible()
        page.wait_for_timeout(300)
        running = page.evaluate(RUNNING_ANIMATIONS)
        assert (running == []) is still, running
    finally:
        context.close()


PAGES = ["/", "/servers/add", "/settings", "/system", "/servers/{sid}", "/servers/999"]


@pytest.mark.parametrize("path", PAGES)
def test_every_page_fits_a_phone(page, panel, path):
    # Scenario: Phone width
    sid = panel.create_mock_server("Phone")
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(path.format(sid=sid))
    page.wait_for_timeout(300)
    widths = page.evaluate("""() => {
      const main = document.querySelector('main');
      return {doc: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
              main: main ? [main.scrollWidth, main.clientWidth] : [0, 0]};
    }""")
    assert widths["doc"][0] <= widths["doc"][1], f"{path} scrolls sideways: {widths}"
    assert widths["main"][0] <= widths["main"][1], f"{path} scrolls sideways: {widths}"
    # The main actions are reachable from the menu.
    page.click("#sidebar-toggle")
    for href in ("/", "/servers/add", "/settings", "/system"):
        expect(page.locator(f'#sidebar a[href="{href}"]')).to_be_in_viewport()


def test_the_login_page_fits_a_phone(edge, panel):
    context = edge.new_context(base_url=panel.url, locale="es-ES", viewport={"width": 375, "height": 812})
    page = context.new_page()
    try:
        page.goto("/login")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        expect(page.locator("button[type=submit]")).to_be_in_viewport()
    finally:
        context.close()


# --- The Maintenance card (change unattended-servers, task 5.3) --------------------------------

MAINTENANCE_CONTROLS = ["auto-restart", "maintenance-enabled", "maintenance-time", "keep-auto-backups"]


def test_the_maintenance_card_fits_a_phone_and_is_usable_with_the_keyboard(page, panel):
    sid = panel.create_mock_server("Night")
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(f"/servers/{sid}")
    page.click("#tab-btn-config")
    card = page.locator("#maintenance")
    card.scroll_into_view_if_needed()
    expect(card).to_be_visible()
    widths = page.evaluate("""() => {
      const main = document.querySelector('main');
      return {doc: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
              main: [main.scrollWidth, main.clientWidth]};
    }""")
    assert widths["doc"][0] <= widths["doc"][1] and widths["main"][0] <= widths["main"][1], widths
    for control in MAINTENANCE_CONTROLS:
        box = page.locator(f"#{control}").bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= 375, f"{control} is off screen: {box}"

    page.focus("#auto-restart")
    page.keyboard.press("Shift+Tab")     # reach it with the keyboard, as a person would (focus-visible)
    page.keyboard.press("Tab")
    seen = []
    for _ in range(12):
        focused = page.evaluate(FOCUS)
        assert focused and focused["ring"], f"no visible focus ring on {focused}"
        if not seen or seen[-1] != (focused["id"] or focused["text"]):
            seen.append(focused["id"] or focused["text"])
        if focused["tag"] == "BUTTON":
            break
        page.keyboard.press("Tab")
    assert seen[:4] == MAINTENANCE_CONTROLS, seen
    assert page.evaluate("document.activeElement.type") == "submit"

    page.fill("#keep-auto-backups", "3")
    page.keyboard.press("Enter")
    expect(page.locator("#maintenance [role=status]")).to_be_visible()
    expect(page.locator("#keep-auto-backups")).to_have_value("3")
