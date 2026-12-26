"""One real HTTP order, including a signed payment. Run against an idle evaluation instance."""

import time
import uuid
import sys
import os
import json
import secrets
from datetime import datetime
import httpx
from simulate import URL, signed, auth, payload

if not __debug__:
    raise RuntimeError("Demo and release verification require assertions. Remove -O.")


def check_handoff(events, first, second, riders):
    """Compare browser order history to the two offers observed over HTTP."""
    kinds = [e["kind"] for e in events]
    assert kinds.count("paid") == 1 and kinds[-1] == "DELIVERED"
    transitions = [e for e in events if e["kind"] in ("offered", "expired", "assigned")]
    a, b = riders
    expected = [
        ("offered", a["id"], first["offer_id"]),
        ("expired", a["id"], first["offer_id"]),
        ("offered", b["id"], second["offer_id"]),
        ("assigned", b["id"], second["offer_id"]),
    ]
    actual = [
        (e["kind"], e["detail"]["r"], e["detail"]["offer_id"]) for e in transitions
    ]
    assert actual == expected, "Unexpected handoff or extra assignment"
    deadline = datetime.fromisoformat(first["deadline"])
    expired, offered = [datetime.fromisoformat(e["at"]) for e in transitions[1:3]]
    assert deadline <= expired <= offered, "Premature expiry or reassignment"
    return (offered - deadline).total_seconds()


def demo(*, origin=URL, public_demo=False, timeout=False):
    start = time.monotonic()

    def show(action, expected, observed):
        print(
            f"{time.monotonic() - start:6.2f}s {action} | expected {expected} | observed {observed}",
            flush=True,
        )
        assert observed == expected, action

    origin = origin.rstrip("/")
    with httpx.Client(base_url=origin + "/api/", timeout=30) as client:
        if not public_demo:
            for page in ("docs", "openapi.json", "health"):
                client.get(origin + "/" + page, timeout=120).raise_for_status()
            for page in ("admin/metrics", "admin/delays"):
                assert client.get(page).status_code == 401
                if os.getenv("ADMIN_TOKEN"):
                    client.get(
                        page, headers=auth({"token": os.environ["ADMIN_TOKEN"]})
                    ).raise_for_status()
            print(
                "Admin access",
                "verified" if os.getenv("ADMIN_TOKEN") else "denial only",
            )

        def post(path, actor=None, data=None, **kwargs):
            if actor:
                kwargs.setdefault("headers", {}).update(auth(actor))
            return client.post(path, json=data, **kwargs).raise_for_status().json()

        if public_demo:
            x = post(origin + "/demo/session")
            dropoff = x["dropoff"]
            pickup = x["shop"]
            destination = dropoff
            capacity = 1
        else:
            point = {"lat": 11.2, "lng": 60 + secrets.randbelow(20000) / 1000}
            x = post(
                "eval/actors",
                data=dict(
                    riders=2,
                    customers=1,
                    restaurants=1,
                    near=point,
                    rider_capacity=2,
                    isolated=True,
                ),
            )
            dropoff = {**point, "lat": 11.205}
            pickup = {**point, "lat": 11.202}
            destination = {**point, "lat": 11.204}
            capacity = 2
        customer = x["customers"][0]
        shop = x["restaurants"][0]
        r, z = x["riders"]

        def path(a):
            return "riders/" + a["id"]

        assert len({a["id"] for a in (customer, shop, r, z)}) == 4
        show(
            "riders A and B", [capacity, capacity], [i["capacity"] for i in x["riders"]]
        )
        if not public_demo:
            post(path(z) + "/location", z, {**point, "lat": 11.236})
        key = {"Idempotency-Key": uuid.uuid4().hex}
        o = post(
            "orders",
            customer,
            payload(shop, dropoff),
            headers=key,
        )

        repeat = post("orders", customer, payload(shop, dropoff), headers=key)
        show("identical retry", True, repeat == o)

        def move(a, state):
            show(
                "transition",
                state,
                post("orders/" + o["id"] + "/status", a, {"status": state})["status"],
            )

        if public_demo:
            demo_order = origin + "/demo/orders/" + o["id"]
            show("mock payment", True, post(demo_order + "/pay", customer)["paid"])
        else:
            payment = signed(o)
            show("paid", True, post("payments/webhook", **payment)["paid"])
            show("replay", 409, client.post("payments/webhook", **payment).status_code)
        move(shop, "ACCEPTED")
        move(shop, "READY")

        def offer(a):
            until = time.monotonic() + 45
            while time.monotonic() < until:
                offers = (
                    client.get(path(a) + "/offers", headers=auth(a))
                    .raise_for_status()
                    .json()["offers"]
                )
                for f in offers:
                    if f["order_id"] == o["id"]:
                        print(
                            f"{time.monotonic() - start:.2f}s pending slot for {'A' if a == x['riders'][0] else 'B'}, deadline {f.get('deadline', 'unreported')}"
                        )
                        return path(a) + "/offers/" + f["offer_id"] + "/accept", f
                time.sleep(1 if public_demo else 0.25)
            raise TimeoutError(
                "No matching offer within 45 seconds. Check worker readiness and rider freshness."
            )

        url, first_offer = offer(r)
        if timeout or public_demo:
            second, second_offer = offer(z)
            late = client.post(url, headers=auth(r))
            show("late A", 409, late.status_code)
            history = post(
                "support/ask",
                customer,
                {"order_id": o["id"], "question": "Why is my order delayed?"},
            )
            expired = [e["at"] for e in history["timeline"] if e["kind"] == "expired"]
            show("A expiry count", 1, len(expired))
            show("delay before assignment", "OFFER_TIMEOUT", history["reason"])
            print("expiry", expired[0], history["reason"])
            r, url = z, second
        show("winner matches offered rider", True, post(url, r)["rider_id"] == r["id"])
        stops = (
            client.get(path(r) + "/route", headers=auth(r))
            .raise_for_status()
            .json()["stops"]
        )
        assert any(stop["order_id"] == o["id"] for stop in stops)
        with client.stream(
            "GET", "orders/" + o["id"] + "/track", headers=auth(customer)
        ) as response:
            response.raise_for_status()
            frames = (
                json.loads(line[6:])
                for line in response.iter_lines()
                if line.startswith("data: ")
            )
            initial = next(frames)
            show("initial frame", "READY", initial["status"])
            post(path(r) + "/location", r, pickup)
            update = next(frames)
            show("movement", pickup["lat"], update["location"]["lat"])
            print("ETA seconds", initial["eta_seconds"], "to", update["eta_seconds"])
            assert initial["eta_seconds"] != update["eta_seconds"]
        current = (
            client.get("orders/" + o["id"], headers=auth(customer))
            .raise_for_status()
            .json()
        )
        show("tracking matches order details", True, update == current)
        for q in ["Where is my order?", "Why is it late?"]:
            result = post("support/ask", customer, {"order_id": o["id"], "question": q})
            assert result["as_of"] and "get_order" in result["selected_tools"]
            assert result["snapshot"] == update and update["status"] in result["answer"]
            if q == "Why is it late?":
                assert {"get_delay", "get_timeline"} <= set(result["selected_tools"])
                assert result["timeline"] and result["reason"] == "UNKNOWN"
            print(result["mode"], result["selected_tools"], result["answer"])
        move(r, "PICKED_UP")
        post(path(r) + "/location", r, destination)
        current = (
            client.get("orders/" + o["id"], headers=auth(customer))
            .raise_for_status()
            .json()
        )
        show("picked up", "PICKED_UP", current["status"])
        move(r, "DELIVERED")
        stops = (
            client.get(path(r) + "/route", headers=auth(r))
            .raise_for_status()
            .json()["stops"]
        )
        show(
            "remaining stops for order", 0, sum(t["order_id"] == o["id"] for t in stops)
        )
        if public_demo:
            events = (
                client.get(demo_order + "/events", headers=auth(customer))
                .raise_for_status()
                .json()["events"]
            )
            gap = check_handoff(events, first_offer, second_offer, x["riders"])
            print(
                f"History verified one payment and one winner (B). Deadline to B offer: {gap:.3f}s"
            )
        print("PASS")


if __name__ == "__main__":
    demo(timeout="timeout" in sys.argv)
