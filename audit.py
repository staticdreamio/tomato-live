"""Reconcile ordered events with persistent rows in an isolated run."""

import json
import os
import sys
from pathlib import Path
from collections import Counter

import psycopg


def percentiles(values):
    values = sorted(values)
    return {
        str(p): values[int((len(values) - 1) * p / 100)] if values else None
        for p in (50, 95, 99)
    }


def replay(
    rows, caps, orders, claims, expected=None, receipts=None, expired_deadlines=None
):
    """Replay lifecycle and occupancy in event sequence order.

    Old exported traces have four-field claims and no receipt IDs. New
    traces carry immutable offer IDs, one payment row and a paid flag.
    """
    if not __debug__:
        raise RuntimeError("Audit requires Python assertions. Remove -O.")
    slots, held, winners, ready, first, last = {}, {}, {}, {}, {}, {}
    paid = set()
    identified = receipts is not None
    actual = []
    ids = set()
    expired_ids = set()
    counts = Counter()
    for o, k, data, t in rows:
        state = last.get(o)
        counts[k] += 1
        if k == "PLACED":
            assert state is None
            last[o] = k
        elif k == "paid":
            assert state == "PLACED" and o not in paid
            paid.add(o)
        elif k in ("ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"):
            assert data.get("previous", state) == state
            if k == "CANCELLED":
                assert state in ("PLACED", "ACCEPTED", "READY")
            else:
                assert (
                    o in paid
                    and state
                    == {
                        "ACCEPTED": "PLACED",
                        "READY": "ACCEPTED",
                        "PICKED_UP": "READY",
                        "DELIVERED": "PICKED_UP",
                    }[k]
                )
            if k in ("PICKED_UP", "DELIVERED"):
                assert o in winners and o in held
            if k == "READY":
                ready[o] = t
            last[o] = k
        elif k == "offered":
            assert state == "READY" and o not in held and o not in winners
            pair = data["r"], data["slot"]
            assert pair not in slots and 1 <= pair[1] <= caps[pair[0]]
            offer_id = data.get("offer_id")
            if identified:
                assert offer_id and offer_id not in ids
                ids.add(offer_id)
            held[o] = (pair, offer_id)
            slots[pair] = o
            first.setdefault(o, t - ready[o])
            counts["peak"] = max(counts["peak"], sum(r == pair[0] for r, n in slots))
        elif k == "assigned":
            assert state == "READY" and o in held and o not in winners
            assert held[o][0][0] == data["r"] and held[o][1] == data.get("offer_id")
            winners[o] = data["r"]
        elif k == "expired":
            assert state == "READY" and o not in winners and o in held
            assert held[o][0] == (data["r"], data["slot"])
            if expired_deadlines is not None:
                offer_id = data["offer_id"]
                assert (
                    offer_id in expired_deadlines
                    and ready[o] <= expired_deadlines[offer_id] <= t
                )
                expired_ids.add(offer_id)
        elif k == "no_candidate":
            assert state == "READY" and o not in held and o not in winners
        else:
            assert k == "obsolete_job" and (state == "CANCELLED" or o in winners)
        if k in ("expired", "DELIVERED", "CANCELLED"):
            if o not in held:
                assert k == "CANCELLED" and data.get("offer_id") is None
                continue
            pair, offer_id = held.pop(o)
            assert offer_id == data.get("offer_id") and slots.pop(pair) == o
            release = {
                "expired": "expired",
                "DELIVERED": "done",
                "CANCELLED": "cancelled",
            }[k]
            actual.append([o, *pair, release] + ([offer_id] if identified else []))
    assert not held and not slots
    if expired_deadlines is not None:
        assert set(expired_deadlines) == expired_ids
    assert sorted(actual) == sorted(list(row) for row in claims)
    assert orders == {o: [state, winners.get(o)] for o, state in last.items()}
    if identified:
        assert sorted(paid) == sorted(receipts["events"]) == sorted(receipts["flags"])
    if expected is not None:
        assert expected and expected == winners and set(expected) == set(orders)
        assert all(state == "DELIVERED" for state in last.values())
    return dict(
        events=dict(counts),
        winners=len(winners),
        unique_offered=len(first),
        unoffered=len(ready) - len(first),
        server_seconds=percentiles(first.values()),
        remaining=len(held),
    )


def verify(expected=None, output=None):
    with psycopg.connect(os.environ["DATABASE_URL"]) as d:
        d.execute("set transaction isolation level repeatable read read only")
        trace = dict(
            rows=d.execute(
                "select o,kind,detail,extract(epoch from at)::float8 from events order by seq"
            ).fetchall(),
            caps=dict(d.execute("select id,capacity from actors where role='rider'")),
            orders={
                o: [s, r] for o, s, r in d.execute("select id,status,rider from orders")
            },
            claims=d.execute("select o,r,n,state,id from offers").fetchall(),
            receipts=dict(
                events=[o for (o,) in d.execute("select o from payments")],
                flags=[o for (o,) in d.execute("select id from orders where paid")],
            ),
            expected=expected,
        )
        if output and any(row[3] == "expired" for row in trace["claims"]):
            # An expiry event must follow the deadline. Assignment events
            # come after the locked decision and cannot date that decision.
            trace["expired_deadlines"] = dict(
                d.execute(
                    "select id,extract(epoch from deadline)::float8 from offers where state='expired'"
                )
            )
        report = replay(**trace)
        report["postgres"] = d.info.server_version
        report["reassignment_seconds"] = percentiles(
            row[0]
            for row in d.execute("""
        select extract(epoch from next_time-deadline)::float8 from
        (select state,deadline,lead(created) over(partition by o order by created) next_time from offers) q
        where state='expired' and next_time is not null""")
        )
        if output:
            # Only synthetic run IDs and reservation data. Remove actor details.
            for _, _, detail, _ in trace["rows"]:
                detail.pop("actor", None)
            Path(output).with_suffix(".trace.json").write_text(json.dumps(trace))
        return report


def replay_export(trace):
    if not trace.get("orders") or not trace.get("rows"):
        raise ValueError("Empty workload trace")
    if not trace.get("expected"):
        raise ValueError("No expected assignment map")
    if "receipts" in trace and any(row[1] == "expired" for row in trace["rows"]):
        if not trace.get("expired_deadlines"):
            raise ValueError("Missing expiry deadlines")
    return replay(**trace)


if __name__ == "__main__":
    print(
        "History verified",
        json.dumps(
            replay_export(json.loads(Path(sys.argv[1]).read_text()))
            if len(sys.argv) > 1
            else verify()
        ),
    )
