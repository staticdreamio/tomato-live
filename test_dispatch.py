"""Measure supply wake-ups against the real workers in local.py's private cluster."""

import json
import os
import time

import psycopg
import pytest

from simulate import private_target
from test_live import accept, http, move, offers, origin, ping, ready, wait


@pytest.fixture
def probe():
    if not private_target(origin):
        pytest.skip("use python local.py -m pytest")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        if db.info.host != "127.0.0.1" or not db.info.dbname.startswith("run_"):
            pytest.fail("the wake probe requires local.py's private database")
        # Capture even hints consumed faster than an HTTP round trip. These
        # triggers exist only during this test, never in an app migration.
        db.execute("""
            create table wake_probe(r text, action text, at timestamptz);
            create function log_hint() returns trigger language plpgsql as $$
            begin
              insert into wake_probe values(coalesce(new.r,old.r),tg_op,clock_timestamp());
              return null;
            end $$;
            create trigger watch_hint after insert or delete on supply_changes
            for each row execute function log_hint();
        """)
        try:
            yield db
        finally:
            db.execute("""
                drop trigger watch_hint on supply_changes;
                drop function log_hint();
                drop table wake_probe;
            """)


POINT = {"lat": 62, "lng": 12}


def group(n=1):
    # Groups overlap geographically so an unscoped wake is observable.
    batch = (
        http.post(
            "eval/actors",
            json=dict(
                riders=n,
                restaurants=1,
                customers=1,
                near=POINT,
                rider_capacity=1,
                isolated=True,
            ),
        )
        .raise_for_status()
        .json()
    )
    return batch["customers"][0], batch["restaurants"][0], batch["riders"]


def test_supply_wakeup_preserves_queue_age(probe):
    from worker import MAX, WAKE

    customer, shop, (rider,) = group()
    ping(rider, dict(lat=62.1, lng=12)).raise_for_status()
    order = ready(customer, shop, POINT)
    try:
        # Keep the clock adjustment and the new supply invisible to the real
        # workers. An elapsed retry deadline must retain its place in CLAIM.
        with probe.transaction(force_rollback=True):
            due = probe.execute(
                "update jobs set sleeping=true,due=now()-interval '1 second' where o=%s returning due",
                (order["id"],),
            ).fetchone()[0]
            probe.execute(
                "update positions set lat=%s where r=%s", (POINT["lat"], rider["id"])
            )
            assert probe.execute(
                "select 1 from supply_changes where r=%s", (rider["id"],)
            ).fetchone()
            probe.execute(WAKE, (MAX,))
            assert not probe.execute(
                "select 1 from supply_changes where r=%s", (rider["id"],)
            ).fetchone()
            assert (
                probe.execute(
                    "select due from jobs where o=%s", (order["id"],)
                ).fetchone()[0]
                == due
            )
    finally:
        move(order, shop, "CANCELLED").raise_for_status()


def capped_retry(d, targets):
    d.execute("update jobs set wave=30,due=now() where o=any(%s)", (targets,))
    until = time.monotonic() + 5
    while time.monotonic() < until:
        sleeping = d.execute(
            "select count(*) from jobs where o=any(%s) and sleeping and wave=31",
            (targets,),
        ).fetchone()[0]
        if sleeping == len(targets):
            return
        time.sleep(0.02)
    pytest.fail("failed to reach capped retry")


def feed(d, load_ids):
    # Give completed misses a fresh due time, behind all previously due work.
    if load_ids:
        d.execute(
            "update jobs set due=clock_timestamp(),sleeping=false where sleeping and o=any(%s)",
            (load_ids,),
        )


def sample_queue(d, load_ids, watched):
    oldest = 0
    end = time.monotonic() + (4.5 if load_ids else 0.8)
    while time.monotonic() < end:
        feed(d, load_ids)
        age = d.execute(
            """
            select coalesce(extract(epoch from clock_timestamp()-min(due)),0)
            from jobs where o=any(%s) and due<=clock_timestamp()
            """,
            (load_ids + watched,),
        ).fetchone()[0]
        oldest = max(oldest, float(age))
        time.sleep(0.01)
    if load_ids:
        # Check that even the least-served background order made progress.
        assert (
            d.execute(
                "select min(wave) from jobs where o=any(%s)", (load_ids,)
            ).fetchone()[0]
            > 1
        )
    return round(oldest, 4)


def timing(d, start, actor, order):
    queued, consumed, offered = d.execute(
        """
        select min(at) filter(where action='INSERT'),min(at) filter(where action='DELETE'),
         (select created from offers where o=%s and state='pending')
        from wake_probe where r=%s and at>=%s""",
        (order, actor["id"], start),
    ).fetchone()
    assert queued <= consumed <= offered
    return [(at - start).total_seconds() for at in (queued, consumed, offered)]


@pytest.mark.parametrize("busy", [False, True], ids=["idle", "busy"])
def test_supply_wakeup(probe, busy):
    d = probe
    returning, freeing, unrelated, expiry, load = (
        group(),
        group(),
        group(0),
        group(2),
        group(),
    )
    rider = returning[2][0]
    full = freeing[2][0]
    first, second = sorted(expiry[2], key=lambda r: r["id"])
    pending = {}

    def enqueue(actors):
        customer, shop, _ = actors
        order = ready(customer, shop, POINT)
        pending[order["id"]] = shop
        return order["id"]

    def cancel(order):
        move({"id": order}, pending[order], "CANCELLED").raise_for_status()
        del pending[order]

    try:
        ping(rider, dict(lat=62.1, lng=12)).raise_for_status()
        held = enqueue(freeing)
        accept(full, wait(full)[0]).raise_for_status()
        timer = enqueue(expiry)
        assert wait(first)[0]["order_id"] == timer
        targets = [enqueue(g) for g in (returning, freeing, unrelated)]
        capped_retry(d, targets)

        with psycopg.connect(os.environ["DATABASE_URL"]) as writer:
            # A busy position makes each background search take the real 40 ms
            # contention retry. Requeue completed misses with fresh due times.
            # This keeps work arriving without a large pre-existing backlog.
            load_ids = []
            if busy:
                writer.execute(
                    "select r from positions where r=%s for update", (load[2][0]["id"],)
                )
                load_ids = [enqueue(load) for _ in range(8)]

            feed(d, load_ids)
            d.execute(
                """with f as (
                update offers set deadline=clock_timestamp()+interval '0.4 seconds'
                where o=%s and state='pending' returning deadline)
                update jobs set due=f.deadline from f where o=%s""",
                (timer, timer),
            )
            start = d.execute("select clock_timestamp()").fetchone()[0]
            ping(rider, POINT).raise_for_status()
            cancel(held)
            oldest = sample_queue(d, load_ids, targets + [timer])

            # Let a stalled baseline drain too, so it reports the actual delay.
            for actor, order in zip(
                (rider, full, second), [*targets[:2], timer], strict=True
            ):
                assert wait(actor)[0]["order_id"] == order
            assert not offers(first)
            assert d.execute(
                "select wave,sleeping from jobs where o=%s", (targets[2],)
            ).fetchone() == (31, True)
            samples = {
                "return": timing(d, start, rider, targets[0]),
                "release": timing(d, start, full, targets[1]),
            }
            lag = d.execute(
                """
                select b.created-a.deadline from offers a join offers b using(o)
                where a.o=%s and a.state='expired' and b.state='pending'""",
                (timer,),
            ).fetchone()[0]
            print(
                "supply",
                json.dumps(
                    dict(
                        busy=busy,
                        samples=samples,
                        expiry_lag=lag.total_seconds(),
                        oldest_due=oldest,
                    )
                ),
            )
            assert 0 <= lag.total_seconds() < 4
            assert all(offer - hint < 4 for hint, _, offer in samples.values())
    finally:
        for order in list(pending):
            cancel(order)
