"""The bound on open live connections (spec live-updates "Live connections cannot hold the
service", scenario "Too many connections"; design D4)."""

from __future__ import annotations

import asyncio

from core.live import LiveRegistry


def test_a_session_gets_its_limit_and_no_more():
    registry = LiveRegistry(per_session=4, total=32)
    slots = [registry.acquire("alice") for _ in range(4)]
    assert all(slots) and registry.acquire("alice") is None
    assert registry.acquire("bob") is not None          # another session is not affected


def test_the_total_limit_applies_across_sessions():
    registry = LiveRegistry(per_session=4, total=5)
    held = [registry.acquire(f"user-{i}") for i in range(5)]
    assert all(held) and registry.acquire("someone-else") is None
    held[0].release()
    assert registry.acquire("someone-else") is not None


def test_releasing_twice_counts_once():
    registry = LiveRegistry(per_session=1, total=2)
    slot = registry.acquire("alice")
    slot.release()
    slot.release()
    assert registry.open_count() == 0 and registry.acquire("alice") is not None
    assert registry.open_count() == 1


def test_a_cancelled_stream_releases_its_slot():
    registry = LiveRegistry(per_session=1, total=1)

    async def stream():
        with registry.acquire("alice"):
            await asyncio.Event().wait()            # an open stream waiting for events

    async def main():
        task = asyncio.create_task(stream())
        await asyncio.sleep(0)
        assert registry.open_count() == 1
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return registry.open_count()

    assert asyncio.run(main()) == 0
