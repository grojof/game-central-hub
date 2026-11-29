"""Load log: the last lines of the game log or of the captured console output, read from the end
(spec server-console "The console reads only what it needs", "Two sources of output"; design D6,
D7)."""

from __future__ import annotations

from pathlib import Path

import pytest
from markupsafe import escape

from core import i18n, runtime, tail
from core.runtime import State


def _create(client, driver, path):
    path.mkdir(parents=True, exist_ok=True)
    response = client.post("/servers", data={"name": "S", "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _console_of(client, sid, text: str) -> Path:
    """Give server ``sid`` a last run whose captured console output is ``text``."""
    folder = Path(client.app.state.config["paths"]["data"]) / "runs" / str(sid)
    folder.mkdir(parents=True, exist_ok=True)
    console = folder / "20261129-100000.console.log"
    console.write_text(text, encoding="utf-8")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(console))
    return console


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    sid = _create(logged_in_client, "enshrouded", install)
    (install / "logs").mkdir()
    return sid, install / "logs" / "enshrouded_server.log"


def test_the_game_log_is_the_default_source(logged_in_client, ensh):
    sid, log = ensh
    log.write_text("boot\nLogNet: Error: lost\nready\n", encoding="utf-8")
    page = logged_in_client.get(f"/servers/{sid}/logs").text
    assert "ready" in page and 'data-level="error"' in page


def test_a_generic_server_shows_its_console_output(logged_in_client, tmp_path):
    # Scenario: Generic server
    sid = _create(logged_in_client, "generic", tmp_path / "gen")
    _console_of(logged_in_client, sid, "hello from the console\n")
    assert "hello from the console" in logged_in_client.get(f"/servers/{sid}/logs").text


def test_the_console_source_of_a_game_with_a_log(logged_in_client, ensh):
    sid, log = ensh
    log.write_text("game log line\n", encoding="utf-8")
    _console_of(logged_in_client, sid, "console line\n")
    page = logged_in_client.get(f"/servers/{sid}/logs", params={"source": "console"}).text
    assert "console line" in page and "game log line" not in page


def test_no_output_yet(logged_in_client, ensh):
    # Scenario: No output yet
    sid, _ = ensh
    for source in ("game", "console"):
        response = logged_in_client.get(f"/servers/{sid}/logs", params={"source": source})
        assert response.status_code == 200
        assert str(escape(i18n.t("en", "console.not_yet"))) in response.text


def test_an_unknown_source_is_refused(logged_in_client, ensh):
    sid, _ = ensh
    response = logged_in_client.get(f"/servers/{sid}/logs", params={"source": "C:/Windows/win.ini"},
                                    headers={"HX-Request": "true"})
    assert response.status_code == 422


def test_a_game_without_its_own_log_has_no_game_source(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "generic", tmp_path / "gen2")
    response = logged_in_client.get(f"/servers/{sid}/logs", params={"source": "game"}, headers={"HX-Request": "true"})
    assert response.status_code == 422


@pytest.mark.parametrize("asked, shown", [("10", 50), ("100000", 2000), ("abc", 500)])
def test_lines_are_clamped(logged_in_client, ensh, asked, shown):
    sid, log = ensh
    log.write_text("".join(f"line {i}\n" for i in range(3000)), encoding="utf-8")
    page = logged_in_client.get(f"/servers/{sid}/logs", params={"lines": asked}).text
    assert page.count('data-level="') == shown


def test_a_large_log_is_read_from_its_end(logged_in_client, ensh, monkeypatch):
    # Scenario: Large log
    sid, log = ensh
    with open(log, "wb") as handle:
        block = b"Info: steady tick of a busy world, nothing to report here at all\n" * 16_000
        for _ in range(20):                       # about 20 MB
            handle.write(block)
        handle.write(b"the newest line\n")
    read = {"bytes": 0}
    real = tail._open

    class Counting:
        def __init__(self, handle):
            self.handle = handle

        def read(self, size=-1):
            data = self.handle.read(size)
            read["bytes"] += len(data)
            return data

        def __getattr__(self, name):
            return getattr(self.handle, name)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.handle.close()

    monkeypatch.setattr(tail, "_open", lambda path: Counting(real(path)))
    page = logged_in_client.get(f"/servers/{sid}/logs", params={"lines": "500"}).text
    assert "the newest line" in page and read["bytes"] <= tail.LAST_LINES_LIMIT


def test_output_is_escaped(logged_in_client, ensh):
    sid, log = ensh
    log.write_text("<script>alert(1)</script>\n", encoding="utf-8")
    page = logged_in_client.get(f"/servers/{sid}/logs").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
