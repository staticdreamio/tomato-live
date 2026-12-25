import os
import asyncio
import psycopg
from collections import defaultdict

from contextlib import contextmanager
from psycopg import OperationalError
from psycopg_pool import PoolTimeout
import time
import json
import hmac
import re
import logging
import math
import threading
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from fastapi import FastAPI, Request, Depends, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.openapi.docs import (
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from pathlib import Path
from starlette.exceptions import HTTPException as StarError
from pydantic import BaseModel, Field, ValidationError
import jwt
from db import pool, one, key, token, uid, event, Jsonb
from support import answer
import contracts as out
from fastapi import Query


# Accessed only by this process's event loop. One wake bit per reader.
readers = defaultdict(set)


def wake(order_id):
    for signal in readers.get(order_id, ()):
        signal.set()


def listen(loop, stop):
    while not stop.is_set():
        try:
            with psycopg.connect(
                os.environ["DATABASE_URL"], autocommit=True, connect_timeout=3
            ) as conn:
                conn.execute("listen tomato_tracking")
                while not stop.is_set():
                    for notice in conn.notifies(timeout=1, stop_after=64):
                        loop.call_soon_threadsafe(wake, notice.payload)
        except psycopg.Error:
            logging.warning("tracking_listener=disconnected")
            stop.wait(1)


@asynccontextmanager
async def lifespan(app):
    pool.open()
    stop = threading.Event()
    thread = threading.Thread(
        target=listen, args=(asyncio.get_running_loop(), stop), daemon=True
    )
    thread.start()
    try:
        yield
    finally:
        stop.set()
        await asyncio.to_thread(thread.join, 4)
        pool.close()


app = FastAPI(
    title="Tomato Live",
    docs_url=None,
    lifespan=lifespan,
    description="Create synthetic actors first. Authorize with the relevant bearer token. Prices use integer minor units.",
    responses={
        code: {
            "model": out.Problem,
            **(
                {
                    "headers": {
                        "Retry-After": {
                            "description": "Seconds until the next minute window",
                            "schema": {"type": "integer", "minimum": 1},
                        }
                    }
                }
                if code == 429
                else {}
            ),
            "description": message,
            "content": {
                "application/json": {
                    "example": {
                        "error": {
                            "code": str(code),
                            "message": message,
                            "details": {},
                            "request_id": "example",
                        }
                    }
                }
            },
        }
        for code, message in [
            (401, "Invalid token"),
            (403, "Forbidden"),
            (404, "Resource missing"),
            (405, "Method not allowed"),
            (409, "Conflict"),
            (500, "Internal error"),
            (503, "Service unavailable"),
            (422, "Invalid input"),
            (429, "Rate limit"),
        ]
    },
)


def check(ok, status=409, msg="Conflict"):
    if not ok:
        raise HTTPException(status, msg)


def error(req, status, msg, details=None, headers=None):
    return JSONResponse(
        {
            "error": {
                "code": str(status),
                "message": msg,
                "details": details or {},
                "request_id": req.state.id,
            }
        },
        status_code=status,
        headers=headers,
    )


@app.middleware("http")
async def trace(req, call_next):
    req.state.id = uid()
    try:
        res = await call_next(req)
    except (OperationalError, PoolTimeout):
        res = error(req, 503, "Database unavailable")
    except Exception as exc:
        logging.error("request_id=%s exception=%s", req.state.id, type(exc).__name__)
        res = error(req, 500, "Internal error")
    res.headers["X-Request-ID"] = req.state.id
    if req.url.path == "/health":
        # A cached startup error can strand a tab after the worker recovers.
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(StarError)
async def failed(req, exc):
    return error(req, exc.status_code, exc.detail, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return error(
        req, 422, "Invalid input", {"fields": [e["loc"] for e in exc.errors()]}
    )


_window = -1
_hits = {}
_limit_lock = threading.Lock()


def throttle(id, limit):
    # Single-process preview only. Multi-process installations share SQL counters.
    global _window
    if os.getenv("LOCAL_RATE_LIMITS") == "1":
        minute = int(time.time()) // 60
        with _limit_lock:
            if _window != minute:
                _hits.clear()
                _window = minute
            hits = _hits[id] = _hits.get(id, 0) + 1
    else:
        hits = shared_hits(id)
    if hits > limit:
        raise HTTPException(
            429, "Rate limit", headers={"Retry-After": str(60 - int(time.time()) % 60)}
        )


def shared_hits(id):
    with pool.connection() as d:
        hits = one(
            d,
            """insert into limits values(%s,floor(extract(epoch from now())/60),1)
  on conflict(actor) do update set hits=case when limits.minute=excluded.minute then limits.hits+1 else 1 end,minute=excluded.minute returning hits""",
            id,
        )["hits"]
    return hits


def auth(
    b: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
):
    check(b, 401, "Bearer required")
    try:
        a = jwt.decode(
            b.credentials,
            key,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")
    throttle(a["sub"], int(os.getenv("RPM", "1200")))
    return a


User = Annotated[dict, Depends(auth)]


def allow(ok):
    check(ok, 403, "Forbidden")


def rider(a, id):
    allow(a["role"] == "rider" and a["sub"] == id)


def owns_order(a, o):
    return a["role"] == "customer" and a["sub"] == o["c"]


WEB = Path(__file__).resolve().parent / "web"
app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/docs", include_in_schema=False)
def swagger_ui_html(request: Request):
    prefix = request.scope.get("root_path", "").rstrip("/")
    return get_swagger_ui_html(
        openapi_url=prefix + app.openapi_url,
        title=app.title + " - Swagger UI",
        swagger_css_url=prefix + "/static/docs.css",
        swagger_favicon_url=prefix + "/static/assets/tomato.svg",
        oauth2_redirect_url=prefix + app.swagger_ui_oauth2_redirect_url,
        swagger_ui_parameters=app.swagger_ui_parameters,
    )


@app.get(app.swagger_ui_oauth2_redirect_url, include_in_schema=False)
def swagger_ui_redirect():
    return get_swagger_ui_oauth2_redirect_html()


@app.get("/", include_in_schema=False)
def root():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/health", response_model=out.Health)
def health():
    with pool.connection() as d:
        row = one(
            d,
            "select exists(select from heartbeat where seen>now()-interval '10 seconds') as worker,(select count(*) from jobs j join orders o on j.o=o.id where failures>=5 and o.status='READY' and o.rider is null) as failed_jobs",
        )
        check(row["worker"] and not row["failed_jobs"], 503, "Worker unhealthy")
        return row


class Point(BaseModel, strict=True):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Actors(BaseModel, extra="forbid", strict=True):
    riders: int = Field(ge=0, le=500)
    restaurants: int = Field(ge=0, le=500)
    customers: int = Field(ge=0, le=500)
    near: Point = Field(examples=[{"lat": 19.076, "lng": 72.8777}])
    rider_capacity: int = Field(default=2, ge=1, le=20)
    isolated: bool = False


# Swagger otherwise uses each count's maximum, provisioning 1,500 actors.
ACTOR_EXAMPLE = {
    "riders": 2,
    "restaurants": 1,
    "customers": 1,
    "near": {"lat": 19.076, "lng": 72.8777},
    "rider_capacity": 2,
}


@app.post(
    "/api/eval/actors",
    response_model=out.ActorGroup,
    openapi_extra={
        "requestBody": {"content": {"application/json": {"example": ACTOR_EXAMPLE}}}
    },
)
def actors(x: Actors, request: Request):
    check(os.getenv("ENABLE_EVAL") == "1", 404, "Disabled")
    throttle("eval:" + request.client.host, 60)
    return provision(x, "eval-" + uid() if x.isolated else "")


def provision(x, group="", positions=None):
    result = {}
    with pool.connection() as d:
        for role in ["rider", "customer", "restaurant"]:
            rows = result[role + "s"] = []
            for _ in range(getattr(x, role + "s")):
                id = uid()
                item = dict(id=id, token=token(id, role))
                if role == "rider":
                    item["capacity"] = x.rider_capacity
                rows.append(item)
            if rows:
                ids = [row["id"] for row in rows]
                d.execute(
                    "insert into actors(id,role,capacity,lat,lng,dispatch_group) select unnest(%s::text[]),%s,%s,%s,%s,%s",
                    (ids, role, x.rider_capacity, x.near.lat, x.near.lng, group),
                )
                if role == "rider":
                    d.execute(
                        "insert into slots select r,n from unnest(%s::text[]) r cross join generate_series(1,%s) n",
                        (ids, x.rider_capacity),
                    )
                    d.execute(
                        "insert into positions(r,lat,lng) select unnest(%s::text[]),%s,%s",
                        (ids, x.near.lat, x.near.lng),
                    )
                    if positions:
                        for rider_id, pos in zip(ids, positions, strict=True):
                            d.execute(
                                "update positions set lat=%s,lng=%s where r=%s",
                                (pos["lat"], pos["lng"], rider_id),
                            )
    return result


@app.post("/demo/session", include_in_schema=False)
def demo_session(request: Request, preset: Literal["standard", "bonus"] = "standard"):
    check(os.getenv("ENABLE_EVAL") == "1", 404, "Disabled")
    throttle("demo:" + request.client.host, 60)
    shop = dict(lat=19.060, lng=72.833)
    if preset == "bonus":
        positions = [dict(lat=19.096, lng=72.833)]
        group = provision(
            Actors(riders=1, restaurants=1, customers=2, rider_capacity=2, near=shop),
            "demo-" + uid(),
            positions,
        )
        return dict(
            **group,
            shop=shop,
            positions=positions,
            dropoff=dict(lat=19.065, lng=72.833),
        )
    positions = [dict(lat=19.053, lng=72.830), dict(lat=19.092, lng=72.836)]
    actors = provision(
        Actors(riders=2, restaurants=1, customers=1, rider_capacity=1, near=shop),
        "demo-" + uid(),
        positions,
    )
    return dict(
        **actors, shop=shop, positions=positions, dropoff=dict(lat=19.065, lng=72.848)
    )


class Item(BaseModel, extra="forbid"):
    quantity: int = Field(gt=0, le=1000, strict=True)
    unit_price: int = Field(gt=0, le=100000000, strict=True)


class Dropoff(Point, extra="forbid"):
    pass


class Order(BaseModel, extra="forbid"):
    note: str | None = Field(default=None, max_length=500)
    restaurant_id: str
    items: list[Item] = Field(min_length=1, max_length=100)
    dropoff: Dropoff


def basic(o):
    return dict(
        id=o["id"],
        status=o["status"],
        total=o["total"],
        paid=o["paid"],
        rider_id=o["rider"],
    )


@app.post(
    "/api/orders",
    response_model=out.Summary,
    responses={
        200: {
            "content": {
                "application/json": {
                    "example": {
                        "id": "example",
                        "status": "PLACED",
                        "total": 250,
                        "paid": False,
                        "rider_id": None,
                    }
                }
            }
        }
    },
)
def create(
    x: Order,
    a: User,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=150)],
):
    """Retry the same body and Idempotency-Key for the original PLACED response."""
    allow(a["role"] == "customer")
    with pool.connection() as d:
        shop = one(
            d,
            """select s.id from actors s join actors c on s.dispatch_group=c.dispatch_group
            where s.id=%s and s.role='restaurant' and c.id=%s and c.role='customer'""",
            x.restaurant_id,
            a["sub"],
        )
        if not shop:
            check(
                not one(
                    d,
                    "select 1 from orders where c=%s and k=%s",
                    a["sub"],
                    idempotency_key,
                ),
                409,
                "Key reused with different order",
            )
            raise HTTPException(404, "Restaurant missing")
        body = x.model_dump(exclude_none=True)
        total = sum(i.quantity * i.unit_price for i in x.items)
        row = one(
            d,
            "insert into orders(id,c,s,k,payload,total) values(%s,%s,%s,%s,%s,%s) on conflict(c,k) do nothing returning id",
            uid(),
            a["sub"],
            x.restaurant_id,
            idempotency_key,
            Jsonb(body),
            total,
        )
        if row:
            event(d, row["id"], "PLACED", actor=a["sub"])
        o = one(
            d, "select * from orders where c=%s and k=%s", a["sub"], idempotency_key
        )
        check(o["payload"] == body, 409, "Key reused with different order")
        return dict(id=o["id"], status="PLACED", total=total, paid=False, rider_id=None)


def order(d, id, lock=True):
    o = one(d, "select * from orders where id=%s" + (" for update" if lock else ""), id)
    check(o, 404, "No such order")
    return o


class Data(BaseModel):
    order_id: str
    amount: int = Field(strict=True, gt=0)


class Payment(BaseModel):
    id: str = Field(min_length=1, max_length=150)
    type: Literal["payment.succeeded"]
    data: Data


def payment_schema():
    # An embedded request schema must not point at a document-level $defs.
    body = Payment.model_json_schema()
    body["properties"]["data"] = body.pop("$defs")["Data"]
    return body


@app.post(
    "/api/payments/webhook",
    response_model=out.Paid,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": payment_schema(),
                    "example": {
                        "id": "evt_1",
                        "type": "payment.succeeded",
                        "data": {"order_id": "id", "amount": 12500},
                    },
                }
            },
        }
    },
)
async def webhook(request: Request, x_signature: Annotated[str, Header()]):
    """X-Signature uses t=unix_seconds,v1=hex HMAC-SHA256 over timestamp, dot and exact body bytes. Replay returns 409."""
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(process_webhook, await request.body(), x_signature)


def process_webhook(raw, x_signature):
    m = re.fullmatch(r"t=([0-9]{1,12}),v1=([a-f0-9]{64})", x_signature)
    check(
        m
        and abs(time.time() - int(m[1])) <= 300
        and hmac.compare_digest(
            m[2],
            hmac.digest(
                os.environ["WEBHOOK_SECRET"].encode(),
                m[1].encode() + b"." + raw,
                "sha256",
            ).hex(),
        ),
        401,
        "Invalid signature",
    )
    try:
        x = Payment.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Bad event")
    return pay(x)


def demo_order(d, id, a):
    check(os.getenv("ENABLE_EVAL") == "1", 404, "Disabled")
    allow(a["role"] == "customer")
    o = one(
        d,
        """select o.id,o.total from orders o join actors c on c.id=o.c
        where o.id=%s and o.c=%s and starts_with(c.dispatch_group,'demo-')""",
        id,
        a["sub"],
    )
    check(o, 403, "Demo order required")
    return o


@app.post("/demo/orders/{id}/pay", include_in_schema=False)
def demo_payment(id: str, a: User):
    # Only a synthetic session owner can initiate this fixed mock transaction.
    with pool.connection() as d:
        o = demo_order(d, id, a)
    raw = json.dumps(
        dict(
            id="demo_" + id,
            type="payment.succeeded",
            data=dict(order_id=id, amount=o["total"]),
        )
    ).encode()
    stamp = str(int(time.time()))
    signature = hmac.digest(
        os.environ["WEBHOOK_SECRET"].encode(), stamp.encode() + b"." + raw, "sha256"
    ).hex()
    return process_webhook(raw, f"t={stamp},v1={signature}")


@app.get("/demo/orders/{id}/events", include_in_schema=False)
def demo_events(id: str, a: User):
    with consistent() as d:
        demo_order(d, id, a)
        return {
            "events": d.execute(
                "select kind,at,detail from events where o=%s order by seq", (id,)
            ).fetchall()
        }


def pay(x):
    with pool.connection() as d:
        o = order(d, x.data.order_id)
        check(
            o["status"] == "PLACED" and not o["paid"] and x.data.amount == o["total"],
            409,
            "Payment mismatch or duplicate",
        )
        check(
            one(
                d,
                "insert into payments values(%s,%s) on conflict do nothing returning id",
                x.id,
                o["id"],
            ),
            409,
            "Replay",
        )
        d.execute("update orders set paid=true where id=%s", (o["id"],))
        event(d, o["id"], "paid")
        return {"paid": True}


class Transition(BaseModel):
    status: Literal[
        "PLACED", "ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"
    ]


@app.post("/api/orders/{id}/status", response_model=out.Summary)
def status(id: str, x: Transition, a: User):
    with pool.connection() as d:
        o = order(d, id)
        to = x.status
        old = o["status"]
        shop = a["sub"] == o["s"] and a["role"] == "restaurant"
        if to == "CANCELLED":
            allow(
                shop or a["role"] == "admin" or (owns_order(a, o) and old == "PLACED")
            )
            check(old in ("PLACED", "ACCEPTED", "READY"))
        else:
            allow(
                shop
                if to in ("ACCEPTED", "READY")
                else a["sub"] == o["rider"] and a["role"] == "rider"
            )
            check(
                o["paid"]
                and {
                    "PLACED": "ACCEPTED",
                    "ACCEPTED": "READY",
                    "READY": "PICKED_UP",
                    "PICKED_UP": "DELIVERED",
                }.get(old)
                == to,
                409,
                "Illegal transition or unpaid",
            )
        if to == "READY":
            d.execute("insert into jobs(o) values(%s)", (id,))
        if to in ("CANCELLED", "DELIVERED"):
            claim = d.execute(
                "update offers set state=%s where o=%s and state in ('pending','active') returning id",
                ("done" if to == "DELIVERED" else "cancelled", id),
            ).fetchone()
        release = (
            {}
            if to not in ("CANCELLED", "DELIVERED")
            else {"offer_id": claim["id"] if claim else None}
        )
        event(d, id, to, actor=a["sub"], previous=old, **release)
        return basic(
            one(
                d,
                "update orders set status=%s,changed=clock_timestamp() where id=%s returning *",
                to,
                id,
            )
        )


@app.post("/api/riders/{id}/location", response_model=out.Ping)
def ping(id: str, x: Point, a: User):
    rider(a, id)
    with pool.connection() as d:
        updated = one(
            d,
            """insert into positions(r,lat,lng)
               select id,%s,%s from actors where id=%s and role='rider'
               on conflict(r) do update set lat=excluded.lat,lng=excluded.lng,seen=clock_timestamp()
               returning seen""",
            x.lat,
            x.lng,
            id,
        )
        check(updated, 404, "Rider missing")
        d.execute(
            "select pg_notify('tomato_tracking',id) from orders where rider=%s and status in ('READY','PICKED_UP')",
            (id,),
        )
        return {"ok": True, "seen": updated["seen"]}


@app.get("/api/riders/{id}/offers", response_model=out.Offers)
def offers(id: str, a: User):
    rider(a, id)
    with pool.connection() as d:
        return {
            "offers": d.execute(
                "select id offer_id,o order_id,deadline from offers where r=%s and state='pending' and deadline>clock_timestamp() order by created",
                (id,),
            ).fetchall()
        }


@app.post("/api/riders/{id}/offers/{offerId}/accept", response_model=out.Summary)
def accept(id: str, offerId: str, a: User):
    rider(a, id)
    with pool.connection() as d:
        f = one(d, "select o from offers where id=%s and r=%s", offerId, id)
        check(f, 404, "Offer missing")
        o = order(d, f["o"])
        if o["rider"] == id and one(
            d,
            "select id from offers where id=%s and state in ('active','done')",
            offerId,
        ):
            return basic(o)
        check(o["status"] == "READY" and not o["rider"])
        # A WHERE predicate on SELECT FOR UPDATE can run before a lock wait.
        one(d, "select r from positions where r=%s for update", id)
        one(d, "select id from offers where id=%s for update", offerId)
        check(
            one(
                d,
                "select r from positions where r=%s and lat is not null and lng is not null and seen>clock_timestamp()-interval '60 seconds'",
                id,
            ),
            409,
            "Offline",
        )
        check(
            one(
                d,
                "update offers set state='active' where id=%s and state='pending' and deadline>clock_timestamp() and exists(select from positions where r=offers.r and seen>clock_timestamp()-interval '60 seconds') returning id",
                offerId,
            ),
            409,
            "Expired or inactive",
        )
        event(d, f["o"], "assigned", r=id, offer_id=offerId)
        return basic(
            one(d, "update orders set rider=%s where id=%s returning *", id, f["o"])
        )


@contextmanager
def consistent():
    with pool.connection() as d:
        d.execute("set transaction isolation level repeatable read read only")
        yield d


def snapshot(id, a, owner=False):
    with pool.connection() as d:
        return read_snapshot(d, id, a, owner)


SNAPSHOT_SQL = """select o.*, now() as as_of, o.changed<now()-interval '15 minutes' as late, s.lat shop_lat,s.lng shop_lng,p.lat,p.lng,p.seen,
              p.seen<=now()-interval '60 seconds' stale,
              (select jsonb_agg(jsonb_build_object('id',b.id,'dropoff',b.payload->'dropoff'))
               from orders b where b.rider=o.rider and b.s=o.s and b.status=o.status
               and b.status in ('READY','PICKED_UP')) siblings
              from orders o join actors s on s.id=o.s left join positions p on p.r=o.rider
              """


def read_snapshot(d, id, a, owner=False):
    o = one(d, SNAPSHOT_SQL + " where o.id=%s", id)
    return snapshot_from_row(o, a, owner)


def snapshot_from_row(o, a, owner=False):
    check(o, 404, "No such order")
    allow(
        owns_order(a, o)
        or (
            not owner
            and (
                (a["role"] == "restaurant" and a["sub"] == o["s"])
                or (a["role"] == "rider" and a["sub"] == o["rider"])
                or a["role"] == "admin"
            )
        )
    )
    id = o["id"]
    info = basic(o)
    info["changed"] = o["changed"]
    info.update(location=None, eta_seconds=None, batch=False, stale=False)
    if o["status"] == "DELIVERED":
        info["eta_seconds"] = 0
    if o["rider"] and o["status"] in ("READY", "PICKED_UP"):
        p = {k: o[k] for k in ("lat", "lng", "seen")}
        if None in p.values():
            info["stale"] = True
            return info
        info["stale"] = o["stale"]
        info["location"] = p
        dest = o["payload"]["dropoff"]
        shop = {"lat": o["shop_lat"], "lng": o["shop_lng"]}

        def dist(u, v):
            a, b = map(math.radians, (u["lat"], v["lat"]))
            dl = math.radians(v["lng"] - u["lng"])
            h = (
                math.sin((b - a) / 2) ** 2
                + math.cos(a) * math.cos(b) * math.sin(dl / 2) ** 2
            )
            return 2 * 6378168 * math.asin(min(1, math.sqrt(h)))

        start = shop if o["status"] == "READY" else p
        length = dist(start, dest)
        siblings = o["siblings"] or []
        if len(siblings) == 2:
            stops = sorted(
                [
                    (
                        dist(start, b["dropoff"]),
                        b["id"],
                        b["dropoff"],
                    )
                    for b in siblings
                ]
            )
            gap = dist(stops[0][2], stops[1][2])
            if gap <= 800 and stops[0][0] + gap <= stops[1][0] + 400:
                info.update(batch=True, stop=1 if stops[0][1] == id else 2)
                if info["stop"] == 2:
                    length = stops[0][0] + gap + 150
        if not info["stale"]:
            info["eta_seconds"] = math.ceil(
                (length + (dist(p, shop) + 300 if o["status"] == "READY" else 0)) / 5
            )
    return info


@app.get(
    "/api/orders/{id}", response_model=out.Snapshot, response_model_exclude_unset=True
)
def read(id: str, a: User):
    return snapshot(id, a)


@app.get(
    "/api/orders/{id}/track",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                    "example": out.FRAME,
                }
            }
        }
    },
)
def track(id: str, a: User):
    first = snapshot(id, a, True)

    async def stream():
        signal = asyncio.Event()
        readers[id].add(signal)
        try:
            async for frame in frames(signal):
                yield frame
        finally:
            readers[id].discard(signal)
            if not readers[id]:
                del readers[id]

    async def frames(signal):
        import hashlib
        from starlette.concurrency import run_in_threadpool

        prev = None
        current = first
        heartbeat = time.monotonic() + 10
        while a["exp"] > time.time():
            data = out.Snapshot.model_validate(current).model_dump_json(
                exclude_unset=True
            )
            if prev != data:
                yield f"id: {hashlib.sha256(data.encode()).hexdigest()[:20]}\nevent: snapshot\ndata: {data}\n\n"
                prev = data
            elif time.monotonic() >= heartbeat:
                heartbeat = time.monotonic() + 10
                yield ": keepalive\n\n"
            if current["status"] in ("DELIVERED", "CANCELLED"):
                break
            try:
                await asyncio.wait_for(signal.wait(), timeout=0.5)
            except TimeoutError:
                pass
            signal.clear()
            current = await run_in_threadpool(snapshot, id, a, True)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class Question(BaseModel):
    order_id: str
    question: str = Field(min_length=1, max_length=500)


def load_evidence(d, rows, a):
    if not rows:
        return []
    snapshots = [snapshot_from_row(o, a, a["role"] != "admin") for o in rows]
    histories = defaultdict(list)
    for item in d.execute(
        """
        select ids.o,h.kind,h.at from unnest(%s::text[]) as ids(o)
        cross join lateral (
          select seq,kind,at from events where o=ids.o order by seq desc limit 12
        ) h order by ids.o,h.seq desc""",
        ([o["id"] for o in rows],),
    ):
        histories[item["o"]].append(dict(kind=item["kind"], at=item["at"]))
    return [
        explain(s, histories[o["id"]], o["late"], o["as_of"])
        for o, s in zip(rows, snapshots, strict=True)
    ]


def evidence(id, a):
    with consistent() as d:
        o = one(d, SNAPSHOT_SQL + " where o.id=%s", id)
        check(o, 404, "No such order")
        return load_evidence(d, [o], a)[0]


def explain(s, events, late, as_of):
    kinds = [e["kind"] for e in events]
    reason = "UNKNOWN"
    if s["stale"]:
        reason = "STALE_LOCATION"
    elif s["status"] == "READY" and not s["rider_id"]:
        if kinds and kinds[0] == "no_candidate":
            reason = "NO_ELIGIBLE_RIDER"
        elif "expired" in kinds:
            reason = "OFFER_TIMEOUT"
    elif late and s["status"] == "ACCEPTED":
        reason = "PREPARATION_OVERDUE"
    return dict(snapshot=s, reason=reason, timeline=events, as_of=as_of)


@app.post(
    "/api/support/ask", response_model=out.Reply, response_model_exclude_unset=True
)
def ask(x: Question, a: User):
    allow(a["role"] == "customer")
    throttle("support:" + a["sub"], 20)
    return answer(x.question, evidence(x.order_id, a))


@app.get(
    "/api/admin/delays", response_model=out.Delays, response_model_exclude_unset=True
)
def delays(
    a: User, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)
):
    """Oldest open orders first. Counts cover this page. Total covers all open orders."""
    from collections import Counter

    allow(a["role"] == "admin")
    with consistent() as d:
        total = one(
            d,
            "select count(*) as n from orders where status not in ('DELIVERED','CANCELLED')",
        )["n"]
        rows = load_evidence(
            d,
            d.execute(
                SNAPSHOT_SQL
                + """
            where o.status not in ('DELIVERED','CANCELLED')
            order by o.changed,o.id limit %s offset %s""",
                (limit, offset),
            ).fetchall(),
            a,
        )
    return dict(
        counts=Counter(row["reason"] for row in rows),
        orders=rows,
        total=total,
        count_scope="page",
        offset=offset,
        limit=limit,
        next_offset=offset + limit if offset + limit < total else None,
    )


@app.get("/api/admin/metrics", response_model=out.Metrics)
async def metrics(a: User):
    from starlette.concurrency import run_in_threadpool

    allow(a["role"] == "admin")
    row = await run_in_threadpool(measure)
    stats = pool.get_stats()
    row["pool_wait_ms"] = stats.get("requests_wait_ms", 0)
    row["pool_available"] = stats.get("pool_available", 0)
    row["active_streams"] = sum(map(len, readers.values()))
    return row


def measure():
    with pool.connection() as d:
        return one(
            d,
            """select (select count(*) from positions where seen<=now()-interval '60 seconds') stale,
  (select count(*) from offers f join orders o on o.id=f.o
    where (f.state='active' and (o.rider is distinct from f.r or o.status not in ('READY','PICKED_UP')))
       or (f.state='pending' and (o.rider is not null or o.status<>'READY'))) inconsistent_claims,
  (select count(*) from jobs j join orders o on j.o=o.id where failures>=5 and o.status='READY' and o.rider is null) failed_jobs,
  (select count(*) from jobs j join orders o on j.o=o.id where due<=now() and o.status='READY' and o.rider is null) backlog,
  (select count(*) from offers where state='expired') expired,
  (select max(extract(epoch from now()-due)) from jobs j join orders o on j.o=o.id where due<now() and o.status='READY' and o.rider is null) oldest_due_seconds,
  (select percentile_cont(.95) within group(order by extract(epoch from f.created-e.at))
  from (select o,min(at) created from events where kind='offered' group by o) f join events e on f.o=e.o where e.kind='READY') offer_p95_seconds""",
        )


@app.get("/api/riders/{id}/route", response_model=out.Route)
def route(id: str, a: User):
    """Return just this rider's active stops, ordered by recommended delivery sequence."""
    rider(a, id)
    with consistent() as d:
        rows = d.execute(
            "select id,s,payload from orders where rider=%s and status in ('READY','PICKED_UP') order by changed,id",
            (id,),
        ).fetchall()
        stops = []
        for row in rows:
            info = read_snapshot(d, row["id"], a)
            if info["status"] in ("READY", "PICKED_UP"):
                stops.append(
                    dict(
                        order_id=row["id"],
                        restaurant_id=row["s"],
                        dropoff=row["payload"]["dropoff"],
                        batch=info["batch"],
                        stop=info.get("stop", 1),
                        status=info["status"],
                        eta_seconds=info["eta_seconds"],
                    )
                )
        stops.sort(key=lambda item: item["stop"])
        for index, stop in enumerate(stops, 1):
            stop["batch_stop"] = stop["stop"] if stop["batch"] else None
            stop["stop"] = index
        return {"stops": stops}
