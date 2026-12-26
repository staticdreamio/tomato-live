# Live verification from a clean client | 26 December 2026

The baseline was [ae4ef99](https://github.com/staticdreamio/tomato-live/commit/ae4ef99a7d09ce39b5bf7ec7d3eb96f9c79dbbd3). This change covers the reviewer client, availability checks and documentation. The served API, database schema, dispatch worker and browser are unchanged.

|Phase|Evidence|Scope and limits|
|---|---|---|
|0 · Baseline|The private Studio profile passed 209 tests before the change. The first public health response on 26 December took 17.90 seconds.|The independent [scheduled probe](https://github.com/staticdreamio/tomato-live/actions/runs/51905894281) saw two 502s about eight seconds apart. A [later run](https://github.com/staticdreamio/tomato-live/actions/runs/51964290820) returned 200 in 17.48 seconds. The failed run alone cannot establish the cause or duration of the outage.|
|1 · Handoff and capacity|[check_handoff](../demo.py) checks the two observed offer IDs, expiry time, winner, payment count and final state. The negative cases in [test_verify_live.py](../test_verify_live.py) replace an offer, add a winner, move expiry before its deadline and duplicate payment.|These checks cover the demonstrated order. Concurrent claims remain covered by the existing contention tests and workload audits.|
|2 · Access and payment|[test_public_demo_without_operator_access](../test_live.py) runs with both signing secrets removed from the client and an unusable operator token. It checks the destinations, session tokens and write counts. The two-test run with test_demo passed both public and privileged paths.|The public command initiates one server-signed mock payment. Use the operator verifier for raw webhook replay and privileged metrics.|
|3 · Tracking and support|In a [public demonstration](evidence/public-handoff.txt) against Studio, the late attempt returned 409, support reported OFFER_TIMEOUT, B won and the ETA changed from 1110 to 395 seconds. Support and the order read matched the stream. After assignment the expiry was historical.|The server recorded B's offer 0.325 seconds after A's deadline in this single run. This is separate from simulated travel time and workload percentiles.|
|4 · Tests|The private one-worker Studio profile passed 215 tests, including the real expiry. Run `python local.py -m pytest -q` for the default two-worker profile. The [workflow](../.github/workflows/integration.yml) tests the monitor in Bash and runs both workload presets privately.|Public checks use isolated synthetic orders. No public stress run.|
|5 · Availability|The [probe tests](../test_verify_live.py) passed 27 cases. The simulated pair of fast 502s followed by a healthy reply now takes 24.75 seconds including reads. The [monitor rehearsal](../ci/monitor_test.sh) covers eight outcomes without waiting or making requests.|Retries apply only to the anonymous health read. Scheduled execution time, personal notification delivery and continued availability cannot be guaranteed.|
|6 · Review|Follow the [clean client instructions](../README.md#verify-a-live-handoff) and the [walkthrough](walkthrough.md#demonstrate-the-handoff-from-a-fresh-clone).|The terminal and browser run separate orders.|

# Browser connection recovery | 25 December 2026

On [7b040c4](https://github.com/staticdreamio/tomato-live/commit/7b040c4130931f391cf6a46faf3cb155005e665b), returning an HTML startup page for the first health request left Chrome showing **Reconnecting** at the seven-second test deadline. This reproduces a failure mode without identifying the cause of any particular live interruption.

On a private Studio instance, [the browser test](../ci/connection.py) reached **System online** with the run button enabled in all eight cases. It recorded zero writes. Cases cover HTML, a missing browser timeout helper, a connection reset, a failed job, a manual retry, a rate limit, a stalled request and three consecutive 503 responses. The worker case also checks both order controls remain disabled and the recovery message fits a 360 px screen. The [API suite](../test_live.py) passed 209 tests, including the uncached health response.

# Support and mobile recovery | 25 December 2026

The baseline was [660bd61](https://github.com/staticdreamio/tomato-live/commit/660bd6146a21a9e39bf0ecd28ca1d1a39d359c08). All fault injection ran on loopback using disposable orders. No schema, evaluator route or payment signature changed.

|Priority and scope|Test and evidence|Result and limits|
|---|---|---|
|P0 · M7 support|[support.py](../support.py) and [84 fixed questions](../test_support_routing.py) compare exact text, selected tools and reason against an expired offer.|The original implementation passed 59/84. The first 60 improved from 43 to 60. A second set exposed four more missed delay descriptions. All 84 passed after both corrections. These regression examples were used in development. Accuracy on unseen messages remains unmeasured.|
|P0 · M4 and M5 mobile handoff|[Mobile check](../ci/resilience.py) drops an offer lookup and holds back support until assignment. The first run stopped at Offered instead of reaching Assigned.|With independent reads and a nonblocking support request, Chrome showed A's 409 and B's acceptance while the support request was still outstanding. Exactly one payment and two acceptance requests were observed. This demonstrates a failure mechanism. The earlier public timeout did not include a request trace.|
|P0 · M2 and M6 payment|The same check drops the successful payment response and toggles offline mode. It also simulates a first health response of 503.|The page confirmed Paid from the server and resumed through delivery with one payment request. With A’s entire offer hidden, authenticated event history supplied the expired offer ID. A returned 409, B accepted and the final two-order audit found two winners and zero outstanding claims. The health retry cannot repair a platform outage before the HTML is served.|
|P1 · Dispatch visibility|[Browser test](../ci/browser.py) opens Activity on desktop and mobile. [app.js](../web/app.js) derives statistics from server events scoped to the demo order.|Standard checkout, timeout, fresh and stale ETA, support, delivery and three bonus checks passed locally. The elapsed time shown in Activity is a single-order measurement.|
|P0 · Regression|Full suites on local Windows, Python 3.13 and PostgreSQL 17.6. Each database starts empty.|208 passed with one worker in 111.46 s and two workers in 116.36 s. The audit found no retained reservations. These suites include deliberate locks, stale data and broken jobs. Use simulator traces to evaluate latency.|

Run these commands from a clean environment with [the project dependencies](../README.md), PostgreSQL and Chrome. The JSON benchmark exercises only local routing. Browser failures are injected only on a private service.

~~~powershell
python test_support_routing.py
python -m pytest -q test_support.py test_support_routing.py
python local.py -m pytest -q
$env:TEST_PROFILE = "studio"
python local.py -m pytest -q
python -m pip install playwright==1.55.0
$env:BROWSER_CHANNEL = "chrome"
python local.py ci/browser.py
Remove-Item Env:TEST_PROFILE
python local.py ci/resilience.py
~~~

Use [the release guide](release-checks.md) for availability and rollback. The [integration runs](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml) check the public branch against an isolated Compose stack.

# Startup readiness and evaluator setup | 25 December 2026

[Release and rollback steps](release-checks.md) · [API reference](https://tomato-live-studio.onrender.com/docs) · [Integration runs](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml)

The 24 December release, 35de53c, passed all 14 live operations, the standard and timeout browser journeys and all three bonus checks. Its paid order fingerprint survived deployment. After 16 minutes without test traffic the first connection failed. The second probe was healthy at 34.94 seconds. The verifier now preserves that distinction on every run.

|Phase|Check|Observed result|
|---|---|---|
|0 · Baseline|Run the new readiness tests and the OpenAPI example assertion against 35de53c.|The initial 22 checks failed. The CLI lacked a health-only option and the request schema lacked an explicit example. Swagger suggested 500 of each actor type.|
|1 · Readiness|[verify_live.py](../verify_live.py) and [test_verify_live.py](../test_verify_live.py) cover startup errors, invalid worker counters, redirects, credentials and write isolation.|22 tests passed with the final test for a missing payment secret. In the simulated 502 recovery case the first read took 0.25 s and readiness took 4.5 s. Three failed reads stopped before writes.|
|2 · Evaluator setup|[api.py](../api.py) supplies a four-actor request. test_openapi_contract checks the exact payload against the README example.|Local Chrome showed two riders, one restaurant and one customer at 375, 768 and 1,440 px. Expanding all 14 operations at each width showed no horizontal overflow or page error.|
|3 · Regression|Fresh PostgreSQL 17.6 databases on Windows with Python 3.13.2, one worker with local limits and two workers with SQL limits.|124 tests passed in each profile, 106.80 s and 108.75 s respectively. Both history audits finished with zero remaining reservations.|
|4 · Release check|Run the read-only probe against the previous Studio build, then use the procedure in the release guide for the candidate.|The previous build returned HTTP 200 on its first health request in 17.609 s. This one observation cannot predict future availability.|

To reproduce with the [local setup](../README.md#run-the-command-line-demo), use the following PowerShell commands.

~~~powershell
python -m pytest -q test_verify_live.py
python local.py -m pytest -q
$env:TEST_PROFILE = "studio"
python local.py -m pytest -q
Remove-Item Env:TEST_PROFILE
$env:BASE_URL = "https://tomato-live-studio.onrender.com"
python verify_live.py --health-only
~~~

# Current delays and earlier timeouts | 24 December 2026

[Fault observations](evidence/fault/timeout.json) · [Replay trace](evidence/fault/timeout.trace.json) · [Workload timings](evidence/client-2026-12-24.json) · [Demo steps](walkthrough.md#extra-minute-for-a-tracking-interruption) · [CI](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml)

This candidate started at 9b4bf9e. Verification ran on Windows with Python 3.13.2, PostgreSQL 17.6, fresh databases on loopback and the free local classifier. The one-worker Studio profile uses process-local rate limits. The two-worker default profile uses SQL limits. The live service stayed on a127ab9 during development. Deployment and live checks belong to the release pass.

|Phase and priority|Implementation and check|Result and limits|
|---|---|---|
|0 · P0 M5, M7|Run test_stale_after_expiry and test_current_timeout_is_not_also_historical against the original support.py.|Three failures. Tracking omitted the last known time, a stale delay answer gave the earlier expiry alone, and a current timeout was described twice. The integration failure also showed different timestamp formats.|
|1 · P0 tracking and delay|support.answer uses snapshot.location.seen and the most recent expired event in the authorized timeline. test_delay_after_timeout compares REST, reconnected SSE, support, route and admin results.|The current cause changed from OFFER_TIMEOUT to UNKNOWN on assignment, STALE_LOCATION on silence and UNKNOWN on recovery. A missing position supplied no timestamp. Another customer got 403 on all three customer reads. The delivered order disappeared from the route and open delays.|
|2 · P0 deadline and replay|The same test confirms the acceptance is blocked before a shortened deadline. scenarios.fault uses the real 30-second window, restarts one worker and waits 60 seconds after a new pickup ping. audit.replay checks releases and expiry deadlines.|The late rider got 409. The second rider won once and delivered. Seven matching snapshots, one expired reservation and zero open claims. test_fault_trace rejected a wrong winner, a wrong release, a substituted expiry ID, a future deadline and an absent deadline map.|
|3 · P0 demo|web/app.js and web/map.js use server state for the paused rider. ci/browser.py requests the exact support question so an automatic status reply cannot satisfy the check.|The first test listened to all support replies and caught the automatic delivery update. After matching the question, Chrome passed desktop checkout and mobile timeout, pause, reload, real stale ETA, recovery and final delivery. Four orders, one expiry, no open claims. All three bonus checks passed.|
|4 · P1 simulation latency|simulate.RequestBudget limits simultaneous polls to 14 within 24 connections. test_polls_leave_room_for_updates exercises 100 competing readers. first_ping staggers rider clocks. The burst option preserves the original start pattern.|See the timing comparison below. The connection budget belongs to the private simulator. No public rate limits, dispatch deadlines or rider freshness thresholds changed.|
|5 · P1 regression|Run the full test suite once in each profile, then docs.review_probes.|102 passed in 109.84 s with two workers and 102 in 108.89 s with one. No reservations remained. Eight stored traces covered 2,100 healthy deliveries. The independent probe also rejected 224 invalid transitions and two corrupt histories.|

### One order through recovery

The first offer expired. Rider B took over and reported a new location after pickup. At the next check the last location was 60.27 seconds old. The current ETA disappeared, and the reply showed both the last rider update and earlier expiry. The next ping restored an ETA of 23 seconds. Delivery returned zero. After assignment, the earlier expiry remained in the last 12 events. A much older event can fall outside this window.

A separate hotspot test delivered the control order in 0.188 seconds while six orders contended for a single slot. The last competing offer appeared at 0.903 seconds. For 100 simultaneous readers the tracking p95 from ping send was 0.115 seconds. Some stream updates arrived before the HTTP acknowledgment. The two observations use different response paths.

### Client latency investigation

All runs used seed 42, 100 riders, capacity two and accelerated service. The 200-order run schedules over 40 seconds and the 300-order run over 120 seconds. Each trial started on a fresh database without warm-up. Some independent test processes overlapped. Each row below shows the median and worst of three per-run percentiles in seconds. The client clock starts before sending READY and includes queuing, transport and polling. The database clock measures READY to the first offer event.

|Profile and schedule|Client p95 median / worst|Client p99 median / worst|Database p95 median / worst|Runs meeting both client targets|
|---|---:|---:|---:|---:|
|Two workers, 200 orders, 180 ms, original burst|2.876 / 3.568|3.080 / 5.683|0.094 / 0.100|0/3|
|Two workers, 200 orders, 180 ms, burst and poll limit|2.711 / 5.599|3.091 / 6.648|0.111 / 0.840|1/3|
|Two workers, 200 orders, 180 ms, spread and poll limit|2.006 / 2.092|2.186 / 2.395|0.094 / 0.104|3/3|
|Studio, 200 orders, spread and poll limit|0.848 / 3.558|0.897 / 4.234|0.110 / 0.111|2/3|
|Studio, 300 orders, spread and poll limit|0.888 / 1.065|0.932 / 1.400|0.111 / 0.118|3/3|

In the slow Studio run at 200 orders, p95 client time was 3.558 s and p99 was 4.234 s. Offer polls waited 2.403 s at p95 just to start a request. Database dispatch p95 was 0.109 s. A separate repeat with no other project checks running measured 1.344 s at p95 and 1.591 s at p99. The outlier stays in the three-run comparison. All three 300-order Studio runs met both targets.

Across 18 private benchmark runs, including the baseline and intermediate versions, 3,900 deliveries matched the expected winners. The audit and a separate reader found no duplicate winners, overlapping slots, expired accepts, unresolved orders or residual claims. Peak occupancy was two. The six regular Studio runs account for 1,500 of these orders. The fault and browser runs are separate.

With 180 ms added round-trip time, the original schedule synchronized the first 100 pings inside one second, repeating the burst every five seconds. Limiting polls alone helped READY requests but left a slow outlier. Staggering the same independent clocks over five seconds spread the load. The runs still generate five-second updates and include time spent waiting for either gate. With the new client, `--burst-pings` restores the earlier pattern and retains the poll cap.

In single two-worker runs with no added delay, client p95 went from 0.805 s on the baseline to 2.014 s on the candidate. Database p95 went from 0.095 to 0.097 s. The candidate still met the 2.5 s target, but this variation deserves monitoring. The experiments measure a private load generator with different request timing. They do not establish a hosted speedup or the exact cause of the 23 December outlier.

### Reproduce this candidate

Use the [README setup](../README.md#run-against-an-isolated-database) and run the commands sequentially. Use `TEST_PROFILE=studio` for the Studio checks and unset it for the two-worker comparisons. Keep each run's output separate. The full browser journey requires Playwright and Chromium and takes over two minutes. For the original comparison run 9b4bf9e with `--rtt-ms 180` and no burst flag.

~~~sh
python local.py -m pytest -q --tb=line
python local.py -m docs.review_probes
python local.py simulate.py fault --output fault.json
python audit.py fault.trace.json
python audit.py docs/evidence/fault/timeout.trace.json
python local.py simulate.py default --seed 42 --rtt-ms 180 --burst-pings --output burst.json
python local.py simulate.py default --seed 42 --rtt-ms 180 --output spread.json
python local.py simulate.py default --seed 42 --output default.json
python audit.py default.trace.json
python local.py simulate.py eval --seed 42 --output eval.json
python audit.py eval.trace.json
python local.py simulate.py hotspot --output hotspot.json
python local.py simulate.py fanout --output fanout.json
python local.py ci/browser.py
~~~

# Dispatch under load | 23 December 2026

[Timing and workload data](evidence/dispatch-2026-12-23.json) · [Worker](../worker.py) · [Regression tests](../test_dispatch.py) · [Integration runs](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml) · [Walkthrough](walkthrough.md)

The tests used Python 3.13.2 and PostgreSQL 17.6 on Windows with a fresh loopback database per run. Studio uses one worker and local rate limits. The default profile uses two workers and SQL rate limits. The measurements below cover the local candidate. The [public app](https://tomato-live-studio.onrender.com/) stayed on a127ab9 during these checks.

|Phase and priority|Check|Result|
|---|---|---|
|0 · P0 baseline|Run the same test_dispatch.py against an archive of a127ab9 in each profile.|Idle passed. Busy recovery missed four seconds. Processing a signal also changed an already overdue job’s due time. Two failures and one pass per profile.|
|1 · P0 dispatch and positions|worker.run checks for availability between jobs. worker.WAKE advances future retries only. Run test_supply_wakeup and test_supply_wakeup_preserves_queue_age.|Three passed per profile. Both newly available riders received the correct offers. The unrelated order remained asleep and the overdue job kept its priority.|
|2 · P0 contention and recovery|Run the focused Studio selection below, then the full suite with two workers.|14 selected tests passed in 52.55 s and 91 tests passed in 111.65 s. Both included test_twenty_contentions. Each audit ended with zero reservations.|
|3 · P1 history and lifecycle|Run docs.review_probes. Review the output as well as the exit status.|Eight stored traces covered 2,100 deliveries. The probe rejected 224 disallowed transitions and two damaged histories. Worker health returned 200, 503 and 200 before exhaustion, during exhaustion and after cancellation.|
|4 · P1 workload|Run both seed 42 presets in each profile. Replay exported histories with audit.py.|See the comparison below. The private simulator uses accelerated service and synthetic payments.|
|5 · P1 batch limits|Run plans.py on 100 riders and 300 waiting jobs, including 20 overdue. CI runs this check and both worker profiles.|The query took 2.357 ms in one EXPLAIN ANALYZE run. One batch consumed 16 of 100 signals and advanced 16 retries. All 20 overdue jobs retained their timestamps. The write runs inside a rolled-back fixture.|

## Returning riders and released slots

Each run placed three isolated orders at the 30-second retry cap. One rider moved back into range, a second released their only slot through cancellation, and the third group had no riders. All groups shared coordinates. In the busy case the test kept rescheduling eight unrelated jobs for 4.5 seconds. A held position forced the real contention retry and each completed miss went back behind older due work. A separate pending offer received a shortened 400 ms deadline to measure expiry lag. The normal deadline remains 30 seconds.

|Workers|Queue|Return to offer, before → after|Release to offer, before → after|Expiry to reoffer, before → after|Oldest due sample, before → after|
|---:|---|---:|---:|---:|---:|
|1|Idle|0.061 → 0.042|0.065 → 0.022|0.068 → 0.108|0.067 → 0.108|
|1|Busy|5.086 → 0.662|5.063 → 0.671|0.547 → 0.566|0.554 → 0.581|
|2|Idle|0.027 → 0.023|0.057 → 0.036|0.038 → 0.028|0.048 → 0.030|
|2|Busy|4.733 → 0.237|4.725 → 0.242|0.212 → 0.232|0.283 → 0.301|

All times are seconds. Each cell compares one run per version. Temporary test triggers timestamp the supply signal and its consumption. Return and release timings start at signal insertion and end at offer creation, followed by a check through the rider API. The last column samples the oldest due timestamp among the watched jobs. Under pressure the unrelated expiry took about 20 ms longer in each comparison. Both recoveries and reoffers stayed inside the internal four-second target after the change. A larger backlog can still delay offers.

## Private workloads

Seed 42, 100 moving riders, two slots per rider, independent five-second target pings, no added network latency. The 200-order preset schedules over 40 seconds. The 300-order preset schedules over 120 seconds. Client time starts before the READY request and includes client queuing and polling. Database time runs from the READY event to the first offer event. Span covers order creation requests. Drain runs from the last READY acknowledgment until completion. All times are seconds.

|Worker count|Version|Delivered|Client p95 / p99|Database p95 / p99|Span|Drain|
|---:|---|---:|---:|---:|---:|---:|
|1|Baseline|200/200|0.830 / 0.884|0.108 / 0.119|39.809|2.317|
|1|Candidate|200/200|0.801 / 0.847|0.108 / 0.115|39.801|2.372|
|1|Baseline|300/300|0.860 / 0.927|0.109 / 0.116|119.602|2.320|
|1|Candidate|300/300|0.872 / 0.918|0.112 / 0.121|119.609|2.303|
|2|Baseline|200/200|2.693 / 2.956|0.100 / 0.121|39.822|2.897|
|2|Baseline repeat|200/200|4.591 / 5.059|0.101 / 0.199|39.824|7.502|
|2|Candidate|200/200|0.851 / 0.872|0.099 / 0.110|39.802|2.178|
|2|Candidate repeat|200/200|2.899 / 3.404|0.106 / 0.264|39.812|5.080|
|2|Baseline|300/300|2.499 / 2.893|0.108 / 0.136|119.620|4.052|
|2|Candidate|300/300|0.827 / 0.883|0.099 / 0.107|119.607|2.269|

One-worker baselines are the last matching seed 42 runs from 22 December at a127ab9. Two-worker baselines and all candidate runs took place on 23 December. Each row represents a single run. The first two-worker 200-order baseline missed the internal client p95 target of 2.5 seconds. The repeat also missed the four-second p99 target. In that repeat the p95 client queue wait was 2.094 seconds, the polling interval was 3.129 seconds and database dispatch took 0.101 seconds at p95. These timings measure different parts of the request and cannot be added. Separate local tests overlapped part of the original 300-order baseline. Differences in client queuing and polling make these runs unsuitable for claiming a general throughput improvement.

The first four candidate runs met the internal p95 and p99 targets of 2.5 and 4 seconds. The candidate repeat missed p95 at 2.899 seconds. Its p99 was 3.404 seconds. At p95 the client queue wait was 1.230 seconds, polling interval was 2.298 seconds and database dispatch took 0.106 seconds. Across all 1,200 candidate orders, replay matched every winner to the expected delivery, with at most two slots per rider, zero overlapping reservations, expired accepts, unresolved orders or residual claims. The healthy runs did not exercise expiry. Use the targeted regression above for that case. The [data file](evidence/dispatch-2026-12-23.json) records Git blob IDs for the tested worker and regression because the candidate ran before commit.

## Reproduction

Start with the [local setup](../README.md#run-against-an-isolated-database). Run these commands sequentially. Set `TEST_PROFILE=studio` in the launcher environment for the one-worker checks and unset it for the default profile. Keep the two sets of output files separate. To reproduce the failing case, copy only `test_dispatch.py` into a clean archive of a127ab9 and use the first command there.

~~~sh
python local.py -m pytest -qs test_dispatch.py
python local.py -m pytest -q --tb=line -k "supply_wakeup or backoff_ceiling or locked_orders or brief_nearest or exhausted or cancelled_exhaustion or killed_claim or rollback_and_recovery or locked_nearest or twenty_contentions or cross_radius or position_lock_expiry"
python local.py -m pytest -q --tb=line
python local.py -m docs.review_probes
python local.py plans.py
python local.py simulate.py default --seed 42 --output default.json
python audit.py default.trace.json
python local.py simulate.py eval --seed 42 --output eval.json
python audit.py eval.trace.json
~~~

# Release verification | 22 December 2026

[Live app](https://tomato-live-studio.onrender.com/) · [Backend change](https://github.com/staticdreamio/tomato-live/commit/9f2ebb64f798e226ff1702daac67f1d05ff23c42) · [Continuous integration](https://github.com/staticdreamio/tomato-live/actions/workflows/integration.yml) · [Rollback](release-checks.md) · [Walkthrough](walkthrough.md)

This pass started at 93762fc. Local evidence used Python 3.13.2, PostgreSQL 17.6 and disposable databases on loopback. The Studio profile runs one worker and process-local limits. The default runs two workers and SQL limits. The hosted checks use synthetic orders only.

|Phase and priority|Change and reproduction|Evidence and limits|
|---|---|---|
|0 · P0 baseline|Run the four focused cases below on the original backend.|Two held order locks delayed an unrelated expiry past the three-second test bound. Other regressions exposed HTTP 500 on a missing position, different timestamp formats and HTTP 200 for a mismatched role in a privately signed test token.|
|1 · P0 M3, M4, G1|worker.CLAIM locks the job and order in one query. Run the dispatch selection below under the Studio profile.|10 passed in 43.62 s, including 20 rounds of accept and cancel races. The third order was reassigned before the held orders were released. All three expired once and regained one pending reservation each. A busy order can still wait for its own lock.|
|2 · P0 M1, M2, M6|api.owns_order and snapshot_from_row require the correct role and identity. verify_live.check_evaluator tests the ordinary actor request. Run test_demo and test_order_reads_and_cancellation_require_matching_role.|All four tokens worked and replayed creation returned the same order. The unpaid test order was cancelled without entering dispatch. The isolated paid flow still verifies the signature, replay rejection and all 14 operations. The organizer's private scoring harness is unavailable.|
|3 · P0 M5, M7|api.ping, track and snapshot_from_row. Run test_tracking_snapshot_parity and test_missing_position_recovers_on_ping.|REST, tracking and support matched. After removal of the synthetic position the ETA disappeared, the route retained its stop and support reported STALE_LOCATION. A new ping restored the ETA. The free classifier remains local.|
|4 · P1 workload|[Measurement](evidence/studio-2026-12-22.json) and [synthetic trace](evidence/studio-2026-12-22.trace.json). Replay with the command below.|300 winners, 300 deliveries, two slots maximum, zero expired accepts, unresolved orders or leftover reservations. One private run cannot establish public capacity.|
|5 · P0 browser and bonuses|ci/browser.py in Chrome on the single-worker profile.|Manual checkout, automatic continuation, reload, timeout and historical delay evidence passed. Four paid orders were delivered, with one expiry. The 4.01 km search succeeded. The two stops showed 172 s and 246 s. One customer received 429 on request 21 while the other still got a reply.|
|6 · P1 release controls|.github/workflows/integration.yml, demo.py and verify_live.py. Run test_release_checks_need_assertions.|The verifier imported under optimized Python before the guard. Both entry points now refuse disabled assertions. The single-worker checks run alongside the ordinary suite in CI. See the linked workflow for hosted outcomes.|

### Reproduce the dispatch and tracking checks

The two-worker run of `python local.py -m pytest -q --tb=line` at 3c6c61d passed 87 tests in 95.73 s. History replay found zero remaining claims. A separate one-worker selection covering the release guard, default actor contract, busy order, brief position lock, missing position, matching role and timestamp parity passed seven tests in 4.49 s. Ruff lint and format checks passed.

The follow-up `python local.py -m docs.review_probes` exposed a four-field claim comparison in the independent reader. The current export adds a fifth field for the offer ID. The new test_saved_workloads failed before the fix and passed afterward. The reader now checks IDs at offer, assignment and delivery and compares both receipt lists against the expected orders for new exports. Eight traces with 2,100 deliveries passed, including seven legacy files that predate these identifiers. The same private probe rejected 224 disallowed transitions and both corrupted histories. Worker health went from 200 to 503 on exhaustion and back to 200 after cancellation.

Use the [README setup](../README.md#run-against-an-isolated-database). Set `TEST_PROFILE=studio` in the environment for the single-worker checks and workload. Unset it for the full two-worker suite.

~~~sh
python local.py -m pytest -q -k "snapshot_parity or missing_position or matching_role or locked_orders"
python local.py -m pytest -q -k "locked_orders or brief_nearest or exhausted or cancelled_exhaustion or killed_claim or rollback_and_recovery or locked_nearest or twenty_contentions or cross_radius or position_lock_expiry"
python local.py simulate.py eval --seed 42 --output eval.json
python audit.py eval.trace.json
python audit.py docs/evidence/studio-2026-12-22.trace.json
~~~

|One-worker trial, seed 42|Delivered|Client p95 / p99|Database p95|Elapsed|
|---|---:|---:|---:|---:|
|[21 December](evidence/release-workloads.json)|300/300|0.844 / 0.902 s|0.110 s|122.324 s|
|[22 December](evidence/studio-2026-12-22.json)|300/300|0.840 / 0.896 s|0.108 s|122.513 s|

Each trial scheduled 300 orders over 120 seconds with 100 moving riders and accelerated service. Client time includes polling. The database timer runs from READY to the first offer event. The new trial recorded 2,400 ping intervals with a 5.000 s median and a 2.764 s drain after the last READY acknowledgment. There was no warm-up or artificial network delay. Browser checks ran on another private cluster during the end of the trial. The small time differences do not establish a speedup.

## Earlier verification | 21 December 2026

[Studio](https://tomato-live-studio.onrender.com/) · [Public default branch](https://github.com/staticdreamio/tomato-live/tree/codex/live-studio) · [Rehearsal](walkthrough.md)

See the [release report and live scorecard](release-checks.md) for deployment 42b87f7, the tested fallback and [sanitized workload results](evidence/release-workloads.json).

The rows below track the review follow-up starting from 3fe1cad. Older entries further down are historical.

|Phase and priority|Implementation and private command|Result and remaining check|
|---|---|---|
|0 · P0 baseline|test_live.py and test_support.py, python local.py -m pytest -q -k "paraphrases or notes_and_retry or openapi_contract or no_rider_explanation or admin_pagination or bonus_session"|11 failed, 10 passed before the changes. Missing schemas, note conflicts, page data, bonus preset and six delay phrases reproduced. The new nearest-update test failed separately. The original hosted branches were main, codex/release-72c5492 and codex/live-studio.|
|1 · P0 M3/M4/G1|worker.dispatch rolls an interrupted attempt back to a savepoint and retries after 40 ms. Run python local.py -m pytest -q -k "brief_nearest or locked_nearest or cross_radius or twenty_contentions"|4 passed in 40.03 s, no remaining claims. A long lock still permits skipping a position. The two-worker suite also covers a shared city and two isolated groups in one race.|
|2 · P0 M1/M2/M6|contracts.py, api.py and verify_live.py. Run test_openapi_contract, test_notes_and_retry and test_idempotency_payment with the local launcher.|13 typed JSON operations and one SSE example. A changed note gives 409, an unknown order key gives 422. Webhook signatures still cover raw bytes. Organizer grader unavailable.|
|3 · P0 M5/M7|support.py and api.load_evidence. Run python -m pytest test_support.py -q and the phase 0 command with admin_reasons and tracking_support added.|35 support unit tests passed. 23 focused tests passed against PostgreSQL including 101 open orders and fresh evidence timestamps. The free classifier is English-only.|
|3 · P1 bonus UI|web/bonus.js, ci/browser.py. Run python local.py ci/browser.py with Playwright and Chromium installed.|Chrome observed 4.01 km, 172 s and 246 s for both rider and customer, then a 429 on request 21 and 200 for the other customer. Standard, reload, timeout and four deliveries passed.|
|4 · P0 integrity|audit.py, simulate.py, local.py. Run python local.py -m pytest -q, python local.py demo.py timeout and python local.py multiprocess_check.py.|81 tests in 92.61 s, zero remaining claims. Timeout completed in 31.18 s. Movement across processes, shared quotas, disabled evaluation and minute reset passed. All four healthy workloads completed 1,100/1,100 deliveries. Trace replay and python local.py -m docs.review_probes passed.|
|5 · P0 hosting|ops/monitor.sql, .github/workflows/studio-health.yml|Confirmed the original monitor now runs every eight hours. Studio sampling is every four hours with a separate collection job seven minutes later. The separate eight-hour Actions check passed on manual dispatch. Future availability still depends on the platforms.|
|5 · P0 release|verify_live.py, demo.py timeout and ci/browser.py against 42b87f7|All 14 operations passed. Desktop reload and mobile timeout completed. Checks verified two stops and quota isolation. The legacy services remained healthy on dbb7d46 and bcafa4d.|
|5 · P1 mobile reference|api.swagger_ui_html, web/docs.css and test_reference_assets|The reference overflowed on a 390 px viewport with the stream operation expanded. All 14 operations expanded together fit five widths from 320 to 1440 px after the fix. Four local API reference and demo checks passed.|
|6 · P1 handoff|README.md, ARCHITECTURE.md, docs/walkthrough.md and docs/release-checks.md|Public default points to codex/live-studio. Walkthrough paths, three-line draft and rollback instructions are ready. Personal rehearsal and entry submission remain with the participant.|

## Earlier studio release | 21 December 2026

[Open the demo](https://tomato-live-studio.onrender.com/) | [Local measurements](evidence/studio.json) | [First studio build on GitHub Actions](https://github.com/staticdreamio/tomato-live/actions/runs/50809837989)

See the [release report and scorecard](studio-release.md) for final HTTPS checks and reproduction steps. This section supersedes the earlier release decision below. The release branch is codex/live-studio. Main and the prior release branch remain on their previous deployments. The application role uses an isolated schema on persistent PostgreSQL. No contest entry was submitted.

|Phase|Change and reproduction|Observed result|
|---|---|---|
|0 P0 contract|verify_live.py on the studio HTTPS origin, revision 483fabc|14/14 operations, six web assets, admin access, duplicate payment rejection and an updated SSE frame. The independent organizer fixture remains unavailable.|
|1 P0 dispatch|worker.py, 004.sql and 005.sql. python local.py -m pytest -q with test_cancelled_exhaustion, test_backoff_ceiling and test_concurrent_demo_groups_and_cli|An exhausted READY job produced 503. Cancellation restored 200. A new location woke a capped retry within the four-second test bound. Two browser groups and one isolated CLI group can overlap. Default evaluation batches still share a city.|
|2 P0 API|api.py and python local.py -m docs.review_probes|224 rejected role or transition combinations. Boolean latitude returned 422. Both changed idempotency payloads returned 409. Owners of ordinary or isolated evaluation orders cannot use browser signing.|
|3 P0 tracking and support|support.py, api.route, test_support.py and the same probes|Four delay phrasings returned the same reason, the tracking control did not. Separate jobs received stops 1 and 2. The free local classifier runs in the deployment. Hosted selection is disabled by choice.|
|4 P0 audit and load|audit.py, simulate.py, scenarios.py and the [measurements](evidence/studio.json). Run the README commands sequentially.|Missing lifecycle events and an inconsistent release were rejected. The hotspot's sixth offer arrived at 0.904 s. A worker restart, a late 409, three reconnects, stale recovery and delivery passed. 100-reader p95 after acknowledgment was 110 ms on one movement.|
|5 P0 deployment|python local.py recovery and python local.py multiprocess_check.py. GitHub Actions runs Compose with two workers and ci/browser.py.|Upgrade, migration rerun, outage and recovery passed locally. GitHub Chromium completed desktop and mobile flows, then confirmed two deliveries after container replacement. Five migrations applied in the studio schema. ops/monitor.sql recorded HTTP 200 with a healthy worker.|
|6 P1 walkthrough|web/, demo.py timeout and the [presenter guide](walkthrough.md)|A manual browser order on Render retained payment on reload, continued to delivery and showed all eight events. The separate live timeout check finished in 35.08 s. One expiry, one late 409, B assigned, ETA changed from 973 to 216 seconds and zero remaining stops.|

### Timing and scope

The local suite passed 57 tests in 90.93 s. The simulator polls independently of delivery work. Two pre-limit runs under variable local load missed the 2.5 s p95 and 4 s p99 client targets, with p95 of 10.066 s and 4.264 s. A first bounded run encountered a disconnected GET. The final simulator caps concurrency at 24, retires idle connections after three seconds and retries one disconnected read. The client clock includes queueing. It reports loop lag, READY request time, polling intervals and cumulative API pool wait. CI emits a warning if the latency targets are missed.

|Orders|Delivered|Client p95 / p99 s|Server p95 s|Read retries|Targets met|
|---|---|---|---|---|---|
|default 200|200|0.856 / 0.905|0.092|0|True|
|eval 300|300|0.857 / 0.912|0.098|0|True|
|default 200|200|0.817 / 0.883|0.100|0|True|

These samples include no public stress traffic. Short runs do not establish a throughput ceiling. Render can sleep. The independent four-hour monitor samples health through January and does not send external alerts. Long-term uptime, provider-based support, organizer scoring and an actual human rehearsal remain unverified.

---

# Historical candidate tracker · 21 Dec 2026

Windows, Python 3.13.2 in .venv, PostgreSQL 17.6 with contrib, two worker processes and one API. Parent dbb7d46. Repository visibility checked public. First local commit 830585f at 16:26 IST. History and old ZIP filename checks found no .env, private brief or log matches. Archive contents and unlock time are uncertified. Do not submit the old archive.

[Rules](https://acciojob.com/aiopen/rules) give 26 Dec 23:59 IST and availability through 31 Jan. [Event](https://acciojob.com/aiopen) lists 21–27 Dec. Target 26 Dec 18:00 IST, about 120 hours from initial inspection. Weights, bonus interpretation, model, PostGIS, example signature, 600 characters and dashboard details remain provisional without authenticated fixtures. Preview image specifies PG15. No Docker or native PostGIS here.

|Phase and priority|Implementation and check|Observed evidence and risk|
|---|---|---|
|0 P0 contract|verify_live.EXPECTED and test_live.test_demo via python local.py -m pytest -qs -k demo|14/14 locally including health in red.log. Independent documented checklist, no official fixture. Original suite 19 passed in 38.35s under .pg-baseline. Initial sandbox DNS and loopback failures resolved using isolated venv and authorized loopback.|
|1 P0 dispatch|worker.dispatch, api.accept, test_cross_radius, test_position_lock_expiry, test_twenty_contentions|[Red](evidence/red.txt) A repeated at 32.27s. [Green](evidence/green.txt) B at 30.49s. After waiting past freshness acceptance returned 200 before fix, now 409. 20 contests passed. SKIP LOCKED can bypass nearest.|
|2 P0 API|test_protected_matrix, test_independent_webhook, test_actor_limits|matrix.log 4 passed with contention and lock tests. green.log 3 passed after rejecting extra actor fields and boolean counts. Signed fixture built independently, organizer bytes unavailable.|
|3 P0 tracking and support|api.read_snapshot, consistent, listen, 003.sql, support.answer, test_frame_lifecycle, test_route_boundaries and test_partial_selection|bounds.log 9 passed. Seven provider-selection regressions failed before the fix, 16 support cases passed after. Provider and proxy unverified.|
|4 P0 safety and workload|audit.replay, simulate.main, scenarios.run, plans.py|See [plans](evidence/plans.txt) and workload results below. Passes on loopback only.|
|5 P0 recovery and demo|local.py recovery, multiprocess_check.py, demo.py timeout, integration.yml|Native recovery and shared limits passed. [HTTP transcript](evidence/demo.txt). Read-only preview GET health, docs and openapi.json returned 200 with worker true. Docker, CI, staging and alert delivery unverified.|
|6 P1 handoff|[Walkthrough](walkthrough.md), README, ARCHITECTURE|Scripts prepared. Human rehearsal, dashboard and submission pending.|

## Loopback workload comparison

|Preset|Delivered|Elapsed s|Observed p50 / p95 / p99 s|Server p95 s|Drain s|Ping median s|
|---|---|---|---|---|---|---|
|[before default](evidence/before-default.txt)|200|42.66|0.614 / 1.388 / 2.032|n/a|n/a|n/a|
|[default1](evidence/default1.json)|200|42.70|0.587 / 1.860 / 2.121|0.094|2.806|5.770|
|[default2](evidence/default2.json)|200|43.28|0.570 / 1.712 / 2.032|0.097|3.438|5.774|
|[default3](evidence/default3.json)|200|43.65|0.622 / 1.714 / 2.072|0.095|3.819|5.759|
|[before eval](evidence/before-eval.txt)|300|123.40|0.568 / 1.974 / 2.081|n/a|n/a|n/a|
|[eval1](evidence/eval1.json)|300|122.82|0.536 / 1.645 / 2.028|0.094|3.143|5.770|
|[eval2](evidence/eval2.json)|300|122.43|0.548 / 1.891 / 2.077|0.099|2.776|5.775|
|[eval3](evidence/eval3.json)|300|122.23|0.540 / 1.805 / 2.114|0.096|2.580|5.769|

Run the commands in [README](../README.md) with seed 42 and a distinct output name each time. No warm-up exclusion. Actors are provisioned before timing. Each run uses a fresh database, 100 riders, capacity two, 0.8 s local polling and 0.6 s per service transition. Default schedules over 40 s and eval over 120 s. The base field identifies the parent revision of the working tree. These are development measurements. Some isolated checks shared the same machine at the same time. Baseline used one shared random stream, candidate uses one per rider. Timing and exact rider paths can vary.

Median / worst p95 across three runs was 1.714 / 1.860 s for default and 1.805 / 1.891 s for eval. All completed with peak two and no residual claims. Default regressed from 1.388 s. Server p95 stayed below 0.100 s in the candidate. Client observations include polling pauses during service, so the baseline without server timing cannot isolate a cause. No general speedup claim. [Independent movement](evidence/cadence.json) improved median ping interval to 5.000 s with 300 deliveries and 1.954 s observed p95. Compare against eval1–3. The default preserves the original polling loop.

Client latency starts before READY and stops at first offer observation. Server latency uses the first offered event timestamp minus READY, recorded within committed transactions, without measuring commit completion. Drain above is elapsed minus the last READY request start. Reassignment uses next offer creation minus prior deadline. Percentiles use sorted floor((n-1)p). Each healthy report has a matching .trace.json file. Run python audit.py docs/evidence/eval3.trace.json. The verifier compares historical events, slots, row states and expected winners. The synthetic corruption test rejects overlapping claims and empty expected workloads. Infrastructure drills without expected orders can have an empty database.

|Dedicated run|Observation|Limit|
|---|---|---|
|[Fault](evidence/fault.json)|One timed-out offer, late 409, one owned worker restart, three reconnects, stale then fresh, one delivery. Reassignment 0.104 s.|One controlled journey. Separate crash test covers uncommitted claims.|
|[Hotspot](evidence/hotspot.json)|Six orders shared a single slot. Last observed at 20.57 s. Distant control completed in 0.16 s.|Backoff creates tail delay. One control.|
|[Fanout](evidence/fanout.json)|1/25/100 readers with p95 after acknowledgment of 0.002/0.027/0.084 s. Another order dispatched during each wave.|One movement per group. Monotonic client clock includes scheduling, and a frame could arrive before the HTTP acknowledgment. No public stress.|
|[SQL](evidence/plans.txt)|Job, pressure, free supply and nearest took 0.061, 0.600, 0.927 and 2.035 ms respectively. GiST geo used.|Single synthetic all-local sample. No planner guarantee.|

## Historical scorecard

Local checks below use python local.py -m pytest -qs unless a script is named. See [suite extract](evidence/checks.txt). Live refers only to the pre-existing preview. No candidate deployment, remote writes, provider spending, CI run or submission occurred. Weights are planning assumptions.

|Area|Local result and check|Live evidence and residual risk|
|---|---|---|
|M1 10|Pass test_demo, test_protected_matrix, test_actor_limits|Docs and schema 200. Organizer fixture missing.|
|M2 15|Pass test_idempotency_payment, test_twenty_contentions|Remote transitions untested. No refund workflow.|
|M3 10|Pass test_locked_nearest, test_coordinate_validation, test_position_lock_expiry|Remote untested. earthdistance retained pending PostGIS clarification.|
|M4 20|Pass test_cross_radius, test_killed_claim, test_backoff_ceiling|Remote untested. Lock contention can skip nearest.|
|M5 15|Pass test_frame_lifecycle, test_tracking_support and fanout|Proxy buffering and stalled mobile reader unverified.|
|M6 10|Pass test_independent_webhook, test_payment_and_rate_boundaries|No official raw fixture or candidate HTTPS payment.|
|M7 10|Partial test_partial_selection, test_tools, test_admin_reasons|Blocked hosted path. Project provider disabled. Confirm endpoint, approved quota and model before sending questions.|
|Engineering 10|Partial recovery, multiprocess_check.py and Ruff|Health 200 only. CI, Docker PG15, persistent host and alerting open.|
|G1|Local pass test_twenty_contentions, test_parallel_capacity_and_batch, test_history_rejects_corruption|Remote untested. Repeated races cover a subset of interleavings.|
|G2|Local pass six reports and trace replays above|No public load. Accelerated service only.|
|Batching|Pass test_route_boundaries and test_parallel_capacity_and_batch|Remote untested. Two-stop recommendation only.|
|Surge|Pass test_cross_radius and test_surge_and_stale|Remote untested. Fallback cap policy provisional.|
|Rate limiting|Pass multiprocess_check.py, test_tracking_support|Remote untested. Shared SQL required across processes.|

## Historical release decision

Hold the existing deployment. Inspect provider and hosting settings privately. Verify the active workflow, Compose with two workers, upgrade and persisted restart on staging. Check a clean mobile browser, cold start, buffering, support mode and alerts. On a dedicated HTTPS origin with matching BASE_URL, ADMIN_TOKEN and WEBHOOK_SECRET use python verify_live.py followed by python demo.py timeout. A random demo longitude reduces collisions but cannot guarantee isolation on a shared instance. Keep a named monitoring owner through January. Rehearsal and dashboard confirmation remain human tasks. The three-line draft is 250 characters including two LF separators.

## File map and outstanding checks

- Phase 0 and 1. local.py isolates ports and services. verify_live.py pins the route checklist. worker.py and 003.sql protect wave selection and capacity. test_live.py covers contention, rollback and time boundaries.
- Phase 2 and 3. api.py checks lock-time freshness, errors, consistent reads, SSE and metrics. support.py and test_support.py cover constrained model choices and fallback. multiprocess_check.py exercises two APIs.
- Phase 4. simulate.py, scenarios.py, plans.py and audit.py produce the evidence above. Full logs remain private. Only synthetic trace fields are exported.
- Phase 5 and 6. demo.py, the active integration workflow, README, architecture and walkthrough cover the release path. serve.py has formatting only.

Fresh copy without .env, using the pinned venv, passed 49 tests in 122.43 s including 14/14 operations. History ended with zero live claims. Ruff check passed. The existing preview rendered the Swagger operation list at 390 × 844 and opened an empty bearer dialog. No credential was entered.

Further checks still open include exhaustive transition permutations, exact spherical radius ties, all race permutations repeated 20 times, forced notification listener loss, sustained slow-reader memory, hosted intent accuracy, per-operation error histograms and pool peaks. The demo executes in about 31 seconds locally. Use the remaining time for narration. The fault and fanout samples do not establish long-run reliability.
Implementation commit 6f6b7c2 matches the Python and SQL files in the successful fresh-copy test. Workload reports were captured during development on parent dbb7d46 before committing.
