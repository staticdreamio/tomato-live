"""Isolated second API process for shared SQL counters and cross-process SSE."""

import json
import os
import socket
import subprocess
import sys
import time

import httpx
from test_live import fixture, ready, wait, accept, move, ping, auth, sql


def main():
    if os.getenv("TOMATO_ISOLATED") != "1":
        sys.exit("Use local.py")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api:app",
            "--port",
            str(port),
            "--no-access-log",
        ],
        env=dict(os.environ, ENABLE_EVAL="0", RPM="2"),
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}/api/", timeout=10
        ) as second:
            for _ in range(60):
                try:
                    if second.get(f"http://127.0.0.1:{port}/health").is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            assert proc.poll() is None
            p, s, c, b, (r,) = fixture(55)
            assert (
                second.post(
                    "eval/actors",
                    json=dict(near=p, riders=0, restaurants=0, customers=1),
                ).status_code
                == 404
            )
            if time.time() % 60 > 54:
                time.sleep(6)
            o = ready(c, s, p)
            accept(r, wait(r)[0]).raise_for_status()
            path = "orders/" + o["id"]
            with second.stream("GET", path + "/track", headers=auth(c)) as stream:
                stream.raise_for_status()
                frames = (
                    json.loads(line[6:])
                    for line in stream.iter_lines()
                    if line.startswith("data: ")
                )
                assert next(frames)["location"]["lat"] == 55
                ping(r, dict(lat=55.001, lng=12)).raise_for_status()
                assert next(frames)["location"]["lat"] == 55.001
            limited = second.get(path, headers=auth(c))
            assert (
                limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
            )
            assert second.get(path, headers=auth(b)).status_code == 403
            sql(
                "update limits set minute=minute-1 where actor=%s returning hits",
                c["id"],
            )
            assert second.get(path, headers=auth(c)).status_code == 200
            move(o, s, "CANCELLED").raise_for_status()
            print(
                "PASS disabled actor hook, movement across processes, shared throttle, actor isolation, minute reset"
            )
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
