"""Deterministic checks for the workload client and its private replay format."""

import asyncio
import json
from pathlib import Path

import pytest

from audit import replay_export
from simulate import RequestBudget, first_ping


def test_ping_phases():
    phases = [first_ping(i, 100, 0.5, False) for i in range(100)]
    assert all(
        start <= value < start + 0.05
        for start, value in zip((i / 20 for i in range(100)), phases, strict=True)
    )
    assert first_ping(99, 100, 0.5, True) == 0.5


def test_polls_leave_room_for_updates():
    async def check():
        budget = RequestBudget()
        started = asyncio.Queue()
        release = asyncio.Event()

        async def poll():
            async with budget.request("poll"):
                started.put_nowait(True)
                await release.wait()

        async with asyncio.timeout(3), asyncio.TaskGroup() as tasks:
            for _ in range(100):
                tasks.create_task(poll())
            for _ in range(budget.polls):
                await started.get()
            # Requests at the back of the poll queue cannot occupy a connection.
            async with budget.request("READY"), budget.request("location"):
                assert started.empty()
            release.set()
        report = budget.report()
        assert report["poll"]["calls"] == 100
        assert report["poll"]["queue_seconds"]["95"] > 0
        assert report["location"]["calls"] == report["READY"]["calls"] == 1

    asyncio.run(check())


@pytest.mark.parametrize(
    "damage", ["winner", "release", "expired_id", "deadline", "missing_clock"]
)
def test_fault_trace(damage):
    path = Path(__file__).parent / "docs" / "evidence" / "fault" / "timeout.trace.json"
    trace = json.loads(path.read_text())
    report = replay_export(trace)
    assert report["events"]["expired"] == report["winners"] == 1
    assert report["events"]["offered"] == 2 and report["remaining"] == 0
    expired = next(row for row in trace["rows"] if row[1] == "expired")
    oid, _, info, at = expired
    winner = trace["expected"][oid]
    assert winner != info["r"]
    if damage == "winner":
        trace["expected"][oid] = info["r"]
    elif damage == "release":
        next(row for row in trace["claims"] if row[3] == "expired")[3] = "done"
    elif damage == "expired_id":
        info["offer_id"] = next(row[4] for row in trace["claims"] if row[3] == "done")
    elif damage == "deadline":
        trace["expired_deadlines"][info["offer_id"]] = at + 1
    else:
        del trace["expired_deadlines"]
    with pytest.raises((AssertionError, ValueError)):
        replay_export(trace)
