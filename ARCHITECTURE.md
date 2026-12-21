# How Tomato Live assigns a rider

```mermaid
flowchart LR
  C[Customer] --> A[FastAPI]
  S[Restaurant] --> A
  R[Rider] --> A
  P[Signed mock provider] --> A
  A --> D[(PostgreSQL)]
  D --> Q[Due jobs]
  Q --> W[Worker processes]
  W --> D
  A --> T[Support tools]
  A -->|SSE snapshots| C
```

## Data and transaction boundaries

Actors own orders as customer or restaurant. Each rider has one position and a fixed set of numbered slots. Orders store payload, price, lifecycle, payment flag and assigned rider. A payment has a globally unique event ID and unique order. Offers reference both an order and an existing slot. Jobs represent due dispatch work. Events preserve decisions for audit. The schema is in 001.sql and 002.sql.

A unique customer/key pair serializes creation retries. A payment locks the order and checks its amount and lifecycle before inserting the unique receipt and marking paid in the same transaction. READY and the job become visible together. Request handlers never search for riders.

Workers lock one due job with SKIP LOCKED and then lock its order. Short database-only work needs no external lease. A crash before commit rolls back the changes and PostgreSQL releases locks. On a handled failure the worker rolls back its savepoint and schedules a retry. After five failures the job remains visible for investigation and health fails. A terminal or assigned order makes remaining job work harmless. Completed jobs may remain until their original deadline.

Each attempt scans eligible candidates by spherical distance, then rider ID. It skips busy position locks, full riders and prior candidates in the wave. A free numbered slot is reserved by inserting a pending offer. Partial unique indexes reject two live claims for one slot or order. Acceptance locks the order, checks rider freshness and conditionally changes the pending row to active before the database deadline. Retrying a winning offer consumes no slot. Expiry and acceptance contend on the same order lock. At equality expiry wins even if the worker has fallen behind. A cancellation or delivery frees the slot in the status transaction.

A timeout goes to the next candidate. When a wave runs dry the worker retries after two seconds and progressively backs off to 30 seconds. Consecutive empty searches share one timeline entry. Demand above available nearby slots widens the radius from three to six kilometres. Two orders assigned to the same rider and restaurant at the same stage share a suggested route if their destinations are within 800 m and the detour adds at most 400 m. This is a dynamic recommendation. It never forces assignment to a farther rider. The second stop includes 30 seconds for the first handoff.

## Read paths and trade-offs

Use direct parameterized SQL to keep lock scopes visible. PostgreSQL cube and earthdistance support GiST bounding-box lookup followed by exact spherical distance. The index covers current positions only. 100 riders at five-second intervals average 20 updates per second. At 60 seconds of silence the rider is excluded without waiting for a cleanup sweep. Beyond one city, partition by operating area, measure index churn and benchmark a separate geo cache before adding one.

The SSE loop reads a repeatable-read snapshot every 500 ms and never holds a connection while waiting for the customer. Reconnection sends the latest snapshot. Hash IDs suppress identical frames within the connection. Intermediate transitions can coalesce. The database timeline preserves status events. For larger fanout use transactional notifications and per-order subscriber groups. The ETA assumes 5 m/s straight-line travel plus a minute for pickup. It is an estimate without road or traffic data. Stale positions suppress ETA.

Support classifies preparation beyond 15 minutes, recent offer expiry, empty candidate searches and stale telemetry. Missing evidence yields UNKNOWN. Strict templates prevent a model from writing a different status. The default classifier has a small English vocabulary. A hosted router is optional.

## Operating limits

The hosted process runs one API instance with a thread-safe per-minute limiter. It resets counters on process restart. Use LOCAL_RATE_LIMITS=0 to share SQL counters across multiple API processes. Actor generation uses set-based inserts. A single SQL statement reads the order, rider, restaurant and compatible delivery stops under the same snapshot. ETA distances are calculated in memory to avoid multiple database calls per stream update.

The separate Supabase monitor in ops/monitor.sql checks the public health endpoint every ten minutes through January 31, 2027 IST. It records each outcome on the following run and unschedules itself at the cutoff. It sends no access tokens. It cannot restart a suspended account or override provider quotas.

Use dedicated test infrastructure. Synthetic pricing, the public evaluation hook, loopback test authentication and a shared database owner in Compose are development choices. Separate migration and runtime roles before production. Local integration tests use a single machine. Hosted checks cross the public HTTPS proxy. No claim is made about regional failover, full-day throughput, hosted proxy latency or third-party uptime.
