import os
import time
import logging
from psycopg.errors import LockNotAvailable
from db import pool, one, event, uid

BASE = float(os.getenv("RADIUS_M", "3000"))
MAX = float(os.getenv("MAX_RADIUS_M", "6000"))


# Obsolete exhausted jobs must still reach dispatch for cleanup. Lock jobs
# before orders, including when cancellation races with a failing attempt.
CLAIM = """select * from jobs j where due<=clock_timestamp() and
 (failures<5 or not exists(select from orders o where o.id=j.o
   and o.status='READY' and o.rider is null))
 order by due,o limit 1 for update of j skip locked"""


# Hints shorten backoff only. The usual locked search decides every offer.
# Bound the work and skip jobs held by another worker. Lost or stale hints
# are harmless because every sleeping job still has a retry deadline.
WAKE = """
with changes as (
 delete from supply_changes where r in (
    select r from supply_changes limit 16 for update skip locked
 ) returning r
), available as materialized (
 select a.dispatch_group,ll_to_earth(p.lat,p.lng) as point
 from changes c join positions p on p.r=c.r join actors a on a.id=p.r
 where p.seen>now()-interval '60 seconds' and exists (
   select from slots x where x.r=p.r and not exists (
     select from offers f where f.r=x.r and f.n=x.n and state in ('pending','active')))
), wake as (
 select j.o from jobs j join orders ord on ord.id=j.o join actors s on s.id=ord.s
 where j.sleeping and j.failures<5 and ord.status='READY' and ord.rider is null
 and exists (select from available a where a.dispatch_group=s.dispatch_group
    and earth_distance(a.point,ll_to_earth(s.lat,s.lng))<=%s)
 order by ord.changed,j.o limit 16 for update of j skip locked
)
update jobs set due=clock_timestamp(),sleeping=false where o in (select o from wake)
returning o"""


def dispatch(d, j):
    # The job lock predates both savepoints. If a ping owns the best
    # position, roll back the whole attempt (including any expiry), then
    # re-evaluate eligibility from scratch. A held row cannot stall the city.
    try:
        with d.transaction():
            _attempt(d, j, skip_busy=False)
    except LockNotAvailable:
        time.sleep(0.04)
        with d.transaction():
            _attempt(d, j, skip_busy=True)


def _attempt(d, j, skip_busy):
    o = j["o"]
    order = one(d, "select * from orders where id=%s for update", o)
    if order["status"] != "READY" or order["rider"]:
        if j["failures"] >= 5:
            event(d, o, "obsolete_job", failures=j["failures"])
        d.execute("delete from jobs where o=%s", (o,))
        return
    old = one(d, "select * from offers where o=%s and state='pending'", o)
    if old:
        if not one(
            d,
            "update offers set state='expired' where id=%s and deadline<=clock_timestamp() returning id",
            old["id"],
        ):
            return
        event(d, o, "expired", offer_id=old["id"], r=old["r"], slot=old["n"])
    shop = one(
        d,
        "select ll_to_earth(lat,lng)::cube as point,lat,lng,dispatch_group from actors where id=%s",
        order["s"],
    )
    center = shop["point"]
    pressure = one(
        d,
        """select count(*) as waiting from jobs j join orders a on a.id=j.o join actors s on s.id=a.s
 where j.due<=clock_timestamp() and j.failures<5 and a.status='READY' and a.rider is null and s.dispatch_group=%s and earth_distance(ll_to_earth(s.lat,s.lng),%s::earth)<=%s""",
        shop["dispatch_group"],
        center,
        BASE,
    )["waiting"]
    free = one(
        d,
        """select count(*) as n from slots x join positions p using(r) join actors rider on rider.id=p.r where rider.dispatch_group=%s and seen>clock_timestamp()-interval '60 seconds'
 and not exists(select from offers where o=%s and r=x.r and wave=%s)
 and earth_distance(ll_to_earth(p.lat,p.lng),%s::earth)<=%s and not exists
 (select from offers f where f.r=x.r and f.n=x.n and state in ('pending','active'))""",
        shop["dispatch_group"],
        o,
        j["wave"],
        center,
        BASE,
    )["n"]
    radius = MAX if pressure > free else BASE
    # Return only the nearest eligible row over the network. Recheck the slot
    # with a fresh READ COMMITTED snapshot after acquiring the position lock.
    skipped = []
    while True:
        candidate = one(
            d,
            """
            select r, earth_distance(ll_to_earth(lat,lng),%s::earth) as meters
              from positions p
             where seen>clock_timestamp()-interval '60 seconds'
               and ll_to_earth(lat,lng)<@earth_box(%s::earth,%s)
               and earth_distance(ll_to_earth(lat,lng),%s::earth)<=%s
               and exists(select from actors a where a.id=p.r and a.dispatch_group=%s)
               and r<>all(%s::text[])
               and not exists(select from offers where o=%s and r=p.r and wave=%s)
               and exists(select from slots x where x.r=p.r and not exists
                   (select from offers f where f.r=x.r and f.n=x.n
                    and state in ('pending','active')))
             order by meters,r limit 1 for update of p
            """
            + (" skip locked" if skip_busy else " nowait"),
            center,
            center,
            radius,
            center,
            radius,
            shop["dispatch_group"],
            skipped,
            o,
            j["wave"],
        )
        if not candidate:
            if radius < MAX:
                radius = MAX
                continue
            break
        r = candidate["r"]
        skipped.append(r)
        slot = one(
            d,
            """select n from slots x where r=%s and not exists
  (select from offers f where f.r=x.r and f.n=x.n and state in ('pending','active')) order by n limit 1""",
            r,
        )
        if not slot:
            continue
        deadline = one(
            d,
            "insert into offers(id,o,r,n,state,wave) values(%s,%s,%s,%s,'pending',%s) returning deadline,id",
            uid(),
            o,
            r,
            slot["n"],
            j["wave"],
        )
        d.execute(
            "update jobs set due=%s,sleeping=false where o=%s",
            (deadline["deadline"], o),
        )
        event(
            d,
            o,
            "offered",
            offer_id=deadline["id"],
            r=r,
            slot=slot["n"],
            wave=j["wave"],
            pressure=pressure,
            free=free,
            radius=radius,
            meters=candidate["meters"],
        )
        return
    d.execute(
        "update jobs set sleeping=true,wave=wave+1,due=clock_timestamp()+least(30,2+wave)*interval '1 second' where o=%s",
        (o,),
    )
    recent = one(d, "select kind from events where o=%s order by seq desc limit 1", o)
    if not recent or recent["kind"] != "no_candidate":
        event(d, o, "no_candidate")


def tick():
    with pool.connection() as d:
        j = one(
            d,
            CLAIM,
        )
        if not j:
            return one(d, WAKE, MAX) is not None
        try:
            dispatch(d, j)
        except Exception:
            logging.exception("dispatch failed")
            d.execute(
                "update jobs set failures=failures+1,due=now()+interval '1 second' where o=%s",
                (j["o"],),
            )
        return True


def run():
    pool.open()
    last = 0
    busy_until = 0
    idle = 0.05
    while True:
        if time.monotonic() - last > 2:
            with pool.connection() as d:
                d.execute(
                    "insert into heartbeat values('worker',now()) on conflict(id) do update set seen=now()"
                )
            last = time.monotonic()
        if tick():
            idle = 0.05
            busy_until = time.monotonic() + 3
        else:
            time.sleep(idle)
            idle = min(idle * 1.5, 0.1 if time.monotonic() < busy_until else 0.5)


if __name__ == "__main__":
    run()
