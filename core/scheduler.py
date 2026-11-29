"""The panel's schedule: when each server's nightly maintenance is due (change unattended-servers D4).

Times are the server's local wall clock without a zone: a slot is "today at HH:MM" as the clock
shows it. That keeps daylight saving simple: a slot inside the skipped hour is due at the first
tick after it (it is still within its window), and a slot inside the repeated hour does not run
twice, since the slot it ran for is stored in ``last_maintenance_at``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Callable

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=1)       # a maintenance missed by up to this much still runs
_TIME = re.compile(r"(\d{1,2}):(\d{2})")


def parse_time(text) -> tuple[int, int] | None:
    """``HH:MM`` (00:00 to 23:59) as (hour, minute); None if it is not a valid time of day."""
    if not isinstance(text, str):
        return None
    match = _TIME.fullmatch(text.strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    return (hour, minute) if hour < 24 and minute < 60 else None


def _last(server: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(server["last_maintenance_at"]) if server.get("last_maintenance_at") else None
    except ValueError:
        return None


def _slots(server: dict, now: datetime) -> list[datetime]:
    """Yesterday's and today's slots (a late slot's window can reach past midnight)."""
    parsed = parse_time(server.get("maintenance_time"))
    if not server.get("maintenance_enabled") or parsed is None:
        return []
    today = now.replace(hour=parsed[0], minute=parsed[1], second=0, microsecond=0)
    return [today - timedelta(days=1), today]


def due(server: dict, now: datetime) -> datetime | None:
    """The slot whose maintenance should run now, or None."""
    last = _last(server)
    for slot in _slots(server, now):
        if slot <= now < slot + WINDOW and (last is None or last < slot):
            return slot
    return None


def settled(server: dict, now: datetime) -> str | None:
    """``last_maintenance_at`` once the operator saves new settings at ``now``: the latest slot
    already past counts as handled, so saving a time earlier than now (or turning the maintenance
    on) never stops a game at once; it runs at the next slot."""
    past = [slot for slot in _slots(server, now) if slot <= now]
    last = _last(server)
    if not past or (last is not None and last >= past[-1]):
        return server.get("last_maintenance_at")
    return past[-1].isoformat()


def next_run(server: dict, now: datetime) -> datetime | None:
    """When the maintenance runs next: a slot that is due now, else the next one on the clock."""
    slots = _slots(server, now)
    if not slots:
        return None
    pending = due(server, now)
    if pending is not None:
        return pending
    today = slots[1]
    return today if now < today else today + timedelta(days=1)


# --- The loop (started by the panel's lifespan) -----------------------------------------------

TICK_S = 30


async def run(get_config: Callable[[], dict], driver_for: Callable[[dict], Any],
              clock: Callable[[], datetime] = datetime.now, tick_s: float = TICK_S) -> None:
    """Every ``tick_s``, run the maintenances that are due, the panel's daily update check (change
    panel-updates D3) and one due game update check (change game-updates-and-disk D2), in a thread,
    until cancelled. A failure of one never stops the others."""
    from core import game_updates, maintenance, updates      # they use this module's pure functions

    while True:
        now = clock()
        try:
            await asyncio.to_thread(maintenance.run_due, now, get_config(), driver_for)
        except Exception:
            logger.exception("The scheduled maintenance check failed")
        try:
            await asyncio.to_thread(updates.check_if_due, now, get_config())
        except Exception:
            logger.exception("The daily update check failed")
        try:
            await asyncio.to_thread(game_updates.check_one_due, now, get_config(), driver_for)
        except Exception:
            logger.exception("The daily game update check failed")
        await asyncio.sleep(tick_s)
