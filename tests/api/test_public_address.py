"""The public address: set by hand or detected on request (spec server-connection "Public address
setting", "Public address detected only on request"; design D7)."""

from __future__ import annotations

import socket

import pytest
import yaml
from markupsafe import escape

from core import connection, i18n

HX = {"HX-Request": "true"}


def _saved(client) -> str | None:
    return yaml.safe_load(client.app.state.config_path.read_text(encoding="utf-8"))["app"].get("public_address")


def _running(client) -> str | None:
    return client.app.state.config["app"].get("public_address")


@pytest.mark.parametrize("value, stored", [
    ("mygames.duckdns.org", "mygames.duckdns.org"),
    ("  MyGames.DuckDNS.org.  ", "mygames.duckdns.org"),
    ("203.0.113.7", "203.0.113.7"),
    ("2001:DB8:0::7", "2001:db8::7"),
])
def test_a_valid_public_address_is_saved(logged_in_client, value, stored):
    # Scenario: DDNS name
    response = logged_in_client.post("/settings/public-address", data={"public_address": value}, headers=HX)
    assert response.status_code == 200
    assert _saved(logged_in_client) == stored and _running(logged_in_client) == stored
    assert f'value="{stored}"' in response.text


def test_the_saved_address_is_offered_on_the_server_page(logged_in_client, tmp_path, monkeypatch):
    monkeypatch.setattr(connection, "local_addresses", lambda host=None: ["192.168.1.20"])
    install = tmp_path / "ensh"
    install.mkdir()
    created = logged_in_client.post("/servers", data={"name": "S", "driver_name": "enshrouded",
                                                     "install_path": str(install)}, follow_redirects=False)
    sid = int(created.headers["location"].rsplit("/", 1)[1])
    logged_in_client.post("/settings/public-address", data={"public_address": "mygames.duckdns.org"}, headers=HX)
    assert 'data-copy="mygames.duckdns.org:15637"' in logged_in_client.get(f"/servers/{sid}").text


@pytest.mark.parametrize("value", ["http://x y", "my_games.example.org", "-bad.example.org", "a..b", "1.2.3.999",
                                   "x" * 64 + ".org", ("a" * 60 + ".") * 5 + "org", "example.123"])
def test_an_invalid_value_is_refused_naming_the_field(logged_in_client, value):
    # Scenario: Invalid value
    logged_in_client.post("/settings/public-address", data={"public_address": "203.0.113.7"}, headers=HX)
    response = logged_in_client.post("/settings/public-address", data={"public_address": value}, headers=HX)
    assert response.status_code == 422
    assert str(escape(i18n.t("en", "settings.network.public_address"))) in response.text
    assert _saved(logged_in_client) == "203.0.113.7" and _running(logged_in_client) == "203.0.113.7"


def test_an_empty_value_clears_it(logged_in_client):
    logged_in_client.post("/settings/public-address", data={"public_address": "203.0.113.7"}, headers=HX)
    response = logged_in_client.post("/settings/public-address", data={"public_address": "  "}, headers=HX)
    assert response.status_code == 200
    assert _saved(logged_in_client) is None and _running(logged_in_client) is None


# --- Detect ----------------------------------------------------------------------------------

@pytest.fixture
def trace(monkeypatch):
    """Replace the one outgoing request with a recorded answer (or failure)."""
    calls = []

    def answer_with(result):
        def fake(timeout):
            calls.append(timeout)
            if isinstance(result, BaseException):
                raise result
            return result
        monkeypatch.setattr(connection, "fetch_trace", fake)
        return calls
    return answer_with


CLOUDFLARE = "fl=12f1\nh=1.1.1.1\nip=203.0.113.7\nts=1764400000.1\nvisit_scheme=https\nuag=Python-urllib/3.14\n"


def test_detect_saves_the_address_found(logged_in_client, trace):
    # Scenario: Detect
    calls = trace(CLOUDFLARE)
    response = logged_in_client.post("/settings/public-address/detect", headers=HX)
    assert response.status_code == 200 and 'value="203.0.113.7"' in response.text
    assert _saved(logged_in_client) == "203.0.113.7"
    assert calls == [connection.DETECT_TIMEOUT] and connection.DETECT_TIMEOUT <= 5


@pytest.mark.parametrize("failure", [TimeoutError("timed out"), OSError("Network is unreachable")])
def test_no_internet_changes_nothing(logged_in_client, trace, failure):
    # Scenario: No internet
    logged_in_client.post("/settings/public-address", data={"public_address": "mygames.duckdns.org"}, headers=HX)
    trace(failure)
    response = logged_in_client.post("/settings/public-address/detect", headers=HX)
    assert response.status_code == 502
    assert str(escape(i18n.t("en", "settings.network.detect_failed", reason=str(failure)))) in response.text
    assert _saved(logged_in_client) == "mygames.duckdns.org"


@pytest.mark.parametrize("answer", ["<html>blocked</html>", "ip=not-an-ip\n", "ip=192.168.1.20\n", "ip=100.64.0.1\n",
                                    "ip=127.0.0.1\n", ""])
def test_an_answer_that_is_not_a_public_ip_is_not_saved(logged_in_client, trace, answer):
    trace(answer)
    response = logged_in_client.post("/settings/public-address/detect", headers=HX)
    assert response.status_code == 502 and _saved(logged_in_client) is None


def test_no_call_without_the_button(logged_in_client, trace, tmp_path):
    # Scenario: No call without the button (and the guard below fails any real connection)
    calls = trace(CLOUDFLARE)
    install = tmp_path / "s"
    install.mkdir()
    logged_in_client.post("/servers", data={"name": "S", "driver_name": "enshrouded", "install_path": str(install)})
    for path in ("/", "/settings", "/system", "/servers/add", "/servers/1"):
        assert logged_in_client.get(path).status_code == 200
    assert calls == []


def test_the_guard_blocks_outgoing_connections():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s, pytest.raises(AssertionError, match="outgoing"):
        s.connect(("1.1.1.1", 443))
