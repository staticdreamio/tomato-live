# How Tomato Live assigns a rider

**Reading the demo.** Activity derives the offer count, search radius, time to first offer and released capacity from one authorized order history. It uses the difference between the first offered and READY timestamps, rounded to browser millisecond precision. Operator metrics remain administrator-only. The browser records HTTP 409 only after seeing a rejected acceptance. A support response can finish independently of assignment. On reconnect, the current snapshot and event history reconcile changes made while the tab was away.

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

Actors own orders as customer or restaurant. Each rider has one position and a fixed set of numbered slots. Orders store payload, price, lifecycle, payment flag and assigned rider. A payment has a globally unique event ID and unique order. Offers reference both an order and an existing slot. Jobs represent due dispatch work. Events preserve decisions for audit. Migrations run in filename order through 005.sql.

A unique customer/key pair serializes creation retries. A payment locks the order and checks its amount and lifecycle before inserting the unique receipt and marking paid in the same transaction. READY and the job become visible together. Request handlers never search for riders.

Workers join each due job to its order and lock both rows with FOR UPDATE OF j,ord SKIP LOCKED. If an acceptance or cancellation holds the order, the worker can try a different due job immediately. The skipped job stays due and becomes eligible when the lock clears. A long transaction can still delay its own order. Short database-only work needs no external lease. A crash before commit rolls back the changes and PostgreSQL releases locks. On a handled failure the worker rolls back its savepoint and schedules a retry. After five failures the job remains visible for investigation and health fails while the order is READY and unassigned. A terminal or assigned order makes remaining job work harmless. Completed jobs may remain until their original deadline.

Each attempt scans eligible candidates by spherical distance, then rider ID. It excludes full riders and previous candidates in the wave. The first position lock uses NOWAIT. A conflict rolls back the attempt to a savepoint, including any provisional expiry. The worker keeps the job and order locks, waits 40 ms and repeats the full search with SKIP LOCKED. A short ping can finish before the retry. A continuously locked rider can still be skipped. Both attempts reread eligibility before reserving the slot. Only successful work commits. A free numbered slot is reserved by inserting a pending offer. Partial unique indexes reject two live claims for one slot or order. Acceptance locks the order, checks rider freshness and conditionally changes the pending row to active before the database deadline. Retrying a winning offer consumes no slot. Expiry and acceptance contend on the same order lock. At equality expiry wins even if the worker has fallen behind. A cancellation or delivery frees the slot in the status transaction.

A timeout goes to the next candidate. When a wave runs dry the worker retries after two seconds and progressively backs off to 30 seconds. Consecutive empty searches share one timeline entry. Demand above available nearby slots widens the radius from three to six kilometres. Two orders assigned to the same rider and restaurant at the same stage share a suggested route if their destinations are within 800 m and the detour adds at most 400 m. This is a dynamic recommendation. It never forces assignment to a farther rider. The second stop includes 30 seconds for the first handoff.

## Read paths and trade-offs

Use direct parameterized SQL to keep lock scopes visible. PostgreSQL cube and earthdistance support GiST bounding-box lookup followed by exact spherical distance. The index covers current positions only. 100 riders at five-second intervals average 20 updates per second. At 60 seconds of silence the rider is excluded without waiting for a cleanup sweep. Beyond one city, partition by operating area, measure index churn and benchmark a separate geo cache before adding one.

The SSE loop refreshes one statement snapshot on notification or after 500 ms and never holds a connection while waiting for the customer. Reconnection sends the latest snapshot. Hash IDs suppress identical frames within the connection. Intermediate transitions can coalesce. The database timeline preserves status events. For larger fanout consider sharing a snapshot among authorized readers. The ETA assumes 5 m/s straight-line travel plus a minute for pickup. It is an estimate without road or traffic data. Stale positions suppress ETA. If an assigned rider has no complete position, the customer sees a stale snapshot with no coordinates or ETA. Support reports STALE_LOCATION and the rider still sees the stop. A valid rider ping inserts or updates the position. Order reads check both the role and subject. Only the owning customer can open the stream. REST, SSE and support use the same snapshot schema and timestamp encoding.

Customer support first checks ownership in the same repeatable-read snapshot that supplies order state and database time. Admin delays read the total, one page of open orders and the corresponding timelines in three statements regardless of page size. Each timeline is bounded to 12 events. The page size defaults to 100 and cannot exceed it. Counts are page-local. A later page can shift as orders change between requests. No customer credentials or order contents are exposed by the evidence display.

Support classifies preparation beyond 15 minutes, recent offer expiry, empty candidate searches and stale telemetry. Missing evidence yields UNKNOWN. Strict templates prevent a model from writing a different status. The default classifier has a small English vocabulary. The free deployment uses this classifier. Hosted selection is disabled.

## Operating limits

The hosted process runs one API instance with a thread-safe per-minute limiter. It resets counters on process restart. Use LOCAL_RATE_LIMITS=0 to share SQL counters across multiple API processes. Actor generation uses set-based inserts. A single SQL statement reads the order, rider, restaurant and compatible delivery stops under the same snapshot. ETA distances are calculated in memory to avoid multiple database calls per stream update.

The separate Supabase monitor in ops/monitor.sql checks the public health endpoint every four hours through January 31, 2027 IST. It records each outcome on the following run and unschedules itself at the cutoff. It sends no access tokens. It cannot restart a suspended account or override provider quotas.

Use dedicated test infrastructure. Synthetic pricing, the public evaluation hook, loopback test authentication and a shared database owner in Compose are development choices. Separate migration and runtime roles before production. Local integration tests use a single machine. Hosted checks cross the public HTTPS proxy. No claim is made about regional failover, full-day throughput, hosted proxy latency or third-party uptime.

## Dispatch walkthrough

~~~mermaid
sequenceDiagram
  participant S as Shop
  participant A as API
  participant D as PostgreSQL
  participant W as Worker
  participant R as Rider B
  S->>A: READY for paid ACCEPTED order
  A->>D: Lock order, insert job and event, update status, commit
  W->>D: Claim job and order together, lock position A, reserve slot
  Note over W,D: Deadline stored in the same transaction
  W->>D: Expire A, exclude A in this wave, offer B
  R->>A: Accept without a body
  A->>D: Lock order, position and offer, conditionally activate
  D-->>A: Event notification on commit
  A-->>A: Wake readers and refresh authorized snapshots
  R->>A: Pickup then delivery
  A->>D: Mark matching claim done and append event
~~~

[001.sql](001.sql) declares exclusive_slot, exclusive_order and unique_winner. [002.sql](002.sql) bounds slot numbers. [003.sql](003.sql) fixes provisioned capacity and role, closes null claim loopholes and wakes readers. Roles and capacity are immutable through ordinary updates. Provision a new synthetic rider to change either.

|Race|Lock order and decision|
|---|---|
|Checkout and payment|Unique (c,k) with INSERT ON CONFLICT, then payload comparison. Payment locks the order before inserting a receipt unique by both event and order.|
|READY|Order FOR UPDATE, INSERT jobs, append event, update order. A rollback removes all three changes.|
|Worker|worker.CLAIM skips a pair if either the job or the order is locked. The same query returns the locked order state and restaurant ID. Dispatch expires only the pending ID with deadline <= clock_timestamp(), locks one position and rechecks a free slot under READ COMMITTED. The pending INSERT must satisfy both partial indexes.|
|Accept|Read immutable offer reference, lock order then position then offer. UPDATE offers SET state='active' requires pending, fresh position and deadline > clock_timestamp(). The wall clock is sampled after waits. An already active or done winning ID returns the current order.|
|Cancel, pickup and delivery|Order FOR UPDATE serializes the transition. Pickup retains the claim. Terminal updates target only this order’s pending or active row. No inverse job lock is taken. Obsolete jobs disappear on their next tick.|

Local supply now excludes previously attempted riders in the same wave. Pressure omits terminal, assigned and exhausted jobs. When supply looks sufficient but locks or a concurrent reservation eliminate the last local candidate, the search tries the cap once before increasing the wave. Nearest means nearest fresh, eligible, lockable rider at selection time. A busy closer position can lose this attempt. Missing supply can take up to 30 seconds plus worker scheduling to recover. Repeated misses increase that delay even when a slot frees early. Occupancy is reconstructed in event sequence order. For conflicting claims the database forces the releasing transaction to finish first.

## Tracking and evidence

The events table doubles as a transactional change log. An AFTER INSERT trigger sends an order ID at commit. Position writes notify active orders directly. Location history is not retained. Each API process uses one separate LISTEN connection and one asyncio.Event per reader. Repeated wakes coalesce. The half-second reconciliation read handles missed signals and staleness. Reconnect returns current state without replaying every transition. A stalled send retains one frame and wake bit. Heartbeat comments appear during idle periods. Frame IDs hash content, changed marks the status timestamp and seen is server receipt time.

read_snapshot uses a single statement. route and evidence run under short repeatable-read transactions, released before external I/O. Delay precedence follows stale location, unassigned READY with a latest empty search or recent expiry, then ACCEPTED for over 15 minutes. States are mutually exclusive. A prior expiry after assignment is historical. Only the latest 12 events inform support. An unknown cause stays unknown. The router sends the question to the provider only when enabled. Do not include credentials or personal details. selected_tools lists executed projections of authorized facts and requested_tools records valid model requests. A missing required projection is added locally. Provider failure uses fallback.

The sphere has radius 6,378,168 m. Travel uses 5 m/s, plus 60 seconds before pickup. The second compatible stop adds the first leg, inter-stop leg and 30 seconds for handoff. Snapshot queries cost roughly 200 reads/s at 100 idle readers, plus notifications. At 1,000 readers that suggests 2,000 reads/s before movement. Watch pool_wait_ms and pool_available per process. Test shared snapshot caching for subscribers to the same order before adding another service. 50,000/day averages 0.58 orders/s. Eval schedules 2.5/s. A hypothetical 10x daily-average peak is 5.79/s. Neither is a measured production ceiling.

The current delay and an earlier offer expiry can have different clocks. An assigned rider's last known update comes from `snapshot.location.seen`. If no position exists the ETA and update time are absent. An expiry uses the most recent `expired` entry in the returned timeline. The support response mentions a current timeout once. After reassignment it labels the same event as historical. The browser formats these server times for the viewer and keeps the original instant on each time element. Pausing rider updates suspends the simulated movement and automatic pings while the tracking connection stays open. Only a server snapshot can mark the position stale.

The fault replay checks expired offer IDs and recorded deadlines against the expiry events, compares each release with the persisted offer and verifies the expected winner. The locked conditional update in `api.accept` decides whether an acceptance is on time. The timestamp of the later assignment event cannot establish when that decision was made.

## Browser sessions and dispatch recovery

The root page and /static assets ship in the API image. With evaluation enabled, POST /demo/session creates synthetic customer, merchant and rider identities. Each session gets its own dispatch group. The default evaluation group is shared citywide. CLI orders opt into a different isolated group. Restaurant selection, pressure, capacity, eligibility and wakeups all respect group membership. Only the customer of a browser order can request the signed mock payment or read that order's event list. The signing key stays on the server. The browser uses authenticated fetch for SSE and retrieves the current snapshot on reconnect.

Migration 004 adds group membership. Migration 005 marks jobs sleeping after an empty search. Location updates and slot releases coalesce into one durable signal per rider while any job sleeps. An idle worker checks for signals when it finds no due job. A busy worker checks a monotonic timer at the start of each iteration. Once 250 ms have elapsed, it finishes the next normal job and releases its locks before processing a batch in a separate transaction. Long jobs and older due work can still delay an offer.

Each batch consumes up to 16 signals and advances up to 16 nearby sleeping jobs in the matching groups. Using the same PostgreSQL statement timestamp for selection and update preserves the priority of jobs already due. Regular dispatch checks freshness, radius, attempted riders and slot ownership again under locks. If a signal is missed, the normal retry timer still runs with a maximum interval of 30 seconds. Exhausted jobs block health only while READY and unassigned. A worker retires obsolete rows while holding both locks and records an obsolete_job event.

Replay validates the transition path, receipt, paid flag, winner, slot and final offer state. Older trace files lack receipt and offer identifiers, so replay can only validate the fields they captured. Route stop numbers are unique across the rider's active jobs. batch_stop describes a paired delivery. Independent ETA estimates assume direct travel for each unbatched job.

## Recovery runbook

The operator retaining the evaluation account should watch health, oldest_due_seconds, failed_jobs, inconsistent_claims, stale and pool wait through 31 Jan 2027 IST. The studio probe runs every four hours. A collection job resolves its HTTP result seven minutes later. Read tomato_ops.studio_status as the project owner for the latest completed sample. Failed probes and samples older than 4 h 20 min require investigation. The original retained endpoint is sampled every eight hours. A separate public GitHub Actions check retries a failed health response and marks the run failed. Notification delivery depends on the repository owner's existing settings. Check the workspace's instance-hour meter weekly. Do not use frequent pings to keep free instances awake. On 503 check connectivity and heartbeat before changing jobs. Inspect failures and offer history privately. Correct the cause, then bind the affected ID in a trusted SQL client. Lock job before order and verify READY, unassigned and still exhausted. Use a single transaction. Never delete reservations to clear a backlog.

~~~sql
BEGIN;
SELECT * FROM jobs WHERE o = :'order_id' FOR UPDATE;
SELECT status,rider FROM orders WHERE id = :'order_id' FOR UPDATE;
UPDATE jobs j SET failures=0,due=clock_timestamp()
WHERE o=:'order_id' AND failures>=5 AND EXISTS
 (SELECT FROM orders WHERE id=j.o AND status='READY' AND rider IS NULL);
COMMIT;
~~~

Verify exactly one affected row, the next attempt, health and audit. Take a database backup and retain the previous image before upgrade. Migration errors abort db.migrate and block startup via Compose dependencies or serve.main. Roll back API and workers together to the prior compatible image with the same volume. Migration 003 keeps the old columns. If data repair is required, halt writes, restore the pre-upgrade backup to a separate database and reconcile payments and jobs before switching. Never discard the original volume. Retest health, smoke and tracking on the authorized origin.
