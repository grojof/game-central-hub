"""The step guide on the server page (spec panel-ui "Step guide for a new server")."""

from __future__ import annotations

import json

import pytest
from markupsafe import escape

from core import i18n, runtime
from core.runtime import State


def _create(client, driver, path):
    response = client.post("/servers", data={"name": "S", "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    install.mkdir()
    return _create(logged_in_client, "enshrouded", install), install


def _guide(client, sid) -> str | None:
    page = client.get(f"/servers/{sid}").text
    if 'id="guide"' not in page:
        return None
    start = page.index('id="guide"')
    return page[start:page.index("</section>", start)]


def test_a_new_server_shows_four_steps_with_install_next(logged_in_client, ensh):
    # Scenario: New Steam server
    sid, _ = ensh
    guide = _guide(logged_in_client, sid)
    for key in ("install", "configure", "ports", "start"):
        assert str(escape(i18n.t("en", f"guide.{key}.title"))) in guide
    assert 'data-step="install" data-status="next"' in guide and 'onclick="confirmInstall()"' in guide


def test_confirming_the_ports_is_kept(logged_in_client, ensh):
    # Scenario: Ports confirmed by the operator
    sid, install = ensh
    runtime.get_runtime(sid, initial=State.NOT_INSTALLED)
    runtime.transition(sid, State.INSTALLING)
    runtime.transition(sid, State.STOPPED)
    (install / "enshrouded_server.json").write_text(json.dumps({"name": "x"}), encoding="utf-8")
    response = logged_in_client.post(f"/servers/{sid}/guide/ports", headers={"HX-Request": "true"})
    assert response.status_code == 200 and 'data-step="ports" data-status="done"' in response.text
    guide = _guide(logged_in_client, sid)
    assert 'data-step="ports" data-status="done"' in guide and 'data-step="start" data-status="next"' in guide


def test_the_guide_is_gone_after_the_first_start(logged_in_client, ensh):
    # Scenario: Server that has run
    sid, _ = ensh
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, started_at="2026-11-29T10:00:00+01:00")
    assert _guide(logged_in_client, sid) is None


def test_confirming_ports_of_a_missing_server(logged_in_client):
    assert logged_in_client.post("/servers/999/guide/ports", headers={"HX-Request": "true"}).status_code == 404


def test_the_guide_in_spanish(logged_in_client, ensh):
    sid, _ = ensh
    logged_in_client.cookies.set("lang", "es")
    assert str(escape(i18n.t("es", "guide.title"))) in _guide(logged_in_client, sid)
