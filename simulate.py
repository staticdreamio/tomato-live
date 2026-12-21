import asyncio
import httpx
import time
import os
import hmac
import json
import uuid
import random
import sys
import collections
from dotenv import load_dotenv

load_dotenv()
URL = os.getenv("BASE_URL", "http://127.0.0.1:8765")


def auth(a):
    return {"Authorization": "Bearer " + a["token"]}


def signed(o, stamp=None):
    raw = json.dumps(
        dict(
            id="evt_" + uuid.uuid4().hex,
            type="payment.succeeded",
            data=dict(order_id=o["id"], amount=o["total"]),
        )
    ).encode()
    t = str(stamp or int(time.time()))
    sig = hmac.digest(
        os.environ["WEBHOOK_SECRET"].encode(), t.encode() + b"." + raw, "sha256"
    ).hex()
    return dict(content=raw, headers={"X-Signature": f"t={t},v1={sig}"})


def payload(s, p):
    return dict(
        restaurant_id=s["id"], items=[dict(quantity=2, unit_price=125)], dropoff=p
    )


async def main(mode):
    count, period = (300, 120) if mode == "eval" else (200, 40)
    center = dict(lat=18.5, lng=73.8)
    rng = random.Random(42)
    limits = httpx.Limits(
        max_connections=160, max_keepalive_connections=130, keepalive_expiry=15
    )
    async with httpx.AsyncClient(base_url=URL, timeout=45, limits=limits) as client:

        async def call(path, actor=None, body=None, **kw):
            if actor:
                kw.setdefault("headers", {}).update(auth(actor))
            res = await client.request(
                "GET" if body is None and "content" not in kw else "POST",
                "/api/" + path,
                json=body,
                **kw,
            )
            if (
                res.status_code == 409
                and path.endswith("/accept")
                and res.json()["error"]["message"] == "Expired or inactive"
            ):
                return None
            if res.is_error:
                raise RuntimeError(path, res.status_code, res.text[:200])
            return res.json()

        actors = await call(
            "eval/actors",
            body=dict(
                riders=100,
                restaurants=1,
                customers=count,
                near=center,
                rider_capacity=2,
            ),
        )
        riders = actors["riders"]
        s = actors["restaurants"][0]
        ready = {}
        done = set()
        owners = {}
        latencies = []
        active = collections.Counter()
        peak = 0
        expired = 0
        start = time.monotonic()

        async def create(i, c):
            await asyncio.sleep(i * period / count)
            o = await call(
                "orders", c, payload(s, center), headers={"Idempotency-Key": str(i)}
            )
            await call("payments/webhook", **signed(o))
            path = "orders/" + o["id"] + "/status"
            await call(path, s, {"status": "ACCEPTED"})
            ready[o["id"]] = time.monotonic()
            await call(path, s, {"status": "READY"})

        async def deliver(r, offer):
            nonlocal peak, expired
            id = offer["order_id"]
            latencies.append(time.monotonic() - ready[id])
            result = await call(
                "riders/" + r["id"] + "/offers/" + offer["offer_id"] + "/accept", r, {}
            )
            if result is None:
                expired += 1
                return
            assert id not in owners
            owners[id] = r["id"]
            active[r["id"]] += 1
            peak = max(peak, active[r["id"]])
            assert peak <= 2
            for state in ["PICKED_UP", "DELIVERED"]:
                await asyncio.sleep(0.6)
                await call("orders/" + id + "/status", r, {"status": state})
            active[r["id"]] -= 1
            done.add(id)

        async def drive(r):
            path = "riders/" + r["id"]
            await asyncio.sleep(rng.random())
            last = 0
            while len(done) < count and time.monotonic() - start < period + 65:
                if time.monotonic() - last >= 5:
                    await call(
                        path + "/location",
                        r,
                        dict(
                            lat=center["lat"] + rng.uniform(-0.005, 0.005),
                            lng=center["lng"] + rng.uniform(-0.005, 0.005),
                        ),
                    )
                    last = time.monotonic()
                offers = (await call(path + "/offers", r))["offers"]
                await asyncio.gather(*(deliver(r, f) for f in offers))
                await asyncio.sleep(2 if URL.startswith("https://") else 0.8)

        await asyncio.gather(
            *(create(i, c) for i, c in enumerate(actors["customers"])),
            *(drive(r) for r in riders),
        )
        print(
            json.dumps(
                dict(
                    created=len(ready),
                    offered=len(latencies),
                    accepted=len(owners),
                    expired_accepts=expired,
                    completed=len(done),
                    unresolved=count - len(done),
                    peak=peak,
                    elapsed=time.monotonic() - start,
                    observed_seconds={
                        str(p): sorted(latencies)[int((len(latencies) - 1) * p / 100)]
                        for p in (50, 95, 99)
                    },
                ),
                indent=2,
            )
        )
        assert len(done) == count


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "default"))
