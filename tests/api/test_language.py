"""Which language each user gets and how they change it (spec panel-i18n "Language selection",
design D5)."""

from __future__ import annotations

import re

import pytest

import database
from tests.helpers import ADMIN_PASSWORD

HTML_LANG = re.compile(r'<html lang="([a-z]+)"')


def _lang(response) -> str:
    match = HTML_LANG.search(response.text)
    assert match, "the page declares its language"
    return match.group(1)


def _login(client, config_data, **headers):
    response = client.post("/login", headers=headers, follow_redirects=False,
                           data={"username": config_data["app"]["default_admin_username"],
                                 "password": ADMIN_PASSWORD})
    assert response.status_code == 303


def test_first_visit_with_a_spanish_browser(app_client):
    # Scenario: First visit with a Spanish browser
    page = app_client.get("/login", headers={"Accept-Language": "es-ES, en;q=0.8"})
    assert _lang(page) == "es"
    assert "Idioma" in page.text                      # the selector, in Spanish


@pytest.mark.parametrize("header", ["fr-FR", "fr-FR, de;q=0.5", "", "*", "x;q=abc"])
def test_an_unsupported_or_unreadable_browser_language_gives_english(app_client, header):
    # Scenario: Unsupported browser language
    page = app_client.get("/login", headers={"Accept-Language": header})
    assert _lang(page) == "en" and "Language" in page.text


def test_the_browser_preference_order_and_weights_are_respected(app_client):
    assert _lang(app_client.get("/login", headers={"Accept-Language": "en;q=0.4, es;q=0.9"})) == "es"
    assert _lang(app_client.get("/login", headers={"Accept-Language": "fr, en-GB;q=0.9, es;q=0.8"})) == "en"


def test_changing_the_language_saves_it_in_the_account(logged_in_client, config_data):
    # Scenario: Changing the language
    response = logged_in_client.post("/language", data={"lang": "es", "next": "/settings"},
                                     follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/settings"
    user = database.get_user_by_username_sync(config_data["app"]["default_admin_username"])
    assert user["language"] == "es"
    assert _lang(logged_in_client.get("/settings", headers={"Accept-Language": "en"})) == "es"


def test_the_saved_choice_wins_over_the_browser_on_another_device(logged_in_client, config_data):
    # Scenario: Saved choice wins over the browser
    logged_in_client.post("/language", data={"lang": "en", "next": "/"}, follow_redirects=False)
    logged_in_client.cookies.clear()                  # "another browser": no cookies at all
    _login(logged_in_client, config_data, **{"Accept-Language": "es-ES"})
    assert _lang(logged_in_client.get("/", headers={"Accept-Language": "es-ES"})) == "en"


def test_a_choice_before_logging_in_is_kept_in_a_cookie(app_client):
    response = app_client.post("/language", data={"lang": "es", "next": "/login"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    cookie = response.headers["set-cookie"].lower()
    assert "lang=es" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert _lang(app_client.get("/login", headers={"Accept-Language": "en"})) == "es"


def test_an_invalid_language_is_refused_and_nothing_changes(logged_in_client, config_data):
    # Scenario: Invalid language requested
    logged_in_client.post("/language", data={"lang": "es", "next": "/"}, follow_redirects=False)
    response = logged_in_client.post("/language", data={"lang": "fr", "next": "/"}, follow_redirects=False)
    assert response.status_code == 422
    assert "set-cookie" not in response.headers
    user = database.get_user_by_username_sync(config_data["app"]["default_admin_username"])
    assert user["language"] == "es"


def test_an_outside_return_address_goes_to_the_dashboard(app_client):
    response = app_client.post("/language", data={"lang": "es", "next": "https://evil.example/"},
                               follow_redirects=False)
    assert response.headers["location"] == "/"


def test_a_background_request_reloads_the_page(logged_in_client):
    response = logged_in_client.post("/language", data={"lang": "es", "next": "/"},
                                     headers={"HX-Request": "true"}, follow_redirects=False)
    assert response.status_code == 204 and response.headers["HX-Refresh"] == "true"


def test_every_page_offers_the_selector(logged_in_client):
    for path in ("/", "/settings", "/system", "/servers/add"):
        page = logged_in_client.get(path)
        assert 'action="/language"' in page.text, path
        assert 'name="next" value="' + path + '"' in page.text, path
