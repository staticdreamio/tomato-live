"""Isolated test cluster launcher for PostgreSQL 17 installed on PATH."""

import os
import subprocess as sp
import sys
import secrets
import pathlib
import time
import socket


def run(*args):
    sp.run(args, check=True)


studio = os.getenv("TEST_PROFILE", "default") == "studio"
port = int(os.getenv("TEST_PORT", "8765"))
pgport = int(os.getenv("TEST_PGPORT", "55432"))
cluster = f".pg-test-{pgport}"
# All clients use TCP. Packaged Linux servers may default to a socket
# directory writable only by the system postgres account.
server_options = f"-p {pgport} -h 127.0.0.1 -c max_connections=100"
if os.name == "posix":
    server_options += " -c unix_socket_directories="
for number in (port, pgport):
    with socket.socket() as probe:
        if os.name == "posix":
            # Match PostgreSQL and Uvicorn after a previous run left TIME_WAIT
            # sockets. A live listener still prevents binding this address.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", number))
if not pathlib.Path(cluster, "PG_VERSION").exists():
    run(
        "initdb",
        "-D",
        cluster,
        "-U",
        "tomato",
        "-A",
        "trust",
        "-E",
        "UTF8",
        "--locale=C",
    )
os.environ.update(
    DATABASE_URL=f"postgresql://tomato@127.0.0.1:{pgport}/postgres",
    JWT_SECRET=secrets.token_hex(32),
    WEBHOOK_SECRET=secrets.token_hex(32),
    ENABLE_EVAL="1",
    BASE_URL=f"http://127.0.0.1:{port}",
    MODEL_ENABLED="0",
    PYTHON_DOTENV_DISABLED="1",
    LOCAL_RATE_LIMITS="1" if studio else "0",
    ADMIN_TOKEN="",
    TOMATO_SCHEMA="",
    RADIUS_M="3000",
    MAX_RADIUS_M="6000",
    RPM="1200",
    TOMATO_ISOLATED="1",
)
run(
    "pg_ctl",
    "-D",
    cluster,
    "-l",
    f"pg-{pgport}.log",
    "-o",
    server_options,
    "start",
)
procs = []
try:
    import psycopg

    name = "run_" + secrets.token_hex(6)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute("create database " + name)
    os.environ["DATABASE_URL"] = (
        os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/" + name
    )
    recovery = sys.argv[1:] == ["recovery"]
    if recovery:
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute("create table migrations(version text primary key)")
            for version in ("001.sql", "002.sql"):
                conn.execute(pathlib.Path(version).read_text())
                conn.execute("insert into migrations values(%s)", (version,))
            conn.execute("insert into actors values ('persist','customer',2,0,0)")
    run(sys.executable, "db.py")
    run(sys.executable, "db.py")
    workers = 1 if studio else 2
    print(
        f"Private profile: {workers} worker(s), rate limits {'local' if studio else 'SQL'}",
        flush=True,
    )
    for command in [
        *([["worker.py"]] * workers),
        ["-m", "uvicorn", "api:app", "--port", str(port), "--no-access-log"],
    ]:
        procs.append(sp.Popen([sys.executable, *command]))
    import httpx

    for _ in range(60):
        try:
            if httpx.get(os.environ["BASE_URL"] + "/health").is_success:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    else:
        raise RuntimeError("Startup failed")
    if recovery:
        import httpx

        def health():
            return httpx.get(os.environ["BASE_URL"] + "/health", timeout=10).status_code

        for proc in procs[:workers]:
            proc.terminate()
            proc.wait(timeout=10)
        time.sleep(11)
        assert health() == 503
        print("Stale heartbeat rejected")
        run("pg_ctl", "-D", cluster, "stop", "-m", "fast")
        try:
            assert health() == 503
            print("Outage rejected")
        finally:
            run(
                "pg_ctl",
                "-D",
                cluster,
                "-l",
                f"pg-{pgport}.log",
                "-o",
                server_options,
                "start",
            )
        procs.append(sp.Popen([sys.executable, "worker.py"]))
        for _ in range(15):
            if health() == 200:
                break
            time.sleep(1)
        assert health() == 200
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            assert conn.execute("select id from actors where id='persist'").fetchone()
            assert conn.execute("select count(*) from migrations").fetchone()[0] == len(
                list(pathlib.Path(".").glob("[0-9]*.sql"))
            )
        print("Upgrade, rerun, persistent actor and worker recovery passed")
    elif sys.argv[1:3] == ["simulate.py", "fault"]:
        # Only restart a process owned by this launcher.
        marker = pathlib.Path(cluster, name + ".restart")
        os.environ["RESTART_MARKER"] = str(marker)
        child = sp.Popen([sys.executable, *sys.argv[1:]])
        procs.append(child)
        while child.poll() is None:
            if marker.exists():
                procs[0].terminate()
                procs[0].wait(timeout=10)
                procs[0] = sp.Popen([sys.executable, "worker.py"])
                time.sleep(1)
                assert procs[0].poll() is None
                marker.unlink()
            time.sleep(0.1)
        if child.returncode:
            raise SystemExit(child.returncode)
    else:
        run(sys.executable, *sys.argv[1:])
    run(sys.executable, "audit.py")
finally:
    for p in procs:
        p.terminate()
        p.wait()
    run("pg_ctl", "-D", cluster, "stop", "-m", "fast")
