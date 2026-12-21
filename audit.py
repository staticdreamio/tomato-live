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


def replay(rows, caps, orders, claims, expected=None):
    slots, held, winners, ready, first, last = {}, {}, {}, {}, {}, {}
    actual = []
    counts = Counter()
    for o, k, data, t in rows:
        counts[k] += 1
        if k == "READY":
            assert o not in ready
            ready[o] = t
        if k == "offered":
            pair = data["r"], data["slot"]
            assert pair not in slots and o not in held and o not in winners
            assert 1 <= pair[1] <= caps[pair[0]]
            slots[pair] = o
            held[o] = pair
            actual.append([o, *pair])
            first.setdefault(o, t - ready[o])
            counts["peak"] = max(counts["peak"], sum(r == pair[0] for r, n in slots))
        elif k == "assigned":
            assert o not in winners and held[o][0] == data["r"]
            winners[o] = data["r"]
        elif k in ("expired", "CANCELLED", "DELIVERED"):
            if k == "expired":
                assert o not in winners and held[o] == (data["r"], data["slot"])
            if k == "DELIVERED":
                assert o in winners and o in held
            if o in held:
                assert slots.pop(held.pop(o)) == o
        if k in ("PLACED", "ACCEPTED", "READY", "PICKED_UP", "CANCELLED", "DELIVERED"):
            last[o] = k
    assert not held and not slots
    assert sorted(actual) == sorted([o, r, n] for o, r, n, state in claims)
    assert all(state in ("done", "cancelled", "expired") for *_, state in claims)
    assert {o: r for o, r, n, state in claims if state == "done"} == {
        o: r for o, r in winners.items() if last[o] == "DELIVERED"
    }
    assert orders == {o: [state, winners.get(o)] for o, state in last.items()}
    if expected is not None:
        assert expected and expected == winners and set(expected) == set(orders)
        assert counts["DELIVERED"] == len(expected)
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
            claims=d.execute("select o,r,n,state from offers").fetchall(),
            expected=expected,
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


if __name__ == "__main__":
    print(
        "History verified",
        json.dumps(
            replay(**json.loads(Path(sys.argv[1]).read_text()))
            if len(sys.argv) > 1
            else verify()
        ),
    )
