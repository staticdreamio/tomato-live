import asyncio
import httpx
import time
import os
import hmac
import json
import uuid
import random
import argparse
import subprocess
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from audit import percentiles, verify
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


def private_target(url):
    port = int(os.getenv("TEST_PORT", "8765"))
    return os.getenv("TOMATO_ISOLATED") == "1" and url == f"http://127.0.0.1:{port}"


class RequestBudget:
    """Bound HTTP demand without letting offer polls take every connection."""

    connections = 24
    polls = 14

    def __init__(self):
        self.all_requests = asyncio.Semaphore(self.connections)
        self.poll_requests = asyncio.Semaphore(self.polls)
        self.waits = collections.defaultdict(list)
        self.durations = collections.defaultdict(list)

    @asynccontextmanager
    async def request(self, operation):
        queued = time.monotonic()
        gate = self.poll_requests if operation == "poll" else nullcontext()
        # Wait for the narrower limit first. A queued poll must hold no
        # shared capacity while an order or location update is waiting.
        async with gate, self.all_requests:
            started = time.monotonic()
            self.waits[operation].append(started - queued)
            try:
                yield
            finally:
                self.durations[operation].append(time.monotonic() - started)

    def report(self):
        return {
            op: dict(
                calls=len(values),
                queue_seconds=percentiles(values),
                in_flight_seconds=percentiles(self.durations[op]),
            )
            for op, values in self.waits.items()
        }


def first_ping(i, count, jitter, burst):
    # One phase per rider within each five-second cycle. Consume the same
    # random draw in either mode to keep the seeded coordinates comparable.
    return jitter if burst else 5 * (i + jitter) / count


async def main(mode, seed, output, independent=True, rtt_ms=0, burst=False):
    if not private_target(URL):
        raise ValueError("Use local.py on loopback for workloads")
    count, period = (300, 120) if mode == "eval" else (200, 40)
    center = dict(lat=18.5, lng=73.8)
    cadence = []
    seen = set()
    poll_intervals = []
    ready_times = []
    issued = []
    ready_ack = []
    loop_lag = []
    service_tasks = set()
    # Keep a bounded queue outside the HTTP connection pool. Independent
    # rider tasks still run on their own clocks and observed latencies
    # include any time spent waiting for a client connection.
    budget = RequestBudget()
    read_retries = 0
    limits = httpx.Limits(
        max_connections=budget.connections,
        max_keepalive_connections=budget.connections,
        keepalive_expiry=3,
    )
    async with httpx.AsyncClient(base_url=URL, timeout=45, limits=limits) as client:

        async def call(path, actor=None, body=None, **kw):
            if actor:
                kw.setdefault("headers", {}).update(auth(actor))
            operation = path.rsplit("/", 1)[-1]
            if operation == "status":
                operation = body["status"]
            elif operation == "offers":
                operation = "poll"
            async with budget.request(operation):
                if rtt_ms:
                    await asyncio.sleep(rtt_ms / 2000)
                if body is None and "content" not in kw:
                    try:
                        res = await client.get("/api/" + path, **kw)
                    except (httpx.ReadError, httpx.RemoteProtocolError):
                        # One retry for an idle connection closed during reuse.
                        # Never replay a mutation on an ambiguous response.
                        nonlocal read_retries
                        read_retries += 1
                        res = await client.get("/api/" + path, **kw)
                else:
                    res = await client.post("/api/" + path, json=body, **kw)
                if rtt_ms:
                    await asyncio.sleep(rtt_ms / 2000)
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
                isolated=True,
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
            issued.append(time.monotonic())
            o = await call(
                "orders", c, payload(s, center), headers={"Idempotency-Key": str(i)}
            )
            await call("payments/webhook", **signed(o))
            path = "orders/" + o["id"] + "/status"
            await call(path, s, {"status": "ACCEPTED"})
            ready[o["id"]] = time.monotonic()
            await call(path, s, {"status": "READY"})
            ready_ack.append(time.monotonic())
            ready_times.append(ready_ack[-1] - ready[o["id"]])

        async def deliver(r, offer):
            nonlocal peak, expired
            id = offer["order_id"]
            if id not in ready:
                raise RuntimeError("Unexpected order outside the simulation")
            if id not in seen:
                seen.add(id)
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

        stopped = asyncio.Event()

        async def measure_loop():
            while not stopped.is_set():
                due = time.monotonic() + 0.1
                await asyncio.sleep(0.1)
                loop_lag.append(max(0, time.monotonic() - due))

        async def pool_wait():
            from db import token

            metrics = await call("admin/metrics", {"token": token("bench", "admin")})
            return metrics["pool_wait_ms"]

        async def movement(i, r):
            rng = random.Random(seed * 1000 + i)
            due = start + first_ping(i, len(riders), rng.random(), burst)
            last = None
            while not stopped.is_set():
                try:
                    await asyncio.wait_for(
                        stopped.wait(), max(0, due - time.monotonic())
                    )
                    break
                except TimeoutError:
                    pass
                await call(
                    "riders/" + r["id"] + "/location",
                    r,
                    dict(
                        lat=center["lat"] + rng.uniform(-0.005, 0.005),
                        lng=center["lng"] + rng.uniform(-0.005, 0.005),
                    ),
                )
                now = time.monotonic()
                if last is not None:
                    cadence.append(now - last)
                last = now
                due += 5

        async def drive(i, r):
            rng = random.Random(seed * 1000 + i)
            path = "riders/" + r["id"]
            await asyncio.sleep(rng.random())
            last = 0
            polled = None
            while len(done) < count and time.monotonic() - start < period + 65:
                if not independent and time.monotonic() - last >= 5:
                    await call(
                        path + "/location",
                        r,
                        dict(
                            lat=center["lat"] + rng.uniform(-0.005, 0.005),
                            lng=center["lng"] + rng.uniform(-0.005, 0.005),
                        ),
                    )
                    now = time.monotonic()
                    if last:
                        cadence.append(now - last)
                    last = now
                now = time.monotonic()
                if polled is not None:
                    poll_intervals.append(now - polled)
                polled = now
                offers = (await call(path + "/offers", r))["offers"]
                for f in offers:
                    if f["offer_id"] not in service_tasks:
                        service_tasks.add(f["offer_id"])
                        deliveries.create_task(deliver(r, f))
                await asyncio.sleep(2 if URL.startswith("https://") else 0.8)

        isolated = os.getenv("TOMATO_ISOLATED") == "1"
        if isolated:
            pool_start = await pool_wait()
        monitor = asyncio.create_task(measure_loop())
        movers = (
            [asyncio.create_task(movement(i, r)) for i, r in enumerate(riders)]
            if independent
            else []
        )
        try:
            async with asyncio.TaskGroup() as deliveries:
                for i, c in enumerate(actors["customers"]):
                    deliveries.create_task(create(i, c))
                for i, r in enumerate(riders):
                    deliveries.create_task(drive(i, r))
        finally:
            stopped.set()
            await asyncio.gather(monitor, *movers)
        elapsed = time.monotonic() - start
        report = dict(
            mode=mode,
            independent_movement=independent,
            ping_schedule=("burst" if burst else "spread")
            if independent
            else "coupled",
            seed=seed,
            created=len(ready),
            offered=len(seen),
            accepted=len(owners),
            expired_accepts=expired,
            completed=len(done),
            unresolved=count - len(done),
            peak=peak,
            elapsed=elapsed,
            scheduled_seconds=period,
            create_span_seconds=max(issued) - min(issued),
            last_ready_seconds=max(ready_ack) - start,
            drain=elapsed - (max(ready_ack) - start),
            added_rtt_ms=rtt_ms,
            profile=os.getenv("TEST_PROFILE", "default"),
            observed_seconds=percentiles(latencies),
            ping_seconds=percentiles(cadence),
            ping_intervals=len(cadence),
            poll_seconds=percentiles(poll_intervals),
            ready_http_seconds=percentiles(ready_times),
            loop_lag_seconds=percentiles(loop_lag),
            http_concurrency=budget.connections,
            poll_concurrency=budget.polls,
            read_retries=read_retries,
            client_queue_seconds=percentiles(
                wait for waits in budget.waits.values() for wait in waits
            ),
            client_by_operation=budget.report(),
        )
        if isolated:
            report["api_pool_wait_ms_total"] = await pool_wait() - pool_start
            report["audit"] = verify(owners, output)
            try:
                report["base"] = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
                ).strip()
            except (OSError, subprocess.CalledProcessError):
                report["base"] = None
        observed = report["observed_seconds"]
        report["within_latency_targets"] = bool(
            latencies and observed["95"] < 2.5 and observed["99"] < 4
        )
        save(report, output)
        if not report["within_latency_targets"] and os.getenv("GITHUB_ACTIONS"):
            print("::warning::Offer latency exceeded the p95 or p99 target")
        assert len(done) == count and not expired


def save(report, output):
    text = json.dumps(report, indent=2)
    print(text)
    if output:
        Path(output).write_text(text + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        nargs="?",
        default="default",
        choices=["default", "eval", "fault", "hotspot", "fanout"],
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output")
    parser.add_argument(
        "--burst-pings",
        action="store_true",
        help="Start all independent rider clocks within one second, as in earlier trials",
    )
    parser.add_argument(
        "--independent",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="schedule pings separately from pickup and delivery",
    )
    parser.add_argument(
        "--rtt-ms",
        type=int,
        default=0,
        help="Artificial per-request round trip on private default or eval runs",
    )
    args = parser.parse_args()
    if not private_target(URL):
        parser.error("Use python local.py simulate.py on an isolated loopback instance")
    if args.burst_pings and (
        not args.independent or args.mode not in ("default", "eval")
    ):
        parser.error("--burst-pings requires independent movement in default or eval")
    if not 0 <= args.rtt_ms <= 500 or (
        args.rtt_ms and args.mode not in ("default", "eval")
    ):
        parser.error("Use 0-500 ms on default or eval")
    if args.mode in ("default", "eval"):
        asyncio.run(
            main(
                args.mode,
                args.seed,
                args.output,
                args.independent,
                args.rtt_ms,
                args.burst_pings,
            )
        )
    else:
        if os.getenv("TOMATO_ISOLATED") != "1":
            parser.error("use python local.py for isolated scenarios")
        from scenarios import run

        save(run(args.mode, args.output), args.output)
