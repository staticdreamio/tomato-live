"""Check every documented operation on a deployment you own."""

import os
import re
import time
from urllib.parse import urlparse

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


def main(local=False):
    target = urlparse(URL)
    if (
        target.scheme != "https"
        and not (
            local
            and target.hostname == "127.0.0.1"
            and os.getenv("TOMATO_ISOLATED") == "1"
        )
        or target.hostname is None
        or target.path not in ("", "/")
    ):
        raise ValueError("Set BASE_URL to the authorized HTTPS deployment origin")
    if not os.getenv("ADMIN_TOKEN"):
        os.environ["ADMIN_TOKEN"] = jwt.encode(
            {"role": "admin", "sub": "smoke-check", "exp": int(time.time()) + 300},
            os.environ["JWT_SECRET"],
            algorithm="HS256",
        )
    with httpx.Client(base_url=URL, timeout=120) as client:
        root = client.get("/", follow_redirects=True)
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
                assert isinstance(response.json()["offers"], list)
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
        demo()
    finally:
        httpx.Client.send = original
    assert passed == required, required - passed
    print(f"Verified {len(passed)}/{len(required)} documented operations")


if __name__ == "__main__":
    main()
