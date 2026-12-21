"""Run migrations and supervise API and dispatch on one free web instance."""

import os
import subprocess
import signal
import sys
import time


def main():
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
    main()
