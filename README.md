# Tomato Live

[Live Swagger API](https://tomato-live-staticdreamio.onrender.com/docs) · [Health](https://tomato-live-staticdreamio.onrender.com/health) · [Architecture](ARCHITECTURE.md) · [Verification](docs/coverage.md)

The free demo can take about a minute to wake up. Create fresh test actors for each session. Test data is temporary. The service runs the API, worker and PostgreSQL together for this deployment.

Food delivery dispatch API with atomic offer reservations, live customer tracking, signed mock payments and evidence-based support. The entry page opens Swagger. Start with the timeout demo to see a late rider rejected after the offer moves on.

## First minute

With Python 3.13 and PostgreSQL 17 contrib installed and on PATH, run these commands from the repository root. The launcher generates its own secrets. No account or .env is needed.

~~~sh
python -m venv .venv
# POSIX
. .venv/bin/activate
# On Windows PowerShell use .\.venv\Scripts\Activate.ps1 instead
python -m pip install -r requirements.txt
python local.py demo.py timeout
~~~

Allow one real 30-second deadline. The transcript names A and B, checks the replay, catches A's late 409, shows a new ETA and verifies delivery. [Example output](docs/evidence/demo.txt) - [Defect before](docs/evidence/red.txt) - [After](docs/evidence/green.txt). The preview may run older code. Use the local launcher for reproducible evidence.

|Check|Command|
|---|---|
|Contract and cross-radius expiry|python local.py -m pytest -qs -k "demo or cross_radius"|
|Full suite|python local.py -m pytest -q|
|Batching and surge controls|python local.py -m pytest -q -k "route_boundaries or surge_and_stale"|
|Shared rate limits, disabled evaluation and cross-process tracking|python local.py multiprocess_check.py|
|Native upgrade and outage drill|python local.py recovery|
|Plans on 100 riders and 300 jobs|python local.py plans.py|

## Run against an isolated database

Use Python 3.13 and PostgreSQL 17 with cube and earthdistance (contrib). Put initdb and pg_ctl on PATH. Run as a regular user. Install the pinned direct dependencies inside a virtual environment.

```sh
python -m pip install -r requirements.txt
python local.py demo.py timeout
python local.py -m pytest -q
python local.py simulate.py
python local.py simulate.py eval
```

The launcher creates a fresh database per run, starts two workers and Uvicorn on loopback port 8765, runs the requested Python command, audits reservations and stops the services. Run commands sequentially. It retains data under .pg-test-55432 for debugging. Use only on a private development machine because the test cluster trusts loopback connections on port 55432. The default simulator creates 200 orders. The eval preset schedules 300 across 120 seconds. Both use 100 riders and five-second target ping intervals. They use real HTTP and a local mock payment sender.

## Free evaluation instance

The Dockerfile's preview stage launches the API and worker together on PORT. For persistent storage, provide DATABASE_URL pointing to a PostgreSQL service with cube and earthdistance. Alternatively, setting DISPOSABLE_PREVIEW=1 without DATABASE_URL starts a private socket-only PostgreSQL instance inside the container. This preview loses state on instance replacement or spin-down. Use synthetic test data only. Render's free tier can sleep after inactivity, so allow for cold starts. Set JWT_SECRET, WEBHOOK_SECRET and ENABLE_EVAL on the host. Never put actual secrets into source control.

To verify a deployment set BASE_URL and WEBHOOK_SECRET in your local environment and run `python demo.py`. Set ADMIN_TOKEN for authenticated checks of both admin endpoints. The demo checks the documentation, health, payment replay, every customer and rider operation, a live SSE location update and both support questions. Run `python verify_live.py` with these settings to enforce complete OpenAPI coverage against an HTTPS origin you control. The active workflow is [.github/workflows/integration.yml](.github/workflows/integration.yml).

## Persistent deployment

1. Copy .env.example to .env. Set POSTGRES_PASSWORD and JWT_SECRET independently using random hex strings of at least 32 bytes each. Use a separate WEBHOOK_SECRET. For evaluation set it to the test value in the private challenge dashboard. Never reuse the mock payment secret for other purposes.
2. Run `docker compose up --build -d --scale worker=2`. The migration service runs numbered SQL files once under an advisory lock. Open http://localhost:8765/docs and check /health. A 503 means the worker heartbeat is stale or a job exhausted retries.
3. From the host, run `python demo.py` with matching .env. Use an idle instance for `python demo.py timeout`. For native deployment set DATABASE_URL, run `python db.py`, and start `python worker.py` and `uvicorn api:app --port 8765` in separate processes.
4. For public evaluation use an isolated database, HTTPS, a persistent volume and an always-on host. Expose only the reverse proxy. Disable proxy buffering and caching of /track and allow long reads. Enable ENABLE_EVAL=1 during judging only. This hook issues real test tokens and accepts synthetic actors without a login. Keep real users and payment data out. Disable the hook after judging.
5. Set BASE_URL to your live origin and repeat demo.py, test /docs and SSE incognito, check worker logs and keep load tests on disposable local infrastructure. Keep the link up through 31 January 2027. Never publish .env or local logs.

## Evaluator quick start

```sh
curl -s http://localhost:8765/api/eval/actors -H 'Content-Type: application/json' -d '{"riders":2,"restaurants":1,"customers":1,"near":{"lat":19.076,"lng":72.8777},"rider_capacity":2}'
```

The result contains riders, restaurants and customers with id and token, plus rider capacity. Use the appropriate token in Swagger Authorize or Authorization bearer headers. Tokens expire after 24 hours. Admin tokens are only issued from a trusted shell using `python -c "from db import token; print(token('ops','admin'))"` in the API environment. Never publish them.

```sh
curl -s http://localhost:8765/api/orders -H "Authorization: Bearer $CUSTOMER" -H 'Idempotency-Key: demo-1' -H 'Content-Type: application/json' -d "{\"restaurant_id\":\"$SHOP\",\"items\":[{\"quantity\":2,\"unit_price\":125}],\"dropoff\":{\"lat\":19.08,\"lng\":72.88}}"
curl -N -H "Authorization: Bearer $CUSTOMER" "http://localhost:8765/api/orders/$ORDER/track"
```

Use the returned customer token, restaurant ID and order ID for CUSTOMER, SHOP and ORDER. All amounts are integer minor units. Mock item prices come from the client. A real merchant catalog would own them. See demo.py for the complete executable sequence.

|Operation under /api|Caller and body|
|---|---|
|POST /orders|Customer, required Idempotency-Key. Identical replay returns original PLACED response. Changed payload returns 409.|
|POST /payments/webhook|Mock provider sends id, type payment.succeeded and data with order_id and amount. X-Signature uses t=unix_seconds,v1=hex HMAC-SHA256 of timestamp + dot + exact body bytes. See simulate.signed. Timestamp tolerance 300 seconds. Invalid signatures return 401 and duplicate credits return 409.|
|POST /orders/{id}/status|JSON status. Merchant advances paid PLACED to ACCEPTED then READY. Assigned rider advances to PICKED_UP then DELIVERED. Customer can cancel PLACED. Merchant or admin can cancel before pickup. Use CANCELLED. No real refund processing.|
|POST /riders/{id}/location|Own rider JWT, lat and lng every five seconds. Test actors start at near.|
|GET /riders/{id}/offers|Own unexpired offers with offer_id and order_id.|
|POST /riders/{id}/offers/{offerId}/accept|Own rider JWT, no body. Late acceptance returns 409.|
|GET /riders/{id}/route|Own active stops with batch and stop number.|
|GET /orders/{id}|Owner, relevant restaurant, assigned rider or admin.|
|GET /orders/{id}/track|Customer only. SSE snapshot events include status, location, stale, eta_seconds. Reconnect for latest state.|
|POST /support/ask|Customer sends order_id and question. Delay responses include reason and recent timeline.|
|GET /admin/delays and /admin/metrics|Admin only. Delay summary covers up to 100 oldest open orders.|

Errors have error.code, message, details and request_id inside the error object. Limits default to 1,200 requests per actor per minute, 20 support queries per actor and 60 actor batches per peer. A 429 includes Retry-After.

## Reproduce measurements

~~~sh
python local.py simulate.py default --seed 42 --output default.json
python audit.py default.trace.json
python local.py simulate.py eval --seed 42 --output eval.json
python audit.py eval.trace.json
python local.py simulate.py eval --seed 42 --independent --output cadence.json
python local.py simulate.py fault --output fault.json
python local.py simulate.py hotspot --output hotspot.json
python local.py simulate.py fanout --output fanout.json
~~~

Run sequentially. The optional independent scheduler keeps pings separate from simulated service. The fault preset restarts one launcher-owned worker. Only healthy workloads export a full replay trace. These contain synthetic IDs, event times, distances and slot numbers. Use ordinary Python with assertions enabled. [Results and limitations](docs/coverage.md).

## Support configuration

By default a small local text classifier chooses read tools with no network calls. Set MODEL_ENABLED=1, OPENAI_API_KEY and MODEL to opt into hosted function selection. MODEL_URL can specify a compatible chat completions endpoint. This sends the question to that provider. Only zero-argument allowlisted tools can run. Provider errors use the local fallback. Status and ETA are rendered from authorized data. See support.py for the training examples and test_support.py for routing and failure cases.

See [architecture](ARCHITECTURE.md), [coverage](docs/coverage.md) and [walkthrough](docs/walkthrough.md).
