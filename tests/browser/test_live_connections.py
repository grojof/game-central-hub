"""Live connections against the real panel process: closed ones give their slot back, and stopping
the service does not wait for open pages (spec live-updates "Live connections cannot hold the
service"; design D4, D5)."""

from __future__ import annotations

import signal
import time

import httpx2 as httpx
import pytest

from tests.helpers import wait_until


def _open(panel, sid):
    """An open live stream on its own connection, with the first event read."""
    client = httpx.Client(base_url=panel.url, cookies=panel.http.cookies, timeout=30)
    stream = client.stream("GET", f"/servers/{sid}/events")
    response = stream.__enter__()
    chunks = response.iter_bytes() if response.status_code == 200 else None
    if chunks is not None:
        next(chunks)
    return client, stream, response, chunks


def _close(opened):
    client, stream, _, _ = opened
    stream.__exit__(None, None, None)
    client.close()


@pytest.mark.parametrize("limit", [4])
def test_closed_connections_give_their_slot_back(panel, limit):
    # Scenarios: Too many connections; Browser closed
    sid = panel.create_mock_server("Slots")
    held = [_open(panel, sid) for _ in range(limit)]
    assert all(opened[2].status_code == 200 for opened in held)
    extra = _open(panel, sid)
    assert extra[2].status_code == 503
    _close(extra)
    for opened in held:
        _close(opened)

    def all_fit_again() -> bool:
        trial = [_open(panel, sid) for _ in range(limit)]
        codes = [opened[2].status_code for opened in trial]
        for opened in trial:
            _close(opened)
        return codes == [200] * limit
    wait_until(all_fit_again, timeout=15, interval=0.5, message="the closed streams to free their slots")


def test_the_service_stops_promptly_with_a_page_open(panel):
    # Scenario: Service stops with pages open (WinSW stops the service with a console control event)
    sid = panel.create_mock_server("Stopping")
    opened = _open(panel, sid)
    assert opened[2].status_code == 200
    started = time.monotonic()
    panel.process.send_signal(signal.CTRL_BREAK_EVENT)
    panel.process.wait(timeout=15)
    assert time.monotonic() - started < 10
    try:
        _close(opened)
    except httpx.HTTPError:
        pass
