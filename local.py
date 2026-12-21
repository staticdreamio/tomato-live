"""Isolated test cluster launcher for PostgreSQL 17 installed on PATH."""

import os
import subprocess as sp
import sys
import secrets
import pathlib
import time


def run(*args):
    sp.run(args, check=True)


if not pathlib.Path(".pg/PG_VERSION").exists():
    run(
        "initdb", "-D", ".pg", "-U", "tomato", "-A", "trust", "-E", "UTF8", "--locale=C"
    )
os.environ.update(
    DATABASE_URL="postgresql://tomato@127.0.0.1:55432/postgres",
    JWT_SECRET=secrets.token_hex(32),
    WEBHOOK_SECRET=secrets.token_hex(32),
    ENABLE_EVAL="1",
    BASE_URL="http://127.0.0.1:8765",
    MODEL_ENABLED="0",
)
run("pg_ctl", "-D", ".pg", "-l", "pg.log", "-o", "-p 55432 -h 127.0.0.1", "start")
procs = []
try:
    import psycopg

    name = "run_" + secrets.token_hex(6)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute("create database " + name)
    os.environ["DATABASE_URL"] = (
        os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/" + name
    )
    run(sys.executable, "db.py")
    for command in [
        ["worker.py"],
        ["worker.py"],
        ["-m", "uvicorn", "api:app", "--port", "8765", "--no-access-log"],
    ]:
        procs.append(sp.Popen([sys.executable, *command]))
    import httpx

    for _ in range(60):
        try:
            if httpx.get("http://127.0.0.1:8765/health").is_success:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    else:
        raise RuntimeError("Startup failed")
    run(sys.executable, *sys.argv[1:])
    run(sys.executable, "audit.py")
finally:
    for p in procs:
        p.terminate()
        p.wait()
    run("pg_ctl", "-D", ".pg", "stop", "-m", "fast")
