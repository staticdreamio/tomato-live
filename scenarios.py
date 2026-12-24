"""Dedicated loopback scenarios. Reuse the same HTTP fixtures as the integration suite."""

import asyncio
import json
import os
from pathlib import Path
import time
import httpx
from audit import percentiles, verify
from test_live import (
    fixture,
    check_delay,
    ready,
    ping,
    wait,
    move,
    accept,
    auth,
    race,
    sql,
    origin,
)


def deliver(o, r, f):
    assert f["order_id"] == o["id"]
    accept(r, f).raise_for_status()
    for state in ("PICKED_UP", "DELIVERED"):
        move(o, r, state).raise_for_status()


def fault():
    p, s, c, _, (a, b) = fixture(41, 2, 1)
    ping(b, dict(lat=41.036, lng=12)).raise_for_status()
    o = ready(c, s, p)
    old = wait(a)[0]
    evidence = []

    def observe(reason, *, assigned=True, expired=True):
        return check_delay(
            c,
            o,
            reason,
            expired=expired,
            rider=b if assigned else None,
            observations=evidence,
        )

    observe("UNKNOWN", assigned=False, expired=False)
    marker = Path(os.environ["RESTART_MARKER"])
    marker.touch()
    for _ in range(100):
        if not marker.exists():
            break
        time.sleep(0.1)
    assert not marker.exists()
    new = wait(b, seconds=36)[0]
    assert accept(a, old).status_code == 409
    observe("OFFER_TIMEOUT", assigned=False)
    accept(b, new).raise_for_status()
    assert observe("UNKNOWN")["eta_seconds"] > 0
    move(o, b, "PICKED_UP").raise_for_status()
    seen = ping(b, dict(lat=41.02, lng=12)).raise_for_status().json()["seen"]
    assert observe("UNKNOWN")["location"]["seen"] == seen
    # Measure a full minute of silence after pickup, independently of the
    # initial 30-second offer clock. The other rider remains online.
    for _ in range(12):
        time.sleep(5)
        ping(a, p).raise_for_status()
    assert observe("STALE_LOCATION")["location"]["seen"] == seen
    ping(b, dict(lat=41.001, lng=12)).raise_for_status()
    assert observe("UNKNOWN")["eta_seconds"] > 0
    move(o, b, "DELIVERED").raise_for_status()
    observe("UNKNOWN")
    return dict(
        injected=["worker restart", "late accept", "silent rider", "reconnect"],
        worker_restarts=1,
        late_409=1,
        stale_recovered=1,
        stream_snapshots=len(evidence),
        observations=evidence,
    ), {o["id"]: b["id"]}


def hotspot():
    p, s, c, _, (r,) = fixture(42, 1, 1)
    q, t, d, _, (z,) = fixture(43, 1, 1)
    orders = race(lambda i: ready(c, s, p), 6)
    by_id = {o["id"]: o for o in orders}
    wait(r)
    start = time.monotonic()
    control = ready(d, t, q)
    deliver(control, z, wait(z)[0])
    control_time = time.monotonic() - start
    assert sql(
        "select count(*) from offers where r=%s and state='pending'", r["id"]
    ) == [(1,)]
    ages = []
    while by_id:
        f = wait(r, seconds=32)[0]
        ages.append(time.monotonic() - start)
        deliver(by_id.pop(f["order_id"]), r, f)
    return dict(control_seconds=control_time, hot_seconds=ages)


async def fanout():
    results = {}
    for i, n in enumerate((1, 25, 100)):
        p, s, c, _, (r,) = fixture(44 + i, 1, 2)
        o = ready(c, s, p)
        f = wait(r)[0]
        accept(r, f).raise_for_status()
        async with httpx.AsyncClient(
            base_url=origin, limits=httpx.Limits(max_connections=120), timeout=20
        ) as client:
            connected = asyncio.Queue()

            async def reader():
                async with client.stream(
                    "GET", "/api/orders/" + o["id"] + "/track", headers=auth(c)
                ) as res:
                    res.raise_for_status()
                    async for line in res.aiter_lines():
                        if line.startswith("data: "):
                            lat = json.loads(line[6:])["location"]["lat"]
                            if lat == target:
                                return time.monotonic()
                            connected.put_nowait(True)
                raise AssertionError("early EOF")

            target = p["lat"] + 0.001
            tasks = [asyncio.create_task(reader()) for _ in range(n)]
            async with asyncio.timeout(35):
                for _ in tasks:
                    await connected.get()
                competing = asyncio.create_task(asyncio.to_thread(ready, c, s, p))
                start = time.monotonic()
                await asyncio.to_thread(
                    lambda: ping(r, dict(lat=target, lng=12)).raise_for_status()
                )
                ack = time.monotonic()
                times = await asyncio.gather(*tasks)
                other = await competing
                deliver(other, r, wait(r)[0])
                deliver(o, r, f)
                results[n] = dict(
                    samples=n,
                    after_ack=percentiles(t - ack for t in times),
                    from_send=percentiles(t - start for t in times),
                )
    return results


def run(mode, output=None):
    start = time.monotonic()
    if mode == "fault":
        result, expected = fault()
        audit = verify(expected, output)
    else:
        result = {"hotspot": hotspot, "fanout": lambda: asyncio.run(fanout())}[mode]()
        audit = verify()
    assert audit["events"]["DELIVERED"] == audit["winners"] > 0
    return dict(mode=mode, elapsed=time.monotonic() - start, result=result, audit=audit)
