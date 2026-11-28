"""The first login with the default password, in a real browser (spec panel-auth "First login
with the default password", "Password replaced")."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect

from core import i18n
from tests.browser.conftest import ADMIN_PASSWORD


def test_the_first_login_asks_for_a_new_password_and_then_opens_the_dashboard(edge, panel):
    # The panel was secured by the fixture; mark the account as still having to change it.
    with closing(sqlite3.connect(Path(panel.config["paths"]["data"]) / "hub.db")) as db:
        db.execute("UPDATE users SET must_change_password = 1 WHERE username = 'admin'")
        db.commit()
    context = edge.new_context(base_url=panel.url, locale="es-ES")
    page = context.new_page()
    try:
        page.goto("/login")
        page.fill("input[name=username]", "admin")
        page.fill("input[name=password]", ADMIN_PASSWORD)
        page.click("button[type=submit]")
        page.wait_for_url(f"{panel.url}/account/password")
        expect(page.locator("html")).to_have_attribute("lang", "es")
        page.goto("/settings")                                   # nothing else opens meanwhile
        page.wait_for_url(f"{panel.url}/account/password")
        page.fill("#new-password", "otra-clave-buena")
        page.fill("#again-password", "otra-clave-distinta")
        page.click("button[type=submit]")
        expect(page.get_by_role("alert")).to_contain_text(i18n.t("es", "password.mismatch"))
        page.fill("#new-password", "otra-clave-buena")
        page.fill("#again-password", "otra-clave-buena")
        page.click("button[type=submit]")
        page.wait_for_url(f"{panel.url}/")
        expect(page.get_by_role("heading", name=i18n.t("es", "dashboard.title"), exact=True)).to_be_visible()
    finally:
        context.close()
