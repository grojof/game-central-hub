"""Every page is built from the shared components and loads nothing from outside the panel
(spec panel-ui "Shared components everywhere", "No external assets"; design D2)."""

from __future__ import annotations

from html.parser import HTMLParser

import pytest

import database
from core import runtime
from core.runtime import State

TEXT_INPUTS = {"text", "password", "number", "search", "email", "url", "tel", None}

# Pages not rebuilt with the components yet (groups 2-4 of panel-design-system); task 4.4 empties
# it. A listed page that already passes fails, so the list never hides a converted page.
NOT_CONVERTED: set[str] = {
    "server_add", "settings", "server_page:generic", "server_page:enshrouded",
    "server_page:windrose", "server_page:conan_exiles_enhanced",
    "install_status",
}


class _Controls(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.unstyled: list[str] = []
        self.external: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        styled = any(c.startswith("gh-") for c in classes)
        control = (tag in ("button", "select", "textarea")
                   or (tag == "input" and attributes.get("type") in TEXT_INPUTS))
        if control and not styled:
            self.unstyled.append(f"<{tag} {attributes.get('id') or attributes.get('name') or ''}>")
        for name in ("src", "href"):
            value = (attributes.get(name) or "").strip().lower()
            if value.startswith(("http:", "https:", "//")):
                self.external.append(f"{tag}[{name}]={value}")


def _check(name: str, html: str) -> None:
    parser = _Controls()
    parser.feed(html)
    assert parser.external == [], f"{name}: assets from outside the panel: {parser.external}"
    if name in NOT_CONVERTED:
        assert parser.unstyled, f"{name} passes now: remove it from NOT_CONVERTED"
        pytest.xfail(f"{name} not rebuilt yet: {parser.unstyled[:3]}")
    assert parser.unstyled == [], f"{name}: controls without a shared component class: {parser.unstyled}"


def _create(client, name, driver, path):
    response = client.post("/servers", data={"name": name, "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


@pytest.mark.parametrize("name, path", [("dashboard", "/"), ("server_add", "/servers/add"),
                                        ("settings", "/settings"), ("system", "/system")])
def test_pages(logged_in_client, tmp_path, name, path):
    _create(logged_in_client, "One", "generic", tmp_path / "one")
    _check(name, logged_in_client.get(path).text)


@pytest.mark.parametrize("driver", ["generic", "enshrouded", "windrose", "conan_exiles_enhanced"])
def test_server_pages(logged_in_client, tmp_path, driver):
    sid = _create(logged_in_client, driver, driver, tmp_path / driver)
    _check(f"server_page:{driver}", logged_in_client.get(f"/servers/{sid}").text)


def test_fragments(logged_in_client, tmp_path):
    from core import jobs

    sid = _create(logged_in_client, "Frag", "enshrouded", tmp_path / "frag")
    runtime.get_runtime(sid, initial=State.NOT_INSTALLED)
    _check("controls", logged_in_client.get(f"/servers/{sid}/controls").text)
    jobs.create_job(sid, "install")                        # the progress box with its Cancel button
    _check("install_status", logged_in_client.get(f"/servers/{sid}/install/status").text)


def test_login_and_password_pages(app_client, logged_in_client):
    _check("login", app_client.get("/login").text)
    user = database.get_user_by_username_sync("admin")
    database.set_must_change_password_sync(user["id"], True)
    _check("password_page", logged_in_client.get("/account/password").text)


def test_error_page(logged_in_client):
    _check("error_page", logged_in_client.get("/servers/999").text)
