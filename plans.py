"""Collect plans from the dispatch implementation without committing fixture rows."""

import os
import sys
import psycopg
from psycopg.rows import dict_row
import worker

if os.getenv("TOMATO_ISOLATED") != "1":
    sys.exit("run via local.py")
original = worker.one


def explain(d, sql, *args):
    if any(
        fragment in sql
        for fragment in ("as waiting", "as n from slots", "as meters", "order by due")
    ):
        print(sql.strip())
        for row in d.execute("explain (analyze,buffers) " + sql, args):
            print(row["QUERY PLAN"])
    return original(d, sql, *args)


with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as d:
    d.execute("""
    insert into actors values ('s','restaurant',2,0,0),('c','customer',2,0,0);
    insert into actors select 'r'||n,'rider',2,n*.0001,0 from generate_series(1,100) n;
    insert into positions(r,lat,lng) select id,lat,lng from actors where role='rider';
    insert into slots select id,n from actors cross join generate_series(1,2) n where role='rider';
    insert into orders(id,c,s,total,status,paid) select 'o'||n,'c','s',250,'READY',true from generate_series(1,300) n;
    insert into jobs(o) select id from orders;
    analyze actors; analyze positions; analyze orders; analyze slots; analyze jobs;
    """)
    worker.one = explain
    job = explain(d, worker.CLAIM)
    worker.dispatch(d, job)
    d.rollback()
