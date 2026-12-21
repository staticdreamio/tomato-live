"""Check every documented operation on a deployment you own."""

import os
import re
import time
from urllib.parse import urlparse

import httpx
import jwt

from demo import demo
from simulate import URL


def main():
    target = urlparse(URL)
    if (
        target.scheme != "https"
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
        assert root.is_success and root.url.path == "/docs"
        schema = client.get("/openapi.json").raise_for_status().json()
    required = {
        (method.upper(), path)
        for path, ops in schema["paths"].items()
        for method in ops
        if method in {"get", "post", "put", "delete", "patch"}
    }
    passed = set()
    original = httpx.Client.send

    def record(self, request, *args, **kwargs):
        assert request.url.host == target.hostname
        response = original(self, request, *args, **kwargs)
        if response.is_success:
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
