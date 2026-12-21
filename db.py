import os
import time
import secrets
from pathlib import Path
from dotenv import load_dotenv
import jwt
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

load_dotenv()


def configure(conn):
    if os.getenv("TOMATO_SCHEMA") == "private":
        conn.execute("set search_path to tomato, extensions, pg_catalog")
        conn.commit()
    elif os.getenv("TOMATO_SCHEMA") == "tomato_live_web":
        conn.execute("set search_path to tomato_live_web, extensions, pg_catalog")
        conn.commit()


pool = ConnectionPool(
    os.environ["DATABASE_URL"],
    min_size=1,
    max_size=8,
    kwargs={"row_factory": dict_row},
    configure=configure,
    open=False,
    timeout=5,
)
key = os.environ["JWT_SECRET"]
if len(key) < 32:
    raise ValueError("JWT_SECRET requires at least 32 characters")


def uid():
    return secrets.token_hex(12)


def token(id, role):
    return jwt.encode(
        dict(sub=id, role=role, exp=int(time.time()) + 86400), key, algorithm="HS256"
    )


def one(d, sql, *args):
    return d.execute(sql, args).fetchone()


def event(d, o, kind, **data):
    d.execute(
        "insert into events(o,kind,detail) values(%s,%s,%s)", (o, kind, Jsonb(data))
    )


def migrate():
    with pool.connection() as d:
        d.execute("select pg_advisory_xact_lock(803401)")
        d.execute("create table if not exists migrations(version text primary key)")
        for path in sorted(Path(__file__).parent.glob("[0-9]*.sql")):
            if not one(d, "select version from migrations where version=%s", path.name):
                d.execute(path.read_text())
                d.execute("insert into migrations values(%s)", (path.name,))


if __name__ == "__main__":
    pool.open()
    migrate()
    pool.close()
