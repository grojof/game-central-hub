"""The live streams of the dashboard and the server page (spec live-updates; panel-auth "Access
requires a session"; design D2, D4). Streams are made finite for tests through app.state.live."""

from __future__ import annotations

import threading

import psutil
import pytest

import database
from core import jobs, live, messages, runtime
from core.runtime import State


def _create(client, name, driver, path):
    path.mkdir(parents=True, exist_ok=True)
    response = client.post("/servers", data={"name": name, "driver_name": driver, "install_path": str(path)},
                           follow_redirects=False)
    return int(response.headers["location"].rsplit("/", 1)[1])


def _events(body: str) -> list[tuple[str, str]]:
    """``(event, data)`` of each SSE block; comments (keep-alives) come as ``(":", text)``."""
    found = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event, data, comments = "message", [], []
        for line in block.split("\n"):
            if line.startswith(":"):
                comments.append(line[1:].strip())
            elif line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].removeprefix(" "))
        if data or event != "message":
            found.append((event, "\n".join(data)))
        found.extend((":", c) for c in comments)
    return found


@pytest.fixture
def fast(logged_in_client):
    """Short timings: 50 ms checks, the stream ends after ``max_seconds``."""
    logged_in_client.app.state.live = {"tick": 0.05, "figures_every": 0.5, "keepalive_every": 0.3,
                                       "max_seconds": 1.2}
    return logged_in_client.app.state.live


@pytest.fixture
def server(logged_in_client, tmp_path):
    sid = _create(logged_in_client, "Live", "generic", tmp_path / "live")
    runtime.get_runtime(sid, initial=State.STOPPED)
    return sid


@pytest.fixture
def later():
    """Run an action after a delay while the stream is open; never after the test ends."""
    timers = []

    def schedule(seconds, action):
        timer = threading.Timer(seconds, action)
        timers.append(timer)
        timer.start()
    yield schedule
    for timer in timers:
        timer.cancel()
        timer.join()


def test_the_first_snapshot_comes_at_once(logged_in_client, fast, server):
    response = logged_in_client.get(f"/servers/{server}/events")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    first = _events(response.text)[0]
    assert first[0] == "status" and 'data-state="stopped"' in first[1]


def test_nothing_changes_means_only_keepalives(logged_in_client, fast, server):
    # Scenario: Nothing changes
    found = _events(logged_in_client.get(f"/servers/{server}/events").text)
    assert [e for e, _ in found if e == "status"] == ["status"]          # the snapshot, then nothing
    assert sum(1 for e, _ in found if e == ":") >= 2


def test_a_change_from_outside_the_page_arrives(logged_in_client, fast, server, later):
    # Scenario: Started from another browser (the state changed in the database while connected)
    later(0.4, lambda: runtime.transition(server, State.STARTING))
    statuses = [d for e, d in _events(logged_in_client.get(f"/servers/{server}/events").text) if e == "status"]
    assert len(statuses) == 2 and 'data-state="starting"' in statuses[1]


def test_figures_of_a_running_game_at_most_every_interval(logged_in_client, fast, server):
    # Scenario: Figures of a running game (this test process stands for the game)
    me = psutil.Process()
    runtime.transition(server, State.STARTING)
    runtime.transition(server, State.RUNNING, pid=me.pid, pid_create_time=me.create_time(), exe=me.exe())
    fast["max_seconds"] = 3.0
    burn = threading.Thread(target=lambda: sum(i * i for i in range(3_000_000)))
    burn.start()
    statuses = [d for e, d in _events(logged_in_client.get(f"/servers/{server}/events").text) if e == "status"]
    burn.join()
    assert 1 <= len(statuses) <= 3.0 / fast["figures_every"] + 1
    assert all(a != b for a, b in zip(statuses, statuses[1:]))          # never the same update twice in a row


def test_the_install_job_arrives_with_its_progress_and_result(logged_in_client, fast, tmp_path, later):
    # Scenario: Install progress from the command line
    sid = _create(logged_in_client, "Installing", "enshrouded", tmp_path / "inst")
    job = jobs.create_job(sid, "install", owner_kind="cli")
    jobs.start_job(job["id"])
    fast["max_seconds"] = 1.5
    fast["figures_every"] = 60.0          # a job change is never held back like the figures
    later(0.3, lambda: jobs.update_progress(job["id"], phase="downloading", progress=42.0, force=True))
    later(0.8, lambda: jobs.finish_job(job["id"], "succeeded", messages.message("job.succeeded.installed")))
    found = [d for e, d in _events(logged_in_client.get(f"/servers/{sid}/events").text) if e == "job"]
    assert 'data-job-status="running"' in found[0]
    assert any("42" in d for d in found) and 'data-job-status="succeeded"' in found[-1]
    assert len(found) == 3                # running, 42 %, succeeded: each change once
    assert all("hx-get" not in d for d in found)              # the stream updates it; it does not poll


def test_the_dashboard_stream_has_one_event_per_card(logged_in_client, fast, tmp_path, later):
    first = _create(logged_in_client, "One", "generic", tmp_path / "one")
    second = _create(logged_in_client, "Two", "generic", tmp_path / "two")
    later(0.4, lambda: (runtime.get_runtime(second, initial=State.STOPPED),
                         runtime.transition(second, State.STARTING)))
    found = _events(logged_in_client.get("/events").text)
    names = [e for e, _ in found if e.startswith("card-")]
    assert names.count(f"card-{first}") == 1 and names.count(f"card-{second}") == 2
    assert 'data-state="starting"' in [d for e, d in found if e == f"card-{second}"][-1]


def test_no_session_is_refused_before_anything_is_sent(app_client, tmp_path):
    # Scenarios: No session; Live connection without a session
    for url in ("/events", "/servers/1/events"):
        response = app_client.get(url, follow_redirects=False)
        assert response.status_code == 401 and response.text == ""


def test_an_unknown_server_is_refused(logged_in_client, fast):
    # Scenario: Unknown server
    assert logged_in_client.get("/servers/999/events").status_code == 404


def test_above_the_limit_the_answer_is_503_and_slots_come_back(logged_in_client, fast, server, monkeypatch):
    # Scenario: Too many connections
    monkeypatch.setattr(live, "registry", live.LiveRegistry(per_session=1, total=1))
    held = live.registry.acquire("someone else")
    assert logged_in_client.get(f"/servers/{server}/events").status_code == 503
    held.release()
    assert logged_in_client.get(f"/servers/{server}/events").status_code == 200
    assert live.registry.open_count() == 0                    # the finished stream gave its slot back


def test_the_stream_ends_when_the_session_is_revoked(logged_in_client, fast, server, later):
    # Scenario: Session ends while connected (password changed from another browser)
    admin = database.get_user_by_username_sync("admin")
    fast["max_seconds"] = 5.0
    later(0.3, lambda: database.change_user_password_sync(admin["id"], admin["hashed_password"]))
    found = _events(logged_in_client.get(f"/servers/{server}/events").text)
    assert found[-1][0] == "session"
