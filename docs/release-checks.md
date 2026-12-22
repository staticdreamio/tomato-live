# Tomato Live | Release checks

## 22 December · Dispatch and tracking

See the [current verification tracker](coverage.md), [latest integration runs](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml) and [replayable measurement](evidence/studio-2026-12-22.json). The previous working Studio revision is [93762fc](https://github.com/staticdreamio/tomato-live/commit/93762fc12d62b1002ae46b5bad2b81f7abb2274f). This update needs no migration or configuration change.

To roll back this update, redeploy `93762fc12d62b1002ae46b5bad2b81f7abb2274f` on **tomato-live-studio** alone. Keep the persistent schema and environment intact. Check /health and a previously paid order, then run that revision’s verifier and timeout demo. The new verifier checks timestamp parity that the previous revision did not guarantee.

## Earlier baseline · 21 December

[Open the demo](https://tomato-live-studio.onrender.com/) · [Verified studio baseline](https://github.com/staticdreamio/tomato-live/tree/42b87f754711a5a3df78eca2748e9e13cc2b0acf) · [GitHub checks](https://github.com/staticdreamio/tomato-live/actions/runs/50838150167) · [Local measurements](evidence/release-workloads.json)

The deployed browser passed a fresh desktop order with a reload during assignment, a mobile timeout and the two-order checks. Reflow checks covered widths of 375, 390, 768 and 1440 pixels. A fingerprint of a previously paid delivery matched before and after deployment. Final checks found zero pending or active reservations, failed jobs, inconsistent claims, backlog and active streams.

### API reference follow-up

After the studio rollout, expanding the stream example in the default API reference produced a 401-pixel document on a 390-pixel screen. The follow-up keeps the built-in Swagger generator and adds a responsive stylesheet. The local browser check opened all 14 operations at the same time at 320, 375, 390, 768 and 1440 pixels. Document width matched viewport width each time. The bearer dialog and stream example were also checked. The web verifier now requests eight assets including this stylesheet. The [branch checks](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml) record the final build.

## A 90-second demonstration

Open the page early to allow a free instance to start. Begin when **System online** appears.

1. Select **Rider timeout** and **Run live demo**. Open Activity. The order and payment precede READY and the first reservation.
2. Wait for the real 30-second deadline. Rider A loses the offer. Look for 409 and Rider B's assignment. Open **View evidence** below a support reply. An earlier expiry can remain on the timeline after the current delay is resolved.
3. Compare a live ETA with the zero at delivery. Check that the order has only one assignment in Activity.
4. Choose **Checks** and **Run dispatch checks**. Two fresh customers in a separate group each place an order. Inspect the expanded radius, recommended sequence, customer estimates and empty final route. Choose **Check support limit** to exercise an isolated customer quota. A run crossing a minute boundary can need more than 21 calls. The test stops at 42 total calls. Network and cold-start times vary.

## Release evidence · 21 December 2026

Application 42b87f7 went live on the free studio with local support enabled. The [public repository](https://github.com/staticdreamio/tomato-live) now opens codex/live-studio. Original main stayed on dbb7d46 and the other candidate stayed on bcafa4d. All three health checks returned 200 with a worker and zero failed jobs after deployment. The [standalone availability check](https://github.com/staticdreamio/tomato-live/actions/runs/50839772915) passed on manual dispatch.

|Area|Private evidence|Live result and scope|
|---|---|---|
|M1 · API|test_openapi_contract and test_protected_matrix|verify_live.py ran 14/14 operations and seven assets. All 13 JSON operations have response models. The 14th documents an SSE frame. The shared actor request with two riders, capacity two, one customer and one restaurant worked without isolation flags.|
|M2 · Lifecycle|test_notes_and_retry and test_idempotency_payment|An identical retry reused the original result. Changing the note gave 409. An unknown field gave 422 and unpaid acceptance gave 409.|
|M3 · Location|test_surge_and_stale and test_brief_nearest_update|A rider returned to an empty area and an offer was visible after 0.319 s in a single run. Location and meal data are simulated.|
|M4 · Dispatch|test_locked_nearest and test_cross_radius|Rider A was offered at 3.01 s and B at 33.39 s. Late A returned 409 at 33.51 s. One expiry and B's win were verified. A persistently locked closest rider may be skipped.|
|M5 · Tracking|test_frame_lifecycle and ci/browser.py|The timeout stream changed from 973 to 216 seconds remaining. Delivery left no route stops at 35.04 s. Estimates use spherical distance and fixed allowances.|
|M6 · Payments|test_independent_webhook|An independently signed synthetic request returned 200. Modified bytes gave 401, replay gave 409. The private organizer grader was unavailable.|
|M7 · Support|35 unit cases, test_no_rider_explanation and test_admin_pagination|Four different delay questions returned NO_ELIGIBLE_RIDER with three tools and a timestamp. Admin agreed. After assignment the current reason cleared to UNKNOWN. The local classifier has a limited English vocabulary.|
|Engineering|81 tests passed, Ruff passed, recovery and process checks passed. CI verified Docker replacement retained the four delivered IDs.|The external monitor passed. Free instances may sleep and future uptime is unverified.|
|G1 · Races|test_twenty_contentions and independent replay|The live timeout had a single winner. Deliberate contention ran only in private tests.|
|G2 · Simulation|One 200-order run, three 300-order configurations and separate failure drills|1,100 successful private deliveries. Public throughput remains unknown.|
|Batching|test_route_boundaries|The browser compared two stops at 172 and 246 seconds with their customer snapshots, delivered both and checked for an empty route.|
|Surge|test_surge_and_stale|The offer event showed zero free local slots. A rider at 4.01 km was reached within the expanded 6 km radius.|
|Limits|multiprocess_check.py|Customer A received 429 on question 21 with a 29-second retry interval. Customer B succeeded. Process-local production counters reset on restart.|

## Private workload results

Python 3.13.2, PostgreSQL 17.6, 100 moving riders, capacity two, seed 42. The default run schedules 200 creates over 40 seconds. Eval schedules 300 over 120 seconds. The studio profile uses one worker with process-local rate counters. Default uses two workers with SQL counters. Several independent runs overlapped. Timing variance prevents attributing changes to a single fix.

|Run|Delivered|Client p95 / p99 in seconds|Server p95 in seconds|Elapsed in seconds|
|---|---:|---:|---:|---:|
|Earlier studio profile, 3fe1cad|300/300|2.445 / 2.849|0.115|125.885|
|Release, studio profile|300/300|0.844 / 0.902|0.110|122.324|
|Release, studio with 80 ms artificial round trip|300/300|1.048 / 1.106|0.111|123.160|
|Release, default|200/200|0.856 / 0.916|0.091|42.252|
|Release, two-worker eval|300/300|2.437 / 3.088|0.095|125.784|

Each new workload completed with zero remaining claims, peak occupancy two, no expired acceptances and no HTTP read retries. The 300-order creation spans were 119.61–119.63 seconds. The last READY acknowledgment arrived at 119.71, 120.18 and 122.76 seconds respectively for the three new eval runs. Elapsed time includes accelerated pickups, drops and shutdown of the simulated clients. Drain now starts at the final READY acknowledgment. The client timer includes queuing and polling. The database timer spans READY to first offer. On the slower two-worker run, p95 client queueing was 1.084 s. Treat the private measurements as reproducible workload examples. No stress test used the public service.

The fault scenario restarted a worker, saw one late 409, restored stale tracking and reconnected three times. The sixth hotspot offer arrived at 0.901 seconds. For one movement across 100 open streams, p95 from sending the ping to observing the event was 122 ms. A notification can arrive before the caller reads the HTTP acknowledgment, explaining negative acknowledgment-relative samples. Sustained proxy performance remains unmeasured.

## Reproduce

Follow the [installation instructions](../README.md). Use a private machine with no other database on the test ports. The launcher creates a new database per run. The following commands are for PowerShell.

~~~powershell
python -m pip check
ruff check .
ruff format --check .
python local.py -m pytest -q
python local.py demo.py timeout
python local.py recovery
python local.py multiprocess_check.py
python local.py plans.py
python local.py simulate.py default --seed 42 --output default.json
python audit.py default.trace.json
python local.py simulate.py eval --seed 42 --output eval.json
python audit.py eval.trace.json
python local.py simulate.py fault
python local.py simulate.py hotspot
python local.py simulate.py fanout
$env:TEST_PROFILE = "studio"
python local.py simulate.py eval --seed 42 --output studio.json
python audit.py studio.trace.json
python local.py simulate.py eval --seed 42 --rtt-ms 80 --output latency.json
python audit.py latency.trace.json
Remove-Item Env:TEST_PROFILE
~~~

Use a virtual environment with Ruff 0.15.12 for lint. For the browser, install Playwright 1.55.0, run `python -m playwright install chromium --only-shell`, then run `python local.py ci/browser.py`. Actions uploads screenshots, sanitized workload reports and traces. Test environments use disposable actors. Avoid capturing tokens or environment files in evidence.

For a controlled deployment check, supply BASE_URL, the matching mock WEBHOOK_SECRET and a short-lived ADMIN_TOKEN only to a trusted local process. Run `python verify_live.py` then `python demo.py timeout`. To reproduce the browser runs against the studio set DEMO_ORIGIN to the studio URL and run `python ci/browser.py`. These commands create synthetic orders. Never run the workload generator on a public service.

## Free hosting and rollback

The original deployment follows main. The earlier candidate follows codex/release-72c5492. The studio uses manual releases from codex/live-studio. [Render's free allowance](https://render.com/docs/free) is shared across the workspace. On 21 December before rollout the dashboard showed 6.9 of 750 instance hours and 3 of 500 build minutes. In a 31-day month, six studio probes, three original probes and three independent readiness checks daily would consume about 93 running hours at 15 minutes each if every probe caused a separate wake. Real usage also includes spin-up, retries, testing and visitors. Check the dashboard weekly.

Review [the scheduled health check](../.github/workflows/studio-health.yml) for failures. It probes the public worker and retries once. The database also records the latest completed probe in tomato_ops.studio_status. A failed Actions run is visible in GitHub. Personal notification settings determine who receives alerts. Free hosting can sleep and the scheduler may run late.

If the reference update fails, select the studio alone and redeploy **42b87f754711a5a3df78eca2748e9e13cc2b0acf**. The earlier fallback before the Checks view is 0d205eeb6fe9b7cc5e2fc522c99c815a46a62208. This change adds no application migration. Leave the schema, credentials and other services unchanged. Use that revision's verifier after rollback. Confirm health, a previously delivered order, signed payment and tracking. For a persistent failure follow the [recovery runbook](../ARCHITECTURE.md#recovery-runbook).
