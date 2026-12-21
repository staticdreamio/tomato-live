# Tomato Live | Earlier Render release

This page records the 0d205ee build. See [the current release report](release-checks.md) for updated monitoring, live bonus verification and rollback.

[Open Tomato Live](https://tomato-live-studio.onrender.com/) | [Health](https://tomato-live-studio.onrender.com/health) | [API](https://tomato-live-studio.onrender.com/docs) | [Deployed revision 0d205ee](https://github.com/staticdreamio/tomato-live/commit/0d205eeb6fe9b7cc5e2fc522c99c815a46a62208) | [GitHub Actions](https://github.com/staticdreamio/tomato-live/actions/runs/50811664924)

The [desktop and phone screenshots](https://github.com/staticdreamio/tomato-live/actions/runs/50811664924/artifacts/17443230085) were captured by Chromium in the Compose job. Both jobs passed. GitHub may require sign-in to download the archive.

## Demonstrate it in 90 seconds

1. **0–15 seconds**. Start with the page open and the worker online. Choose Rider timeout and Run live demo. Follow the order from checkout to the restaurant. All payments are simulated.
2. **15–45 seconds**. Open Activity. Show the actual offer time, return to Live demo and let Rider A's 30-second deadline expire. Point out HTTP 409 and the second offer.
3. **45–65 seconds**. Ask why the order is delayed. After Rider B accepts, compare the historical expiry with the current status. Follow the ETA, pickup and delivery.
4. **65–90 seconds**. Show the single assignment and ten recorded events. Use Reset demo to return to Standard. Use Place order for a manual walkthrough.

The first practice question is **Why does a READY order survive an API crash?** Answer before opening the [15- and 20-minute scripts](walkthrough.md). They include the three-line entry draft and camera checks. A human rehearsal and submission remain outstanding.

## Live observations on 21 December 2026

- A manual order for two burgers retained its simulated payment after reload. After a separate Render deploy, a fresh HTTPS read confirmed the same delivered order, amount of 49,800 minor units and eight events. The database held five applied migrations.
- The phone-width run placed the order at 19:02:26 IST. Rider A got the offer at 19:02:33, expired at 19:03:03 and received a late 409. Rider B was offered at 19:03:03, accepted at 19:03:05, picked up at 19:03:14 and delivered at 19:03:22. Support identified the expiry, then reported it as historical after assignment.
- The desktop Standard run resumed after a reload at 75% of the pickup leg and completed delivery. These were browser viewport checks. The map illustrates simulated coordinates on a schematic route.
- The independent CLI timeout took 35.67 s. The stream reflected movement and the estimated time changed from 973 to 216 seconds. The rider route ended with zero stops for the order.
- Post-demo checks found zero active streams, outstanding claims, inconsistent claims, failed jobs and backlog. All three Render services returned HTTP 200 with a healthy worker. The earlier revisions remained dbb7d46 on main and bcafa4d on the previous candidate branch.

## Verification matrix

Results reflect the working project checklist. Only the organizers can confirm scoring and fixture compatibility.

|Area|Private check and result|Render evidence|Remaining limit|
|---|---|---|---|
|M1 API|Pass, test_demo and test_protected_matrix|14/14 documented operations and six assets|Official fixture unavailable|
|M2 lifecycle|Pass, test_idempotency_payment and 224 role and transition rejections|Retry, acceptance, pickup and delivery|No real refund handling|
|M3 locations|Pass, test_coordinate_validation and test_position_lock_expiry|Both rider paths and movement|Spherical distances, simulated GPS|
|M4 dispatch|Pass, test_cross_radius and test_concurrent_demo_groups_and_cli|A expired, B won, old acceptance 409|Locked positions can be skipped|
|M5 tracking|Pass, test_frame_lifecycle and 100-reader fanout|Authenticated movement frame, changed ETA and browser recovery|Sustained slow readers untested|
|M6 payment|Pass, test_independent_webhook and test_payment_and_rate_boundaries|Signed payment accepted once, replay 409|No independent organizer payment|
|M7 support|Partial, test_tools, test_partial_selection and four phrasing controls|Local classifier answered tracking and delay questions|Hosted selection disabled to keep support free|
|Engineering|Pass for tested stack, recovery, two processes, Compose and Chromium|Persistent order across replacement, healthy monitor sample|No SLA or external alerts|
|G1 ownership|Pass, test_twenty_contentions and audit replay|One winner and release per demo|Public races intentionally excluded|
|G2 workload|Pass, three final local runs, 700 deliveries|No public stress|Synthetic service times|
|Batching|Pass, test_route_boundaries and test_parallel_capacity_and_batch|Single-stop route verified|Two-stop path tested locally|
|Surge|Pass, test_surge_and_stale and test_cross_radius|B outside 3 km received the next offer|No public saturation test|
|Rate limiting|Pass, multiprocess_check.py and test_tracking_support|Single-process configuration|No public flooding, counters reset at restart|

## Performance and recovery

These runs used seed 42, 100 riders, capacity two and two worker processes on Windows with PostgreSQL 17.6. Other checks ran concurrently at times. The client clock includes waiting to send READY and polling for an offer. Server p95 uses database event times. A single run cannot establish the cause of a slowdown.

|Client configuration|Completed|Client p95 / p99 seconds|Server p95 seconds|
|---|---|---|---|
|Earlier independent client, default|200/200|10.066 / 12.357|0.108|
|Earlier independent client, eval|300/300|4.264 / 5.987|0.101|
|Bounded client, default|200/200|0.856 / 0.905|0.092|
|Bounded client, eval|300/300|0.857 / 0.912|0.098|
|Bounded client, default repeat|200/200|0.817 / 0.883|0.100|

See the [measurements](evidence/studio.json) for scheduler, queue and pool timings, including the initial disconnected-read attempt. The three final runs needed zero read retries. A separate fault run recovered a silent rider, restarted one worker, reconnected three times and reassigned 0.273 s beyond the deadline. The sixth queued hotspot offer arrived at 0.904 s. Local p95 after acknowledgment on one movement across 100 streams was 110 ms.

## Reproduce

Run as a regular user with Python 3.13, PostgreSQL 17 contrib, initdb and pg_ctl on PATH. Use a private machine. The launcher creates a fresh database per invocation and trusts local loopback connections.

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt ruff==0.15.12
python -m pip check
ruff check .
ruff format --check .
python local.py -m pytest -q -k "cross_radius or cancelled_exhaustion or browser_sessions or concurrent_demo_groups or backoff_ceiling"
python local.py -m pytest -q
python local.py -m docs.review_probes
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
~~~

Only run the following on an authorized origin with its WEBHOOK_SECRET and a temporary ADMIN_TOKEN already supplied privately. The browser demonstration requires neither credential.

~~~powershell
$env:BASE_URL = "https://tomato-live-studio.onrender.com"
python verify_live.py
python demo.py timeout
~~~

## Rollback

The studio has manual deployments. If a regression appears, redeploy 483fabc on the studio service only. It already supports migrations 001–005 and the same schema. Keep the database and secrets unchanged. Check health and the signed demo, then verify an existing synthetic order. For storage failures, follow the [recovery runbook](../ARCHITECTURE.md#recovery-runbook). The older public services use separate state and remain available independently. Free hosting can sleep. The four-hour samples are observations, without an external alert destination.
