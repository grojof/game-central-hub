"""Live streams: state, figures and install progress as they change (spec live-updates), and the
console that follows a server's output on request (spec server-console). Design D1-D7.

Every stream checks the stored state on a short tick and sends an event only when what the page
shows would change. It holds a slot of core.live.registry while open, re-checks the session at each
keep-alive, and ends when the client goes away (uvicorn cancels it at shutdown, run.py D5).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import AsyncIterator, Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.sse import KEEPALIVE_COMMENT, format_sse_event
from starlette.background import BackgroundTask

import database
from auth_utils import session_user
from core import console, i18n, jobs, live, messages, process_stats, server_service, tail
from core.driver_loader import get_driver
from core.server_service import Refused
from core.web import request_language, templates
from routers.servers import _controls_fragment, _install_progress

router = APIRouter()

DEFAULTS = {"tick": 1.0, "figures_every": 5.0, "keepalive_every": 15.0, "max_seconds": None,
            "console_tick": 0.5, "console_max_seconds": 30 * 60}
CONSOLE_FIRST_LINES = 200
ENDING = {"paused"}          # events after which the stream ends
HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
Events = list[tuple[str, str]]


def _settings(request: Request) -> dict:
    """The timings; tests shorten them through ``app.state.live``."""
    return {**DEFAULTS, **getattr(request.app.state, "live", {})}


def _session_key(request: Request) -> str:
    return hashlib.sha256((request.cookies.get("session") or "").encode()).hexdigest()[:16]


def _stream(request: Request, produce: Callable[[], Awaitable[Events | None]], tick: float | None = None) -> Response:
    """A ``text/event-stream`` response calling ``produce`` every tick; ``None`` from it ends the
    stream. 503 when the live connection limits are reached."""
    slot = live.registry.acquire(_session_key(request))
    if slot is None:
        return Response(status_code=503, headers={"Retry-After": "30"})
    settings = _settings(request)
    if tick is not None:
        settings["tick"] = tick
    cookie = request.cookies.get("session")

    async def body() -> AsyncIterator[bytes]:
        with slot:
            started = last_keepalive = time.monotonic()
            while True:
                events = await produce()
                if events is None:
                    return
                for event, data in events:
                    yield format_sse_event(event=event, data_str=data)
                if any(event in ENDING for event, _ in events):
                    return
                now = time.monotonic()
                if settings["max_seconds"] is not None and now - started >= settings["max_seconds"]:
                    return
                if now - last_keepalive >= settings["keepalive_every"]:
                    last_keepalive = now
                    if not await session_user(cookie):
                        yield format_sse_event(event="session", data_str="ended")
                        return
                    yield KEEPALIVE_COMMENT
                if await request.is_disconnected():
                    return
                await asyncio.sleep(settings["tick"])

    # The slot is released when the body ends; the background task covers a body never started.
    return StreamingResponse(body(), media_type="text/event-stream", headers=HEADERS,
                             background=BackgroundTask(slot.release))


class _Throttle:
    """Send a fragment when its state changes at once; when only its figures change, at most every
    ``figures_every`` seconds (spec "Only changes are sent")."""

    def __init__(self, figures_every: float):
        self.figures_every = figures_every
        self.last: dict[str, tuple[object, str, float]] = {}

    def due(self, name: str, key: object, html: str) -> bool:
        previous = self.last.get(name)
        now = time.monotonic()
        if previous is not None:
            old_key, old_html, sent_at = previous
            if html == old_html or (key == old_key and now - sent_at < self.figures_every):
                return False
        self.last[name] = (key, html, now)
        return True


def _job_of(server_id: int) -> dict | None:
    return jobs.active_job(server_id) or jobs.last_job(server_id)


@router.get("/servers/{instance_id}/events")
async def server_events(request: Request, instance_id: int):
    """The server page: ``status`` (state, next step, figures) and ``job`` (install progress)."""
    if await database.get_instance(instance_id) is None:
        return Response(status_code=404)
    throttle = _Throttle(_settings(request)["figures_every"])

    def snapshot() -> Events | None:
        inst = database.get_instance_sync(instance_id)
        if inst is None:
            return None
        row = server_service.runtime_row(inst, get_driver(inst["driver_name"]))
        events = []
        status = _controls_fragment(request, row)
        if throttle.due("status", (row["state"], str(row.get("last_reason"))), status):
            events.append(("status", status))
        job = _job_of(instance_id)
        if job is not None:
            progress = _install_progress(request, instance_id, job, polling=False)
            if throttle.due("job", progress, progress):      # every job change is sent at once
                events.append(("job", progress))
        return events

    return _stream(request, lambda: asyncio.to_thread(snapshot))


@router.get("/events")
async def dashboard_events(request: Request):
    """The dashboard: ``card-<id>`` with each server's state, next step and figures."""
    throttle = _Throttle(_settings(request)["figures_every"])

    def snapshot() -> Events:
        events = []
        for inst in database.list_instances_sync():
            row = server_service.runtime_row(inst, get_driver(inst["driver_name"]))
            card = {"id": inst["id"], "state": row["state"], "figures": process_stats.figures(row)}
            html = templates.get_template("partials/server_live.html").render(request=request, live=card)
            if throttle.due(f"card-{inst['id']}", row["state"], html):
                events.append((f"card-{inst['id']}", html))
        return events

    return _stream(request, lambda: asyncio.to_thread(snapshot))


def _lines_event(lines: list[str], skipped: int = 0, partial: bool = False) -> tuple[str, str]:
    """Lines as JSON text with their level; the page inserts them as text, never as HTML."""
    return "lines", json.dumps({"lines": [[tail.level(line), line] for line in lines], "skipped": skipped,
                                "partial": partial}, ensure_ascii=False)


@router.get("/servers/{instance_id}/console/stream")
async def console_stream(request: Request, instance_id: int, source: str | None = None):
    """Follow a server's output while the operator keeps the console live (spec server-console):
    the last lines first, then only what is appended, read every 0.5 s; ``missing`` until the file
    exists; ``paused`` with reason ``limit`` after the time cap."""
    inst = await database.get_instance(instance_id)
    if inst is None:
        return Response(status_code=404)
    driver = get_driver(inst["driver_name"])
    try:
        chosen = console.choose(source, driver, inst["install_path"])
    except console.UnknownSource:
        raise Refused(messages.message("console.unknown_source"), status=422) from None
    settings = _settings(request)
    data_dir = request.app.state.config["paths"]["data"]
    missing_text = i18n.t(request_language(request), "console.not_yet")
    state = {"follower": None, "missing_sent": False, "started": time.monotonic(), "paused": False}

    def step() -> Events | None:
        if state["paused"]:
            return None
        if time.monotonic() - state["started"] >= settings["console_max_seconds"]:
            state["paused"] = True
            return [("paused", "limit")]
        current = database.get_instance_sync(instance_id)
        if current is None:
            return None
        row = server_service.runtime_row(current, driver)
        path = console.path_of(chosen, current, driver, row, data_dir)
        follower = state["follower"]
        if path is None or not path.is_file():
            if follower is None and not state["missing_sent"]:
                state["missing_sent"] = True
                return [("missing", missing_text)]
            if follower is None:
                return []
        if follower is None or follower.path != path:
            first_time = follower is None and not state["missing_sent"]
            # Follow from now before reading the last lines: a line written in between may show
            # twice, never be lost.
            state["follower"] = tail.Follower(path, start="end" if first_time else "start")
            if first_time:
                last = tail.last_lines(path, CONSOLE_FIRST_LINES)
                return [_lines_event(last.lines, partial=last.earlier_not_loaded)] if last and last.lines else []
        chunk = state["follower"].read()
        if chunk.lines or chunk.skipped:
            return [_lines_event(chunk.lines, chunk.skipped)]
        return []

    return _stream(request, lambda: asyncio.to_thread(step), tick=settings["console_tick"])
