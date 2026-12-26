"""Check every documented operation on a deployment you own."""

import argparse
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
import jwt

from demo import demo
from simulate import URL


# Independent checklist from the published project contract.
EXPECTED = {
    tuple(line.split())
    for line in """GET /health
POST /api/eval/actors
POST /api/orders
GET /api/orders/{id}
POST /api/orders/{id}/status
POST /api/payments/webhook
POST /api/riders/{id}/location
GET /api/riders/{id}/offers
POST /api/riders/{id}/offers/{offerId}/accept
GET /api/riders/{id}/route
GET /api/orders/{id}/track
POST /api/support/ask
GET /api/admin/delays
GET /api/admin/metrics""".splitlines()
}


def check_evaluator(client, local):
    """Exercise the default actor contract without placing work on the shared queue."""
    # Keep synthetic riders away from the demo city on a hosted instance.
    point = {"lat": 19.076, "lng": 72.8777} if local else {"lat": -52, "lng": -123}
    counts = {"riders": 2, "restaurants": 1, "customers": 1}
    response = client.post(
        "/api/eval/actors", json={**counts, "near": point, "rider_capacity": 2}
    )
    assert response.status_code == 200
    group = response.json()
    for role, count in counts.items():
        assert isinstance(group[role], list) and len(group[role]) == count
    actors = [actor for role in counts for actor in group[role]]
    for field in ("id", "token"):
        values = [a[field] for a in actors]
        assert all(isinstance(v, str) and v for v in values)
        assert len(set(values)) == len(actors)

    def bearer(actor):
        return {"Authorization": "Bearer " + actor["token"]}

    for rider in group["riders"]:
        assert rider["capacity"] == 2
        base = "/api/riders/" + rider["id"]
        headers = bearer(rider)
        ping = client.post(base + "/location", json=point, headers=headers)
        assert ping.status_code == 200 and ping.json()["seen"]
        offers = client.get(base + "/offers", headers=headers)
        assert offers.status_code == 200 and isinstance(offers.json()["offers"], list)

    shop = group["restaurants"][0]
    headers = bearer(group["customers"][0]) | {"Idempotency-Key": uuid.uuid4().hex}
    body = {
        "restaurant_id": shop["id"],
        "items": [{"quantity": 2, "unit_price": 125}],
        "dropoff": point,
    }
    response = client.post("/api/orders", json=body, headers=headers)
    assert response.status_code == 200
    order = response.json()
    url = "/api/orders/" + order["id"]
    try:
        assert order["status"] == "PLACED" and order["total"] == 250
        repeat = client.post("/api/orders", json=body, headers=headers)
        assert repeat.status_code == 200 and repeat.json() == order
        read = client.get(url, headers=bearer(shop))
        assert read.status_code == 200 and read.json()["id"] == order["id"]
    finally:
        end = client.post(
            url + "/status", json={"status": "CANCELLED"}, headers=bearer(shop)
        )
        assert end.status_code == 200 and end.json()["status"] == "CANCELLED"
    print(
        "Default actor request, four distinct identities, tokens, capacity, retry and cancellation verified"
    )


def readiness(client):
    """Retry only the anonymous health read. Preserve the initial outcome."""
    started = time.monotonic()
    utc = datetime.now(timezone.utc).isoformat()
    requests = []
    ready = False
    # Quick gateway errors can exhaust several attempts before a free
    # instance has even started. Space reads out to cover a full minute.
    for pause in (0, 4, 20, 36):
        if pause:
            time.sleep(pause)
        sent = time.monotonic()
        try:
            response = client.get("/health", timeout=45, follow_redirects=False)
        except (
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
        ) as exc:
            result = {"status": type(exc).__name__}
            retry = True
        else:
            status = response.status_code
            result = {"status": status}
            try:
                body = response.json()
            except ValueError:
                body = None
            # An application error is evidence of a fault, even on HTTP 503.
            retry = status in (502, 503, 504) and not isinstance(body, dict)
            if isinstance(body, dict):
                failed = body.get("failed_jobs")
                result["worker"] = body.get("worker") is True
                result["failed_jobs"] = failed if type(failed) is int else None
                ready = (
                    status == 200 and result["worker"] and result["failed_jobs"] == 0
                )
        result["seconds"] = round(time.monotonic() - sent, 4)
        requests.append(result)
        if not retry:
            break

    elapsed = round(time.monotonic() - started, 4)
    return {
        "utc": utc,
        "first": requests[0],
        "requests": requests,
        "retries": len(requests) - 1,
        "elapsed_seconds": elapsed,
        "ready_seconds": elapsed if ready else None,
    }


def main(local=False, *, health_only=False, public_demo=False):
    target = urlsplit(URL)
    loopback = (
        local
        and target.scheme == "http"
        and target.hostname == "127.0.0.1"
        and os.getenv("TOMATO_ISOLATED") == "1"
    )
    if (
        (target.scheme != "https" and not loopback)
        or target.hostname is None
        or target.username is not None
        or target.query
        or target.fragment
        or target.path not in ("", "/")
    ):
        raise ValueError("Set BASE_URL to the authorized HTTPS deployment origin")
    with httpx.Client(base_url=URL) as client:
        report = readiness(client)
    print(json.dumps(report), flush=True)
    if report["ready_seconds"] is None:
        raise SystemExit("Worker not ready. Stopping before any writes.")
    if health_only:
        return
    if public_demo:
        demo(origin=URL, public_demo=True)
        return
    if not os.getenv("WEBHOOK_SECRET"):
        raise SystemExit("Set WEBHOOK_SECRET before running the full check.")
    if not os.getenv("ADMIN_TOKEN"):
        os.environ["ADMIN_TOKEN"] = jwt.encode(
            {"role": "admin", "sub": "smoke-check", "exp": int(time.time()) + 300},
            os.environ["JWT_SECRET"],
            algorithm="HS256",
        )
    with httpx.Client(base_url=URL, timeout=120) as client:
        root = client.get("/")
        assert root.is_success and root.url.path == "/" and "Tomato Live" in root.text
        for name in (
            "app.js",
            "bonus.js",
            "icons.js",
            "map.js",
            "map.svg",
            "styles.css",
            "docs.css",
            "assets/menu.jpg",
        ):
            asset = client.get("/static/" + name)
            assert asset.status_code == 200 and asset.content, name
        assert "/static/docs.css" in client.get("/docs").raise_for_status().text
        print("Demo, API reference and eight assets loaded")
        schema = client.get("/openapi.json").raise_for_status().json()
        check_evaluator(client, local)
    required = {
        (method.upper(), path)
        for path, ops in schema["paths"].items()
        for method in ops
        if method in {"get", "post", "put", "delete", "patch"}
    }
    assert EXPECTED <= required, EXPECTED - required
    for method, path in EXPECTED:
        responses = schema["paths"][path][method.lower()]["responses"]
        content = responses["200"]["content"]
        if path.endswith("/track"):
            assert "event: snapshot" in content["text/event-stream"]["example"]
        else:
            assert "$ref" in content["application/json"]["schema"]
        assert "Retry-After" in responses["429"]["headers"]
        assert "$ref" in responses["422"]["content"]["application/json"]["schema"]
    print("Verified 13 response models, the stream example and error contracts")
    passed = set()
    original = httpx.Client.send

    def record(self, request, *args, **kwargs):
        assert request.url.host == target.hostname
        response = original(self, request, *args, **kwargs)
        assert not response.is_redirect
        if response.is_success:
            assert response.status_code == 200
            if request.url.path.endswith("/track"):
                assert response.headers["content-type"].startswith("text/event-stream")
            elif request.url.path.endswith("/offers"):
                offers = response.json()["offers"]
                assert isinstance(offers, list)
                for offer in offers:
                    assert all(
                        isinstance(offer[k], str) and offer[k]
                        for k in ("offer_id", "order_id", "deadline")
                    )
            elif request.url.path.endswith("/orders"):
                obj = response.json()
                assert isinstance(obj["id"], str) and obj["status"] == "PLACED"
                assert type(obj["total"]) is int and obj["total"] == 250
            elif request.url.path.endswith("/delays"):
                assert isinstance(response.json()["counts"], dict)
            elif request.url.path.endswith("/metrics"):
                assert isinstance(response.json()["backlog"], int)
            for method, path in required:
                if method == request.method and re.fullmatch(
                    re.sub(r"\{[^}]+\}", "[^/]+", path), request.url.path
                ):
                    if (method, path) not in passed:
                        print(response.status_code, method, path)
                    passed.add((method, path))
        return response

    try:
        httpx.Client.send = record
        demo(origin=URL)
    finally:
        httpx.Client.send = original
    assert passed == required, required - passed
    print(f"Verified {len(passed)}/{len(required)} documented operations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--health-only",
        action="store_true",
        help="Report startup readiness without credentials or writes",
    )
    mode.add_argument(
        "--public-demo",
        action="store_true",
        help="Create one isolated demo order and verify real rider expiry without operator credentials",
    )
    args = parser.parse_args()
    main(
        local=os.getenv("TOMATO_ISOLATED") == "1",
        health_only=args.health_only,
        public_demo=args.public_demo,
    )
