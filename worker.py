import os
import time
import logging
from db import pool, one, event, uid

BASE = float(os.getenv("RADIUS_M", "3000"))
MAX = float(os.getenv("MAX_RADIUS_M", "6000"))


CLAIM = "select * from jobs where due<=clock_timestamp() and failures<5 order by due,o limit 1 for update skip locked"


def dispatch(d, j):
    o = j["o"]
    order = one(d, "select * from orders where id=%s for update", o)
    if order["status"] != "READY" or order["rider"]:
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
        event(d, o, "expired", r=old["r"], slot=old["n"])
    shop = one(
        d,
        "select ll_to_earth(lat,lng)::cube as point,lat,lng from actors where id=%s",
        order["s"],
    )
    center = shop["point"]
    pressure = one(
        d,
        """select count(*) as waiting from jobs j join orders a on a.id=j.o join actors s on s.id=a.s
 where j.due<=clock_timestamp() and j.failures<5 and a.status='READY' and a.rider is null and earth_distance(ll_to_earth(s.lat,s.lng),%s::earth)<=%s""",
        center,
        BASE,
    )["waiting"]
    free = one(
        d,
        """select count(*) as n from slots x join positions p using(r) where seen>clock_timestamp()-interval '60 seconds'
 and not exists(select from offers where o=%s and r=x.r and wave=%s)
 and earth_distance(ll_to_earth(lat,lng),%s::earth)<=%s and not exists
 (select from offers f where f.r=x.r and f.n=x.n and state in ('pending','active'))""",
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
               and r<>all(%s::text[])
               and not exists(select from offers where o=%s and r=p.r and wave=%s)
               and exists(select from slots x where x.r=p.r and not exists
                   (select from offers f where f.r=x.r and f.n=x.n
                    and state in ('pending','active')))
             order by meters,r limit 1 for update of p skip locked
            """,
            center,
            center,
            radius,
            center,
            radius,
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
            "insert into offers(id,o,r,n,state,wave) values(%s,%s,%s,%s,'pending',%s) returning deadline",
            uid(),
            o,
            r,
            slot["n"],
            j["wave"],
        )
        d.execute("update jobs set due=%s where o=%s", (deadline["deadline"], o))
        event(
            d,
            o,
            "offered",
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
        "update jobs set wave=wave+1,due=clock_timestamp()+least(30,2+wave)*interval '1 second' where o=%s",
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
            return False
        try:
            with d.transaction():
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
