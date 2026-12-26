# Tomato Live | Release checks

## 26 December · Reviewer and operator checks

Start with `python verify_live.py --health-only` using the [Studio URL](../README.md#free-evaluation-instance). To observe a real expiry with no operator credentials, run [the public demo](../README.md#verify-a-live-handoff). For a repeatable local run use `python local.py verify_live.py --public-demo`. This mode and the read-only flag are mutually exclusive. No private keys, operator routes or externally signed webhook requests are used by the public client.

If a write loses its response, inspect the order history before repeating an action. The readiness loop ends before the first session request. A new public run starts a separate order. Inspect the [sample transcript](evidence/public-handoff.txt) for an example of the full sequence.

To rehearse the scheduled monitor on Linux, run `bash ci/monitor_test.sh` from the repository root with jq installed. The test replaces the clock, network and sleeps with fixtures. A recovered probe emits a warning. An invalid worker response, quota response or redirect ends the run. A persistent gateway outage exhausts four health reads. The schedule remains every eight hours with a cutoff after 31 January 2027 IST.

## 25 December · Browser connection recovery

Open Studio and confirm **System online** and an enabled **Run live demo** on a fresh tab. The browser checks `/health` without caching. A slow first check shows **Waking up…** after 3.5 seconds. **Retry now** cancels the outstanding check and starts a fresh read. Each read times out after 12 seconds. After failures the browser waits 2, 4, 8, 16 and then 30 seconds between attempts, respecting longer server delays. A healthy response restores the normal 30-second interval.

Run `python local.py ci/connection.py` with Playwright and Chromium installed to exercise failures on loopback. On a persistent worker or database warning, follow the [recovery runbook](../ARCHITECTURE.md#recovery-runbook). For a browser regression, the prior Studio revision is `7b040c4130931f391cf6a46faf3cb155005e665b`. Keep the existing schema, environment and other services intact.

## 25 December · Check availability before creating orders

Use the [public app](https://tomato-live-studio.onrender.com/) for a presentation. Free hosting may take time to wake. For a read-only check, install the [README dependencies](../README.md#run-the-command-line-demo) and run the following in PowerShell.

~~~powershell
$env:BASE_URL = "https://tomato-live-studio.onrender.com"
python verify_live.py --health-only
~~~

The first request is an anonymous `GET /health`. The verifier accepts HTTP 200 with a JSON boolean `worker` set to true and integer `failed_jobs` equal to zero. It follows no redirects. There are at most four attempts. After consecutive failures the pauses are 4, 20 and 36 seconds, with a 45-second HTTPX timeout per network operation. Only a network error, interrupted response, timeout or a 502, 503 or 504 without a JSON object permits another attempt. A structured worker error, a quota response or a bad success body stops the check.

|JSON field|Meaning|
|---|---|
|utc|UTC probe start time|
|first|Initial status or network exception class, request duration in seconds and available worker counters|
|requests|Each attempt in order. Response bodies, addresses and tokens are excluded.|
|retries|Extra health reads after the first request|
|elapsed_seconds|Total probe duration, including pauses, on success or failure|
|ready_seconds|Time until verified readiness, or null on failure|

Record a recovered first failure separately. During the 24 December release of 35de53c, an independent probe after 16 minutes without test requests saw a connection failure followed by a healthy response at 34.94 seconds. That observation alone cannot identify the source of the connection failure.

The full verifier runs this same preflight before provisioning actors. A failed preflight exits with a nonzero status before any write. The startup loop never retries a write. The later explicit checkout and webhook replay tests exercise duplicate handling on purpose. Keep the [scheduled monitor](../.github/workflows/studio-health.yml) independent of local checks.

### Rollback for the mobile recovery and support update

The verified baseline is [660bd61](https://github.com/staticdreamio/tomato-live/commit/660bd6146a21a9e39bf0ecd28ca1d1a39d359c08). Redeploy that exact commit on **tomato-live-studio** if the new release regresses. Preserve the URL, database and environment. No schema migration is involved. Recheck health, a previous paid delivery, the live contract and the timeout scenario. Leave the other services untouched.

Use the existing scheduled availability check to inspect the response code and duration of each probe. A second-attempt recovery records a warning. This helps distinguish a slow first request from a persistent failure. It cannot prevent a hosting delay before the HTML loads.

### Earlier rollback for the readiness update

The previous verified Studio commit is [35de53c](https://github.com/staticdreamio/tomato-live/commit/35de53c4c24a82eecada5422881ff93455198715). This release requires no schema or environment changes. If a persistent regression is specific to the new revision, deploy that previous commit on **tomato-live-studio** only. Keep its database, secrets and URL intact. Leave the original and fallback services alone. Verify health, one previously paid delivery, the full API and the timeout demo using the restored revision. For a database fault or an exhausted job, use the [recovery runbook](../ARCHITECTURE.md#recovery-runbook).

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

Review [the scheduled health check](../.github/workflows/studio-health.yml) for failures. It probes the public worker up to four times and warns on recovery. The database also records the latest completed probe in tomato_ops.studio_status. A failed Actions run is visible in GitHub. Personal notification settings determine who receives alerts. Free hosting can sleep and the scheduler may run late.

The 21 December baseline used 42b87f7 for the API reference and 0d205ee before the Checks view. The current rollback target is listed at the top of this guide.
