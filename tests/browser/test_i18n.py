"""The interface language in a real browser: the selector, and texts and numbers written by page
scripts (spec panel-i18n "Changing the language", "Dates, numbers and plurals follow the language")."""

from __future__ import annotations

from playwright.sync_api import expect


def test_the_selector_switches_the_page_and_scripts_follow(page, panel):
    page.goto("/servers/add")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    page.select_option("#language-select", "es")
    page.wait_for_url(f"{panel.url}/servers/add")
    expect(page.locator("html")).to_have_attribute("lang", "es")
    expect(page.get_by_role("heading", name="Añadir servidor")).to_be_visible()
    # Texts written by the page script come from the catalog too (SteamCMD is not installed here).
    page.select_option("#driver-select", "enshrouded")
    expect(page.locator("#req-panel")).to_contain_text("SteamCMD no encontrado")
    assert page.evaluate("fmtNumber(1234.5, 1)") == "1234,5"
    assert page.evaluate("fmtPercent(0.425, 1)") == "42,5\u00a0%"
    # The choice is kept: a new page in the same session is still in Spanish.
    page.goto("/")
    expect(page.locator("html")).to_have_attribute("lang", "es")
