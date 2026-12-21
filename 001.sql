CREATE EXTENSION IF NOT EXISTS cube;
CREATE EXTENSION IF NOT EXISTS earthdistance;
CREATE TABLE actors(id text PRIMARY KEY, role text NOT NULL, capacity int NOT NULL, lat float8, lng float8);
CREATE TABLE positions(r text PRIMARY KEY REFERENCES actors, lat float8, lng float8, seen timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE INDEX geo ON positions USING gist(ll_to_earth(lat,lng));
CREATE TABLE slots(r text REFERENCES actors,n int, PRIMARY KEY(r,n));
CREATE TABLE orders(id text PRIMARY KEY,c text REFERENCES actors,s text REFERENCES actors,
 k text, payload jsonb, total bigint NOT NULL CHECK(total>0), status text DEFAULT 'PLACED',
 paid bool DEFAULT false, rider text REFERENCES actors, changed timestamptz DEFAULT clock_timestamp(), UNIQUE(c,k));
CREATE TABLE payments(id text PRIMARY KEY,o text UNIQUE REFERENCES orders);
CREATE TABLE offers(id text PRIMARY KEY,o text REFERENCES orders,r text,n int,
 state text NOT NULL, deadline timestamptz DEFAULT clock_timestamp()+interval '30 seconds',
 created timestamptz DEFAULT clock_timestamp(), wave int, FOREIGN KEY(r,n) REFERENCES slots);
CREATE UNIQUE INDEX exclusive_order ON offers(o) WHERE state IN ('pending','active');
CREATE UNIQUE INDEX exclusive_slot ON offers(r,n) WHERE state IN ('pending','active');
CREATE UNIQUE INDEX unique_winner ON offers(o) WHERE state IN ('active','done');
CREATE INDEX history ON offers(o,wave);
CREATE TABLE jobs(o text PRIMARY KEY REFERENCES orders,due timestamptz DEFAULT clock_timestamp(),wave int DEFAULT 0, failures int DEFAULT 0);
CREATE INDEX due_jobs ON jobs(due);
CREATE TABLE events(seq bigserial PRIMARY KEY,o text REFERENCES orders,kind text, detail jsonb, at timestamptz DEFAULT clock_timestamp());
CREATE INDEX timeline ON events(o,seq);
CREATE TABLE limits(actor text PRIMARY KEY, minute bigint, hits int);
CREATE TABLE heartbeat(id text PRIMARY KEY, seen timestamptz);
