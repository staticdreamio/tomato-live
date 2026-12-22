"""Read the printed observations, not the exit code, for the review findings.

Run only with python local.py -m docs.review_probes. No hosted requests.
"""

import json
import os
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit


def check_saved_workloads():
    """Check the complete healthy path independently of the built-in replay."""
    if not __debug__:
        raise RuntimeError("Workload verification requires assertions. Remove -O.")
    expected_path = [
        "PLACED",
        "paid",
        "ACCEPTED",
        "READY",
        "offered",
        "assigned",
        "PICKED_UP",
        "DELIVERED",
    ]
    files = sorted((Path(__file__).parent / "evidence").glob("*.trace.json"))
    assert files, "Missing workload traces"
    for file in files:
        trace = json.loads(file.read_text())
        report = json.loads(file.with_name(file.name.replace(".trace", "")).read_text())
        expected = trace["expected"]
        assert len(expected) == report["completed"] == report["created"] > 0
        paths = defaultdict(list)
        held = {}
        claims = []
        # Early exports predate both receipt lists and immutable offer IDs.
        identified = "receipts" in trace
        offer_ids = {}
        if identified:
            for field in ("events", "flags"):
                assert sorted(trace["receipts"][field]) == sorted(expected)
        for order, kind, data, _ in trace["rows"]:
            rider = expected[order]
            paths[order].append(kind)
            if kind == "offered":
                assert data["r"] == rider
                slot = data["slot"]
                assert 1 <= slot <= trace["caps"][rider]
                assert (rider, slot) not in held
                held[rider, slot] = order
                claim = [order, rider, slot, "done"]
                if identified:
                    offer_id = data["offer_id"]
                    assert offer_id and order not in offer_ids
                    offer_ids[order] = offer_id
                    claim.append(offer_id)
                claims.append(claim)
            elif kind == "assigned":
                assert data["r"] == rider
            elif kind == "DELIVERED":
                (pair,) = [k for k, v in held.items() if v == order]
                del held[pair]
            if identified and kind in ("assigned", "DELIVERED"):
                assert data["offer_id"] == offer_ids[order]
        assert len(set(offer_ids.values())) == len(offer_ids)
        assert not held and sorted(claims) == sorted(trace["claims"])
        assert paths == {order: expected_path for order in expected}
        assert trace["orders"] == {o: ["DELIVERED", r] for o, r in expected.items()}
        print(file.name, "complete healthy event sequences:", len(paths))


def main():
    db = urlsplit(os.environ.get("DATABASE_URL", ""))
    if not (
        os.getenv("TOMATO_ISOLATED") == "1"
        and db.hostname == "127.0.0.1"
        and db.path.startswith("/run_")
        and os.getenv("MODEL_ENABLED") == "0"
        and os.getenv("PYTHON_DOTENV_DISABLED") == "1"
    ):
        raise SystemExit("Run through local.py only")

    from audit import replay
    from test_live import (
        accept,
        auth,
        create,
        fixture,
        http,
        move,
        offers,
        origin,
        path,
        ping,
        ready,
        signed,
        sql,
        token,
        wait,
    )

    assert os.environ["BASE_URL"] == origin
    assert not sql("select 1 from actors limit 1"), "Requires an empty local database"
    check_saved_workloads()

    # At each step try every forbidden actor/transition pair. Verify the sole
    # positive path with real HTTP mutations, including a separate cancellation.
    point, shop, customer, foreign, (courier,) = fixture(58, 1, 1)
    admin = {"token": token("local-review", "admin")}
    actors = dict(
        shop=shop, owner=customer, foreign=foreign, courier=courier, admin=admin
    )
    transitions = ["PLACED", "ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"]
    count = 0

    def deny_others(order, state, allowed):
        nonlocal count
        for role, actor in actors.items():
            for target in transitions:
                if (role, target) in allowed:
                    continue
                response = move(order, actor, target)
                assert response.status_code in (403, 409), (
                    state,
                    role,
                    target,
                    response.status_code,
                )
                count += 1
        assert sql("select status from orders where id=%s", order["id"]) == [(state,)]

    meal = create(customer, shop, point).raise_for_status().json()
    cancel = {("shop", "CANCELLED"), ("admin", "CANCELLED")}
    deny_others(meal, "PLACED", cancel | {("owner", "CANCELLED")})
    http.post("payments/webhook", **signed(meal)).raise_for_status()
    deny_others(meal, "PLACED", cancel | {("owner", "CANCELLED"), ("shop", "ACCEPTED")})
    move(meal, shop, "ACCEPTED").raise_for_status()
    deny_others(meal, "ACCEPTED", cancel | {("shop", "READY")})
    move(meal, shop, "READY").raise_for_status()
    deny_others(meal, "READY", cancel)
    accept(courier, wait(courier)[0]).raise_for_status()
    deny_others(meal, "READY", cancel | {("courier", "PICKED_UP")})
    move(meal, courier, "PICKED_UP").raise_for_status()
    deny_others(meal, "PICKED_UP", {("courier", "DELIVERED")})
    move(meal, courier, "DELIVERED").raise_for_status()
    deny_others(meal, "DELIVERED", set())
    cancelled = create(customer, shop, point).raise_for_status().json()
    move(cancelled, customer, "CANCELLED").raise_for_status()
    deny_others(cancelled, "CANCELLED", set())
    print("Rejected role/transition cases:", count)

    def ask(customer, meal, question):
        return (
            http.post(
                "support/ask",
                headers=auth(customer),
                json={"order_id": meal["id"], "question": question},
            )
            .raise_for_status()
            .json()
        )

    # Create two independent sets of actors close enough for a shared dispatch pool.
    point, shop, user, _, (nearby,) = fixture(61, 1, 1)
    _, _, _, _, (other,) = fixture(61.001, 1, 1)
    ping(nearby, dict(lat=61.01, lng=12)).raise_for_status()
    meal = ready(user, shop, point)
    print("Other batch got the offer:", wait(other)[0]["order_id"] == meal["id"])
    print("Same batch pending:", len(offers(nearby)))
    move(meal, shop, "CANCELLED").raise_for_status()

    # Compare two kinds of changes under the same customer's key.
    original = create(user, shop, point, "repeat").raise_for_status().json()
    changed = create(user, shop, dict(lat=61.1, lng=12), "repeat")
    missing = create(user, {"id": "absent-shop"}, point, "repeat")
    print(
        "Key reuse changed point / absent shop:",
        changed.status_code,
        missing.status_code,
    )
    move(original, user, "CANCELLED").raise_for_status()
    print("Boolean latitude HTTP:", ping(nearby, dict(lat=True, lng=12)).status_code)
    print(
        "Stored latitude:",
        sql("select lat from positions where r=%s", nearby["id"])[0][0],
    )
    ping(nearby, point).raise_for_status()

    # Two independently accepted jobs with divergent destinations.
    point, shop, user, friend, (rider,) = fixture(63, 1, 2)
    pair = []
    for customer, latitude in [(user, 63.01), (friend, 62.99)]:
        meal = ready(customer, shop, dict(lat=latitude, lng=12))
        accept(rider, wait(rider)[0]).raise_for_status()
        pair.append(meal)
    stops = (
        http.get(path(rider) + "/route", headers=auth(rider))
        .raise_for_status()
        .json()["stops"]
    )
    print("Divergent route (batch, stop):", [(s["batch"], s["stop"]) for s in stops])
    for meal in pair:
        move(meal, shop, "CANCELLED").raise_for_status()

    # A single known cause, worded several ways.
    point, shop, user, _, _ = fixture(65, 0)
    meal = ready(user, shop, point)
    for _ in range(50):
        if sql("select 1 from events where o=%s and kind='no_candidate'", meal["id"]):
            break
        time.sleep(0.1)
    else:
        raise AssertionError("No search event")
    for question in [
        "Why is my order delayed?",
        "What is holding up my food?",
        "Any reason for the wait?",
        "What is the holdup?",
        "Where is my order?",
    ]:
        result = ask(user, meal, question)
        print(question, result["selected_tools"], result.get("reason"))

    # Reproduce exhausted dispatch followed by an ordinary merchant cancellation.
    health = origin + "/health"
    print("Health before exhaustion:", http.get(health).status_code)
    sql("update jobs set failures=5, due=now() where o=%s returning o", meal["id"])
    print("Health exhausted:", http.get(health).status_code)
    move(meal, shop, "CANCELLED").raise_for_status()
    time.sleep(1.2)
    print("Health after cancellation:", http.get(health).status_code)
    print(
        "Terminal failed job:",
        sql(
            "select status,failures from jobs j join orders o on o.id=j.o where j.o=%s",
            meal["id"],
        ),
    )
    print(
        "Eligible under runbook:",
        sql(
            "select count(*) from jobs j join orders o on o.id=j.o where j.o=%s and failures>=5 and status='READY' and rider is null",
            meal["id"],
        )[0][0],
    )
    # Reset only our synthetic job, then let the worker discard it.
    sql("update jobs set failures=0 where o=%s returning o", meal["id"])
    print("Health after manual reset:", http.get(health).status_code)

    # Remove two required events for one order from an in-memory copy.
    source = Path(__file__).parent / "evidence" / "eval1.trace.json"
    trace = json.loads(source.read_text())
    replay(**trace)
    target = next(iter(trace["expected"]))
    rows = trace["rows"]
    trace["rows"] = [
        row for row in rows if row[0] != target or row[1] not in ("paid", "PICKED_UP")
    ]
    assert len(rows) - len(trace["rows"]) == 2
    try:
        result = replay(**trace)
    except AssertionError:
        print("Missing payment and pickup rejected")
    else:
        print("Missing payment and pickup accepted, winners:", result["winners"])

    # An expired claim followed by cancellation must not have its state swapped.
    trace = dict(
        rows=[
            ("o", "READY", {}, 1),
            ("o", "offered", dict(r="r", slot=1), 2),
            ("o", "expired", dict(r="r", slot=1), 32),
            ("o", "CANCELLED", {}, 33),
        ],
        caps={"r": 1},
        orders={"o": ["CANCELLED", None]},
        claims=[["o", "r", 1, "cancelled"]],
    )
    try:
        replay(**trace)
    except AssertionError:
        print("Mismatched expiry rejected")
    else:
        print("Mismatched expiry accepted")


if __name__ == "__main__":
    main()
