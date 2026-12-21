"""Reconstruct peak reservation occupancy using transactional event history."""

import os
import psycopg


def verify():
    with psycopg.connect(os.environ["DATABASE_URL"]) as d:
        rows = d.execute("select o,kind,detail from events order by seq").fetchall()
        caps = dict(d.execute("select id,capacity from actors where role='rider'"))
        slots = {}
        orders = {}
        winners = set()
        peak = 0
        for o, k, data in rows:
            if k == "offered":
                pair = (data["r"], data["slot"])
                assert pair not in slots and o not in orders
                assert 1 <= pair[1] <= caps[pair[0]]
                slots[pair] = o
                orders[o] = pair
                peak = max(peak, sum(r == pair[0] for r, n in slots))
            elif k == "assigned":
                assert o not in winners and orders[o][0] == data["r"]
                winners.add(o)
            elif k in ("expired", "CANCELLED", "DELIVERED") and o in orders:
                assert slots.pop(orders.pop(o)) == o
        assert not orders, "test run left live reservations"
        print(
            "History verified",
            len(winners),
            "winners, peak reservations",
            peak,
            "remaining",
            len(orders),
        )


if __name__ == "__main__":
    verify()
