# Tomato Live

[Open the delivery simulator](https://tomato-live-studio.onrender.com/) | [API](https://tomato-live-studio.onrender.com/docs) | [Health](https://tomato-live-studio.onrender.com/health) | [Verification](docs/coverage.md)

Tomato Live follows a delivery from checkout to drop-off. The browser runs a real order through the dispatch API. Payments, meals and rider positions are simulated. The map is a schematic of Bandra, Mumbai.

For a terminal demonstration, [verify one live rider handoff](#verify-a-live-handoff) using only Python and the public URL. No database, API keys or operator account are needed.

## Try it without a login

1. Choose a meal and quantity, then select **Run live demo**. The restaurant accepts the order and marks it ready. Watch the first rider collect and deliver it.
2. Select **Reset demo**, choose **Rider timeout**, then run again. Wait for the 30-second clock. The old offer is rejected with HTTP 409 and Rider B takes over. Open **Activity** to compare the offers, slot releases, search radius and elapsed time from READY to the first offer.
3. Open **Checks** → **Run dispatch checks**. Watch two independent orders reach one rider outside the local search area. Compare each route ETA with the corresponding customer's ETA. Once the route is empty, select **Check support limit** to see one account receive HTTP 429 while another receives HTTP 200. This takes up to 42 support requests on separate sample accounts and leaves your main demo untouched.
4. For manual control, start with **Place order** and follow the changing button. You can pause, ask **Why is it delayed?**, reload the tab or resume automatically. A pause leaves the server's offer clock running.

In **Order support**, try “What is delaying my order?” or “The ETA went up again. What's going on?” and expand **View evidence** to see the tools and server time. A resolved expiry is historical. An unknown reason means there is no current verified cause.

**If the connection drops**, keep the tab open. The app checks again automatically. Choose **Retry now** to check sooner without repeating checkout or payment. Wait for **System online** to resume. If the service asks you to wait, the retry button stays hidden during that pause.

Returning to the tab checks the current order and pending offers. If the demo pauses during payment, check the order status before resuming. A confirmed payment appears as **Paid**. The server clock continues while the tab is offline.

**Test a missing rider update.** After Rider B takes over, select **Pause rider updates**. The delivery pauses but the tracking stream stays connected. After 60 seconds without a location update, the ETA disappears. Ask **Why is it delayed?** and compare the last known rider update with the earlier expiry. Select **Resume rider updates** to get a new ETA, then **Resume demo**. See the [recorded example](docs/evidence/fault/timeout.json) for a run with a worker restart.

See the [verification tracker](docs/coverage.md) for current results and [release checks](docs/release-checks.md) for the rollback procedure. The free Render service may need time to wake. The release branch is [codex/live-studio](https://github.com/staticdreamio/tomato-live/tree/codex/live-studio). The API and worker share one instance and use a separate persistent PostgreSQL schema. The browser stores short-lived synthetic actor credentials in the tab. Use only sample data. Support uses a free local classifier and reads the authorized order, delay and timeline.

## Feature status

|Area|Available now|How to check|
|---|---|---|
|Roles and order state|Customer, restaurant, rider and operator permissions, retries, cancellation and payment gates|[API contracts](https://tomato-live-studio.onrender.com/docs) and test_protected_matrix|
|Location and dispatch|Indexed rider search, freshness, slot reservation and reassignment|Rider timeout, test_brief_nearest_update and test_twenty_contentions|
|Live tracking|Customer-only event stream, movement, ETA, reconnect and terminal states|Standard demo, reload while assigned|
|Payment|Timestamped mock webhook, exact-byte signature and replay protection|test_idempotency_payment and test_independent_webhook|
|Support and operations|Free local tool selection, reason codes, evidence time and paginated operations view|Order support, test_no_rider_explanation and test_admin_pagination|
|Batching, surge and limits|Two verified stops, a larger search under pressure and customer-specific quotas|Checks in the browser|
|Verification|Real PostgreSQL races, independent trace replay, 200 and 300-order presets, restart and failure tests|[Evidence and scope](docs/release-checks.md) and [Actions](https://github.com/staticdreamio/tomato-live/actions)|

## Verify a live handoff

From a fresh clone, use Python 3.13 in a virtual environment. Run `python -m pip install -r requirements.txt`, then choose one of the following.

**PowerShell**

~~~powershell
$env:BASE_URL = "https://tomato-live-studio.onrender.com"
python verify_live.py --public-demo
~~~

**macOS or Linux**

~~~sh
BASE_URL=https://tomato-live-studio.onrender.com python verify_live.py --public-demo
~~~

This creates **one synthetic order** in a fresh, isolated group. Allow one real 30-second offer window plus network and startup time. The script checks that repeating checkout returns the same order and asks the server to sign one mock payment. Watch for A's late HTTP 409, the timeout explanation, B's assignment and an ETA change over the tracking stream. It compares the stream with the order and support replies, then checks the delivered order's history against the two original offer IDs. **PASS** requires exactly one payment and one assignment in that history.

Use `--health-only` instead for a read-only probe. The [operator check](#free-evaluation-instance) separately exercises the raw webhook, replay rejection and admin access. Keep load tests on a private instance.

## Run the command-line demo

With Python 3.13 and PostgreSQL 17 contrib installed and on PATH, run these commands from the repository root. The launcher generates its own secrets. No account or .env is needed.

~~~sh
python -m venv .venv
# POSIX
. .venv/bin/activate
# On Windows PowerShell use .\.venv\Scripts\Activate.ps1 instead
python -m pip install -r requirements.txt
python local.py demo.py timeout
~~~

Allow one real 30-second deadline. The transcript names A and B, checks the replay, catches A's late 409, shows a new ETA and verifies delivery. [Example output](docs/evidence/demo.txt) - [Defect before](docs/evidence/red.txt) - [After](docs/evidence/green.txt). Use the local launcher for reproducible evidence.

|Check|Command|
|---|---|
|Contract and cross-radius expiry|python local.py -m pytest -qs -k "demo or cross_radius"|
|[Returning riders under load](docs/coverage.md#dispatch-under-load--23-december-2026)|python local.py -m pytest -qs test_dispatch.py|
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

To check the public worker without credentials or test orders, install the dependencies above and run this in PowerShell.

~~~powershell
$env:BASE_URL = "https://tomato-live-studio.onrender.com"
python verify_live.py --health-only
~~~

The JSON report keeps the first response and its duration even when a later request succeeds. A nonzero exit means the worker never passed the check. The [release guide](docs/release-checks.md) explains each field and the retry policy.

For the full check on a deployment you control, supply the matching WEBHOOK_SECRET and a short-lived ADMIN_TOKEN privately. Run `python verify_live.py` for the API contracts, signed mock payment, SSE, operator views and support. Run `python demo.py timeout` for reassignment. Both create synthetic orders. See [continuous integration](.github/workflows/integration.yml).

## Persistent deployment

1. Copy .env.example to .env. Set POSTGRES_PASSWORD and JWT_SECRET independently using random hex strings of at least 32 bytes each. Use a separate WEBHOOK_SECRET. For evaluation set it to the test value in the private challenge dashboard. Never reuse the mock payment secret for other purposes.
2. Run `docker compose up --build -d --scale worker=2`. The migration service runs numbered SQL files once under an advisory lock. Open [the simulator](http://localhost:8765/) and check /health. The API reference remains at /docs. A 503 means the worker heartbeat is stale or a job exhausted retries.
3. From the host, run `python demo.py` with matching .env. The CLI requests an isolated actor group for both scenarios. For native deployment set DATABASE_URL, run `python db.py`, and start `python worker.py` and `uvicorn api:app --port 8765` in separate processes.
4. For public evaluation use an isolated database, HTTPS, a persistent volume and an always-on host. Expose only the reverse proxy. Disable proxy buffering and caching of /track and allow long reads. Enable ENABLE_EVAL=1 during judging only. This hook issues real test tokens and accepts synthetic actors without a login. Keep real users and payment data out. Disable the hook after judging.
5. Set BASE_URL to your live origin and repeat demo.py, test /docs and SSE incognito, check worker logs and keep load tests on disposable local infrastructure. Keep the link up through 31 January 2027. Never publish .env or local logs.

## Evaluator quick start

In [Swagger](https://tomato-live-studio.onrender.com/docs), expand **POST /api/eval/actors**. Its example matches the request below and creates four synthetic identities. The documented maximum counts are for larger tests on a private server.

```sh
curl -s http://localhost:8765/api/eval/actors -H 'Content-Type: application/json' -d '{"riders":2,"restaurants":1,"customers":1,"near":{"lat":19.076,"lng":72.8777},"rider_capacity":2}'
```

The response has the following shape. The identifiers and tokens below are placeholders.

~~~json
{
  "riders": [
    {"id":"r1","token":"rider-a-token","capacity":2},
    {"id":"r2","token":"rider-b-token","capacity":2}
  ],
  "restaurants":[{"id":"s1","token":"restaurant-token"}],
  "customers":[{"id":"c1","token":"customer-token"}]
}
~~~

### Test access

There are no reusable passwords. Each call creates fresh synthetic identities. Customers use customers[0].token for orders, support and tracking. The restaurant uses restaurants[0].token for acceptance and readiness. Each rider uses their own token for positions, offers, pickup and delivery. The browser provisions its own separate group. The unmodified example above shares the evaluation city across calls. For concurrent private demonstrations add `"isolated":true` to the request.

Run `python local.py -m pytest -q -s -k "test_demo or test_locked_orders"` to exercise this request and the blocked-order regression. The verifier checks four distinct identities, capacity, all four tokens, an idempotent retry and cancellation before dispatch. The hosted check uses a remote test coordinate to keep its temporary riders away from Mumbai. The paid delivery runs in its own group and compares the same order across live tracking, REST and support.

The result contains riders, restaurants and customers with id and token, plus rider capacity. Use the appropriate token in Swagger Authorize or Authorization bearer headers. Tokens expire after 24 hours. Admin tokens are only issued from a trusted shell using `python -c "from db import token; print(token('ops','admin'))"` in the API environment. Never publish them.

```sh
curl -s http://localhost:8765/api/orders -H "Authorization: Bearer $CUSTOMER" -H 'Idempotency-Key: demo-1' -H 'Content-Type: application/json' -d "{\"restaurant_id\":\"$SHOP\",\"items\":[{\"quantity\":2,\"unit_price\":125}],\"dropoff\":{\"lat\":19.08,\"lng\":72.88}}"
curl -N -H "Authorization: Bearer $CUSTOMER" "http://localhost:8765/api/orders/$ORDER/track"
```

Use the returned customer token, restaurant ID and order ID for CUSTOMER, SHOP and ORDER. All amounts are integer minor units. Mock item prices come from the client. A real merchant catalog would own them. See demo.py for the complete executable sequence.

|Operation under /api|Caller and body|
|---|---|
|POST /orders|Customer, required Idempotency-Key. Identical replay returns original PLACED response. Changing an item, destination or optional note (up to 500 characters) returns 409 on retry. Unknown order, item and drop-off keys return 422. Null and omitted notes are equivalent.|
|POST /payments/webhook|Mock provider sends id, type payment.succeeded and data with order_id and amount. X-Signature uses t=unix_seconds,v1=hex HMAC-SHA256 of timestamp + dot + exact body bytes. See simulate.signed. Timestamp tolerance 300 seconds. Invalid signatures return 401 and duplicate credits return 409.|
|POST /orders/{id}/status|JSON status. Merchant advances paid PLACED to ACCEPTED then READY. Assigned rider advances to PICKED_UP then DELIVERED. Customer can cancel PLACED. Merchant or admin can cancel before pickup. Use CANCELLED. No real refund processing.|
|POST /riders/{id}/location|Own rider JWT, lat and lng every five seconds. Test actors start at near.|
|GET /riders/{id}/offers|Own unexpired offers with offer_id and order_id.|
|POST /riders/{id}/offers/{offerId}/accept|Own rider JWT, no body. Late acceptance returns 409.|
|GET /riders/{id}/route|Own active stops with a unique stop number and batch_stop for paired stops.|
|GET /orders/{id}|Owner, relevant restaurant, assigned rider or admin.|
|GET /orders/{id}/track|Customer only. SSE snapshot events include status, location, stale, eta_seconds. Reconnect for latest state.|
|POST /support/ask|Customer sends order_id and question. Replies include selected_tools and as_of. Delay responses also include reason and recent timeline.|
|GET /admin/delays and /admin/metrics|Admin only. Use /admin/delays?offset=0&limit=100. Counts cover that page. Follow next_offset until null. Total covers all open orders.|

Errors have error.code, message, details and request_id inside the error object. Limits default to 1,200 requests per actor per minute, 20 support queries per actor and 60 actor batches per peer. A 429 includes Retry-After.

## Reproduce measurements

~~~sh
python local.py simulate.py default --seed 42 --output default.json
python audit.py default.trace.json
python local.py simulate.py eval --seed 42 --output eval.json
python audit.py eval.trace.json
python local.py simulate.py eval --seed 42 --independent --output cadence.json
python local.py simulate.py fault --output fault.json
python audit.py fault.trace.json
python local.py simulate.py hotspot --output hotspot.json
python local.py simulate.py fanout --output fanout.json
~~~

Run workloads on loopback via local.py. They refuse public targets. For the one-worker, local-quota profile set `TEST_PROFILE=studio` in the launcher environment. Add `--rtt-ms 80` to eval or default for artificial delay split between request and response. Omit the variable to return to two workers with database quotas.

Run sequentially. Independent rider clocks start across the first five seconds and repeat every five seconds. Use `--burst-pings` to start all 100 within one second as in earlier trials, or `--no-independent` to couple movement to polling. Offer polls can use 14 of the 24 HTTP connections at once. Client time includes both queues. The report separates queue wait from in-flight duration by operation. A missed latency target emits a warning in CI.

The fault preset restarts one launcher-owned worker and waits through a real 30-second expiry and 60 seconds of silence after pickup. The default, eval and fault presets export replay files when given an output path. Use ordinary Python with assertions enabled. [Results and limitations](docs/coverage.md).

## Support configuration

Run `python test_support_routing.py` for a JSON report on 84 fixed questions. It compares the selected tools and exact answer with an expired-offer fixture and exits unsuccessfully on any mismatch. It never contacts a provider. See [reproduction and limits](docs/coverage.md).

By default a small local text classifier chooses read tools with no network calls. Set MODEL_ENABLED=1, OPENAI_API_KEY and MODEL to opt into hosted function selection. MODEL_URL can specify a compatible chat completions endpoint. This sends the question to that provider. Only zero-argument allowlisted tools can run. Provider errors use the local fallback. Status and ETA are rendered from authorized data. See support.py for the training examples and test_support.py for routing and failure cases.

## AI usage log

- **21 Dec** — I used Codex to develop the FastAPI routes, PostgreSQL worker, browser demo, tests and documentation. The [integration workflow](.github/workflows/integration.yml) exercises real database transactions, replays reservation histories and runs the browser journeys.
- **22 Dec** — I used Codex to reproduce and fix a dispatch stall. The first query skipped locked jobs but could still wait on a locked order. The [regression test](test_live.py) holds two orders open while a third expires, then checks all three reassignments. I kept support on the free local classifier.

See [architecture](ARCHITECTURE.md), [coverage](docs/coverage.md) and [walkthrough](docs/walkthrough.md).
