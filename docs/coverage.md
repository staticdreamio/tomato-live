# Verification record · 21 December 2026

The [free Render preview](https://tomato-live-staticdreamio.onrender.com/docs) passed 14/14 documented operations over HTTPS using synthetic orders. The live check exercised signed payments, replay rejection, both protected admin endpoints, SSE location changes, support and delivery. The deployment uses the local support classifier. The preview database resets when the container is replaced.

Local test environment used Windows, Python 3.13, PostgreSQL 17.6, two independent dispatch workers and one Uvicorn process on loopback. Run `python local.py -m pytest -q` for the 19 endpoint and model tests. All workload measurements below are local. Hosted model calls remain unverified.

|Area|Evidence|Status|
|---|---|---|
|M1 · 10|test_contract, test_tracking_support. JWT failures, role and ownership checks, OpenAPI.|Passed locally|
|M2 · 15|test_idempotency_payment, test_surge_and_stale. Parallel create, cancellation versus pickup and out-of-order transitions.|Passed locally|
|M3 · 10|test_offline_then_recovery. Exact freshness cutoff, new ping and reoffer. Simulated moving riders.|Passed locally|
|M4 · 20|test_expiry, test_parallel_capacity_and_batch, test_capacity_constraint, test_rollback_and_recovery. Wall clock expiry, rollback and concurrent workers.|Passed locally|
|M5 · 15|test_tracking_support. Real SSE connection, changed location and ETA, pickup and terminal state.|Passed locally|
|M6 · 10|test_idempotency_payment. Whitespace tamper, clock skew, amount mismatch, concurrent replay.|Passed locally|
|M7 · 10|test_support.py and live local HTTP questions. Local classifier, fabricated provider responses, invalid tools and timeout.|Local passed, external calls untested|
|Engineering · 10|Versioned migrations, README, CI definition, Ruff, Docker files, audit and demo.|Native setup passed. Docker and hosted CI untested|
|G1|Barrier-synchronized HTTP races and post-run database audit.|Passed locally|
|G2|simulate.py with both presets.|Passed locally|
|Batching|Two accepted orders share a rider, route stops 1 and 2 and adjusted ETA.|Passed locally|
|Surge|4.45 km candidate selected when no capacity within 3 km. Candidate outside 6 km skipped.|Passed locally|
|Rate limiting|Support endpoint returns 429 and Retry-After.|Passed locally|

## Workload results

|Command after python local.py|Completed|Elapsed including drain|p50|p95|p99|Peak reservations per rider|Unresolved|
|---|---:|---:|---:|---:|---:|---:|---:|
|simulate.py|200/200|42.82 s|0.612 s|0.901 s|1.936 s|2|0|
|simulate.py eval|300/300|123.44 s|0.527 s|1.878 s|2.114 s|2|0|

Times measure from starting the READY request through observing the offer by polling. Both simulations used 100 moving riders and capacity two. The 300-order preset spreads creation over 120 seconds. The independent event audit found 300 unique winners and zero outstanding reservations. Both simulations used accelerated pickup and delivery. The smaller run preceded the last dispatch query optimization. These are project tests, not results from the organizer's hidden suite.

## Rechecking the release

Repeat verify_live.py after changing environment variables or deploying new commits. Use a fresh set of actors after each cold start.
