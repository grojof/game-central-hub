"""The live console stream (spec server-console "The console is live only on request", "The console
reads only what it needs", "The console copes with any output", "Two sources of output"; design D6,
D7). Streams are made finite for tests through app.state.live."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from markupsafe import escape

from core import i18n, live, runtime
from core.runtime import State
from tests.api.test_live_streams import _events


def _create(client, driver, path):
    path.mkdir(parents=True, exist_ok=True)
    response = client.post("/servers", data={"name": "S", "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


@pytest.fixture
def fast(logged_in_client):
    logged_in_client.app.state.live = {"tick": 0.05, "console_tick": 0.05, "keepalive_every": 0.3,
                                       "max_seconds": 1.0, "console_max_seconds": 60}
    return logged_in_client.app.state.live


@pytest.fixture
def later():
    timers = []

    def schedule(seconds, action):
        timer = threading.Timer(seconds, action)
        timers.append(timer)
        timer.start()
    yield schedule
    for timer in timers:
        timer.cancel()
        timer.join()


@pytest.fixture
def ensh(logged_in_client, tmp_path):
    install = tmp_path / "ensh"
    sid = _create(logged_in_client, "enshrouded", install)
    (install / "logs").mkdir()
    return sid, install / "logs" / "enshrouded_server.log"


def _append(path: Path, data: bytes):
    with open(path, "ab") as handle:
        handle.write(data)


def _lines(found) -> list[list]:
    """Every ``[level, text]`` of the ``lines`` events, in order."""
    return [line for event, data in found if event == "lines" for line in json.loads(data)["lines"]]


def _stream(client, sid, **params):
    return _events(client.get(f"/servers/{sid}/console/stream", params=params).text)


def test_going_live_sends_the_last_lines_then_each_new_one(logged_in_client, fast, ensh, later):
    # Scenario: Going live
    sid, log = ensh
    log.write_bytes(b"".join(b"old %d\n" % i for i in range(1000)))
    later(0.3, lambda: _append(log, b"LogNet: Error: lost\nfresh line\n"))
    lines = _lines(_stream(logged_in_client, sid, source="game"))
    texts = [text for _, text in lines]
    assert texts[-2:] == ["LogNet: Error: lost", "fresh line"] and "old 999" in texts
    assert "old 0" not in texts                                   # the last lines, not the whole file
    assert ["error", "LogNet: Error: lost"] in lines


def test_before_the_first_start_it_says_when_the_output_appears(logged_in_client, fast, ensh, later):
    # Scenario: No output yet (and the file then appears)
    sid, log = ensh
    later(0.4, lambda: log.write_bytes(b"first ever line\n"))
    found = _stream(logged_in_client, sid, source="game")
    assert found[0] == ("missing", i18n.t("en", "console.not_yet"))
    assert [text for _, text in _lines(found)] == ["first ever line"]


def test_a_burst_is_marked_as_skipped(logged_in_client, fast, ensh, later):
    # Scenario: Burst of output
    sid, log = ensh
    log.write_bytes(b"start\n")
    later(0.3, lambda: _append(log, (b"x" * 99 + b"\n") * 30_000 + b"after the burst\n"))
    found = [json.loads(data) for event, data in _stream(logged_in_client, sid, source="game") if event == "lines"]
    # The skip may be split over two reads when the stream reads while the burst is being written.
    assert sum(chunk["skipped"] for chunk in found) > 2_000_000
    assert found[-1]["lines"][-1] == ["info", "after the burst"]


def test_a_replaced_log_is_followed_from_its_start(logged_in_client, fast, ensh, later):
    # Scenario: Log rotated
    sid, log = ensh
    log.write_bytes(b"old life\n" * 50)

    def rotate():
        fresh = log.with_name("fresh.tmp")
        fresh.write_bytes(b"new 1\nnew 2\n")
        log.unlink()
        fresh.rename(log)
    later(0.3, rotate)
    assert [text for _, text in _lines(_stream(logged_in_client, sid, source="game"))][-2:] == ["new 1", "new 2"]


def test_the_console_output_of_a_generic_server(logged_in_client, fast, tmp_path, later):
    # Scenario: Generic server
    sid = _create(logged_in_client, "generic", tmp_path / "gen")
    folder = Path(logged_in_client.app.state.config["paths"]["data"]) / "runs" / str(sid)
    folder.mkdir(parents=True)
    console = folder / "20261129-100000.console.log"
    console.write_bytes(b"booting\n")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(console))
    later(0.3, lambda: _append(console, b"ready\n"))
    assert [text for _, text in _lines(_stream(logged_in_client, sid))] == ["booting", "ready"]


def test_a_new_run_switches_to_its_console_file(logged_in_client, fast, tmp_path, later):
    sid = _create(logged_in_client, "generic", tmp_path / "gen2")
    folder = Path(logged_in_client.app.state.config["paths"]["data"]) / "runs" / str(sid)
    folder.mkdir(parents=True)
    first = folder / "20261129-100000.console.log"
    first.write_bytes(b"first run\n")
    runtime.get_runtime(sid, initial=State.STOPPED)
    runtime.update_fields(sid, console_log=str(first))

    def new_run():
        second = folder / "20261129-110000.console.log"
        second.write_bytes(b"second run line\n")
        runtime.update_fields(sid, console_log=str(second))
    later(0.3, new_run)
    assert [text for _, text in _lines(_stream(logged_in_client, sid))] == ["first run", "second run line"]


def test_the_time_cap_pauses_the_console(logged_in_client, fast, ensh):
    sid, log = ensh
    log.write_bytes(b"line\n")
    fast.update({"console_max_seconds": 0.3, "max_seconds": 5.0})
    found = _stream(logged_in_client, sid, source="game")
    assert found[-1] == ("paused", "limit")


def test_another_source_is_refused(logged_in_client, fast, tmp_path):
    sid = _create(logged_in_client, "generic", tmp_path / "gen3")
    for source in ("game", "../../etc", "C:/Windows/win.ini"):
        assert logged_in_client.get(f"/servers/{sid}/console/stream", params={"source": source}).status_code == 422


def test_the_same_rules_as_the_other_streams(logged_in_client, fast, ensh, monkeypatch):
    sid, _ = ensh
    assert logged_in_client.get("/servers/999/console/stream").status_code == 404
    monkeypatch.setattr(live, "registry", live.LiveRegistry(per_session=1, total=0))
    assert logged_in_client.get(f"/servers/{sid}/console/stream").status_code == 503
    logged_in_client.cookies.clear()                                   # no session any more
    assert logged_in_client.get(f"/servers/{sid}/console/stream", follow_redirects=False).status_code == 401


def test_lines_are_text_not_html(logged_in_client, fast, ensh):
    sid, log = ensh
    log.write_bytes(b"<img src=x onerror=alert(1)>\n")
    found = _stream(logged_in_client, sid, source="game")
    assert _lines(found) == [["info", "<img src=x onerror=alert(1)>"]]      # JSON text; the page inserts text nodes
    assert str(escape("<img")) not in "".join(data for _, data in found)


def test_nobody_watching_means_no_file_is_read(logged_in_client, fast, ensh, monkeypatch, later):
    # Scenario: Nobody watching (the page and its status stream are open, the console is not live)
    from core import tail
    sid, log = ensh
    log.write_bytes(b"start\n")
    opened = []
    real = tail._open
    monkeypatch.setattr(tail, "_open", lambda path: (opened.append(str(path)), real(path))[1])
    for delay in (0.1, 0.3, 0.5, 0.7, 0.9):
        later(delay, lambda: _append(log, b"the game keeps writing\n"))
    assert logged_in_client.get(f"/servers/{sid}").status_code == 200
    assert logged_in_client.get(f"/servers/{sid}/events").status_code == 200     # a whole finite stream
    assert opened == []
    # Control: going live does read it.
    _stream(logged_in_client, sid, source="game")
    assert opened and all(Path(p) == log for p in opened)
