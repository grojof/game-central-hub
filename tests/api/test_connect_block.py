"""The "How to connect" block of the server page (spec server-connection "How to connect block",
"Connection hints", "Public address setting"; design D7, D8)."""

from __future__ import annotations

import json

import pytest
from markupsafe import escape

from core import connection, i18n


@pytest.fixture(autouse=True)
def lan(monkeypatch):
    monkeypatch.setattr(connection, "local_addresses", lambda host=None: ["192.168.1.20", "10.8.0.2"])


def _shown(text: str) -> str:
    """A catalog text as it appears in the page (escaped like Jinja does)."""
    return str(escape(text))


def _create(client, driver, path):
    response = client.post("/servers", data={"name": "S", "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    install.mkdir()
    (install / "enshrouded_server.json").write_text(json.dumps({"queryPort": 17061}), encoding="utf-8")
    return _create(logged_in_client, "enshrouded", install)


def _block(client, sid) -> str:
    page = client.get(f"/servers/{sid}").text
    start = page.index('id="connect"')
    return page[start:page.index("</section>", start)]


def test_local_addresses_with_the_game_port_each_copyable(logged_in_client, ensh):
    block = _block(logged_in_client, ensh)
    assert 'data-copy="192.168.1.20:17061"' in block and 'data-copy="10.8.0.2:17061"' in block
    assert "UDP 17061" in block


def test_without_a_public_address_it_says_how_to_set_it(logged_in_client, ensh):
    # Scenario: No public address yet
    block = _block(logged_in_client, ensh)
    assert _shown(i18n.t("en", "connect.public.missing")) in block and 'href="/settings#network"' in block


def test_the_public_address_is_shown_with_the_port(logged_in_client, ensh):
    # Scenario: DDNS name (shown in the block)
    logged_in_client.app.state.config["app"]["public_address"] = "mygames.duckdns.org"
    block = _block(logged_in_client, ensh)
    assert 'data-copy="mygames.duckdns.org:17061"' in block


def test_hints_name_the_local_address_and_the_ports(logged_in_client, ensh):
    # Scenario: Hints shown with ports
    block = _block(logged_in_client, ensh)
    assert _shown(i18n.t("en", "connect.hint.forward", ports="UDP 17061", address="192.168.1.20")) in block
    assert _shown(i18n.t("en", "connect.hint.cgnat")) in block


def test_windrose_shows_its_invite_code_and_no_ports(logged_in_client, tmp_path):
    # Scenario: Game that uses an invite code (shown in the block)
    install = tmp_path / "wind"
    (install / "R5").mkdir(parents=True)
    (install / "R5" / "ServerDescription.json").write_text(
        json.dumps({"ServerDescription_Persistent": {"InviteCode": "AB12CD"}}), encoding="utf-8")
    block = _block(logged_in_client, _create(logged_in_client, "windrose", install))
    assert 'data-copy="AB12CD"' in block
    assert _shown(i18n.t("en", "connect.hint.cgnat")) not in block and "UDP" not in block


def test_windrose_before_its_first_start(logged_in_client, tmp_path):
    install = tmp_path / "wind2"
    install.mkdir()
    block = _block(logged_in_client, _create(logged_in_client, "windrose", install))
    assert _shown(i18n.t("en", "connect.invite.pending")) in block


def test_a_generic_server_does_not_guess(logged_in_client, tmp_path):
    # Scenario: Unknown connection
    install = tmp_path / "gen"
    install.mkdir()
    block = _block(logged_in_client, _create(logged_in_client, "generic", install))
    assert _shown(i18n.t("en", "connect.unknown")) in block and "data-copy" not in block


def test_the_block_in_spanish(logged_in_client, ensh):
    logged_in_client.cookies.set("lang", "es")
    block = _block(logged_in_client, ensh)
    assert _shown(i18n.t("es", "connect.title")) in block and 'data-copy="192.168.1.20:17061"' in block


def test_the_dashboard_card_offers_the_address_to_copy(logged_in_client, ensh):
    page = logged_in_client.get("/").text
    assert 'data-copy="192.168.1.20:17061"' in page
    logged_in_client.app.state.config["app"]["public_address"] = "203.0.113.7"
    assert 'data-copy="203.0.113.7:17061"' in logged_in_client.get("/").text   # the public one first
