"""Run migrations and supervise API and dispatch on one free web instance."""

import os
import subprocess
import signal
import sys
import time
from pathlib import Path


def local_database():
    """Use a private Unix socket for the disposable free preview only."""
    folder = Path("/home/tomato/store")
    folder.mkdir(mode=0o700, exist_ok=True)
    data = folder / "pg"
    if not (data / "PG_VERSION").exists():
        subprocess.run(
            [
                "initdb",
                "-D",
                str(data),
                "-U",
                "tomato",
                "-E",
                "UTF8",
                "--locale=C",
                "--auth-local=trust",
                "--auth-host=reject",
            ],
            check=True,
        )
    subprocess.run(
        [
            "pg_ctl",
            "-D",
            str(data),
            "-o",
            f"-h '' -k {folder} -c shared_buffers=32MB -c max_connections=30",
            "-w",
            "start",
        ],
        check=True,
    )
    os.environ["DATABASE_URL"] = f"dbname=postgres user=tomato host={folder}"
    return data


def main():
    os.environ.setdefault("LOCAL_RATE_LIMITS", "1")
    subprocess.run([sys.executable, "db.py"], check=True)
    children = []

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        for command in [
            ["worker.py"],
            [
                "-m",
                "uvicorn",
                "api:app",
                "--host",
                "0.0.0.0",
                "--port",
                os.getenv("PORT", "7860"),
                "--no-access-log",
            ],
        ]:
            children.append(subprocess.Popen([sys.executable, *command]))
        while all(p.poll() is None for p in children):
            time.sleep(1)
        raise SystemExit(1)
    finally:
        for p in children:
            if p.poll() is None:
                p.terminate()
        for p in children:
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    local = None
    if not os.getenv("DATABASE_URL") and os.getenv("DISPOSABLE_PREVIEW") == "1":
        local = local_database()
    try:
        main()
    finally:
        if local:
            subprocess.run(["pg_ctl", "-D", str(local), "-m", "fast", "stop"])
