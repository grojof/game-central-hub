"""An unexpected failure answers 500 with a plain message, never a traceback, and is logged
(spec panel-ui "Unexpected errors are reported and logged", design D6)."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

import database
from core import i18n
from tests.helpers import ADMIN_PASSWORD, secure_admin


@pytest.fixture
def client(config_file, config_data, guard_real_paths):
    import main

    # raise_server_exceptions=False: see the response the browser gets, as in production.
    with TestClient(main.app, raise_server_exceptions=False) as client:
        secure_admin()
        response = client.post("/login", data={"username": "admin",
                                               "password": ADMIN_PASSWORD},
                               follow_redirects=False)
        assert response.status_code == 303
        yield client


def _explode(*args, **kwargs):
    raise RuntimeError("boom: secret internals at C:/gamehub/app/core/thing.py line 42")


@pytest.mark.parametrize("lang", ["en", "es"])
def test_an_unexpected_exception_on_a_page(client, monkeypatch, caplog, lang):
    # Scenario: Unexpected exception
    monkeypatch.setattr(database, "list_instances", _explode)
    client.cookies.set("lang", lang)
    with caplog.at_level(logging.ERROR, logger="gamehub.errors"):
        response = client.get("/")
    assert response.status_code == 500
    assert i18n.t(lang, "error.unexpected") in response.text
    assert "Traceback" not in response.text and "boom" not in response.text and "thing.py" not in response.text
    logged = [r for r in caplog.records if r.name == "gamehub.errors"]
    assert logged and logged[0].exc_info and "boom" in str(logged[0].exc_info[1])
    assert "GET /" in logged[0].getMessage()


def test_an_unexpected_exception_in_a_background_action_is_an_alert(client, monkeypatch):
    monkeypatch.setattr(database, "get_instance", _explode)
    response = client.post("/servers/1/start", headers={"HX-Request": "true"})
    assert response.status_code == 500
    assert response.headers["HX-Retarget"] == "#alerts"
    assert i18n.t("en", "error.unexpected") in response.text and "boom" not in response.text
