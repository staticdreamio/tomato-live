"""One real HTTP order, including a signed payment. Run against an idle evaluation instance."""

import time
import uuid
import sys
import os
import json
import secrets
import httpx
from simulate import URL, signed, auth, payload


def demo():
    with httpx.Client(base_url=URL.rstrip("/") + "/api/", timeout=30) as client:
        for page in ("docs", "openapi.json", "health"):
            client.get(URL.rstrip("/") + "/" + page, timeout=120).raise_for_status()
        for page in ("admin/metrics", "admin/delays"):
            assert client.get(page).status_code == 401
            if os.getenv("ADMIN_TOKEN"):
                client.get(
                    page, headers=auth({"token": os.environ["ADMIN_TOKEN"]})
                ).raise_for_status()
        print("Admin access", "verified" if os.getenv("ADMIN_TOKEN") else "denial only")

        def post(path, actor=None, data=None, **kwargs):
            if actor:
                kwargs.setdefault("headers", {}).update(auth(actor))
            return client.post(path, json=data, **kwargs).raise_for_status().json()

        point = {"lat": 11.2, "lng": 60 + secrets.randbelow(20000) / 1000}
        x = post(
            "eval/actors",
            data=dict(
                riders=2, customers=1, restaurants=1, near=point, rider_capacity=2
            ),
        )
        customer = x["customers"][0]
        shop = x["restaurants"][0]
        r, z = x["riders"]

        def path(a):
            return "riders/" + a["id"]

        post(path(z) + "/location", z, {**point, "lat": 11.201})
        o = post(
            "orders",
            customer,
            payload(shop, {**point, "lat": 11.205}),
            headers={"Idempotency-Key": uuid.uuid4().hex},
        )

        def move(a, state):
            print(post("orders/" + o["id"] + "/status", a, {"status": state}))

        payment = signed(o)
        post("payments/webhook", **payment)
        assert client.post("payments/webhook", **payment).status_code == 409
        move(shop, "ACCEPTED")
        move(shop, "READY")

        def offer(a):
            for _ in range(140):
                offers = (
                    client.get(path(a) + "/offers", headers=auth(a))
                    .raise_for_status()
                    .json()["offers"]
                )
                for f in offers:
                    if f["order_id"] == o["id"]:
                        return path(a) + "/offers/" + f["offer_id"] + "/accept"
                time.sleep(0.25)
            raise TimeoutError("Try a fresh evaluation database")

        url = offer(r)
        if "timeout" in sys.argv:
            second = offer(z)
            late = client.post(url, headers=auth(r))
            print("Late acceptance", late.status_code)
            assert late.status_code == 409
            r, url = z, second
        post(url, r)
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
            assert next(frames)["status"] == "READY"
            post(path(r) + "/location", r, {**point, "lat": 11.202})
            assert next(frames)["location"]["lat"] == 11.202
        for q in ["Where is my order?", "Why is it late?"]:
            result = post("support/ask", customer, {"order_id": o["id"], "question": q})
            print(result["mode"], result["answer"])
        move(r, "PICKED_UP")
        post(path(r) + "/location", r, {**point, "lat": 11.204})
        print(
            client.get("orders/" + o["id"], headers=auth(customer))
            .raise_for_status()
            .json()
        )
        move(r, "DELIVERED")


if __name__ == "__main__":
    demo()
