# Rehearsal guide

## Demonstrate the handoff from a fresh clone

Start the [public CLI demo](../README.md#verify-a-live-handoff) early enough to let the real offer expire. The browser and CLI create separate orders. Finish one story before switching views.

1. Point out the identical checkout retry. The server signs a single mock payment for this session. The separate operator test checks webhook replay.
2. During A's countdown, explain why a pending offer consumes a rider slot. The database checks its deadline after taking the locks. An early request can still lose if it waits too long for a lock.
3. Compare the late 409 with B's assignment. Before B accepts, support identifies the expired offer. Once B is assigned, the old expiry stays in the timeline but no longer explains a current delay.
4. Show the change in ETA, agreement between the stream and the order snapshot, then the empty route after delivery. The closing number measures the time from A's deadline to B's recorded offer. It excludes A's original 30 seconds and B's acceptance time.

This is one end-to-end example. Use the [concurrency tests](../test_live.py) and trace audits for claims about many simultaneous orders.

## Start with the three engineering decisions

1. **One winner per order**. Point to the pending and active partial unique indexes in 001.sql and the numbered slots in worker._attempt. Show the two different deliveries sharing one rider in **Checks**. A reservation consumes capacity before acceptance. A second order can use another slot.
2. **The late rider**. Use Rider timeout to show the real 409. Walk through api.accept with the order, position and offer locks. A request that enters at 29.9 seconds and obtains its lock after the deadline loses. Show the later assignment and the old expiry in Activity.
3. **Location writes at scale**. One hundred riders sending a ping every five seconds produce 20 writes/s on average. At 1,000 riders that becomes 200/s. Keep the latest position per rider, index it, avoid synchronous dispatch in the handler and wake subscribed readers. At 1,000 idle streams, half-second reconciliation alone could cause 2,000 reads/s. Measure pool waits and query time before changing that interval.

For a concrete regression, test_brief_nearest_update held a position write while dispatch selected the farther rider. The first attempt now uses NOWAIT. On contention a savepoint rolls back the attempt, waits 40 ms and retries the full search once. A long lock still permits progress through SKIP LOCKED. The short and long lock tests both passed.

## Browser walkthrough

**Explain the handoff in Activity.** Open the order events after the second rider accepts. Read out the first offer time, the expired reservation and the second search radius. The summary uses this order’s committed events. The HTTP 409 appears only after the browser receives the rejection. A released slot and an observed rejection are separate facts.

**One reproducible failure.** Drop a rider lookup and hold back the support response in [the local recovery check](../ci/resilience.py). Before the change a failed read stopped automatic progression and a slow reply held up the next offer. Now the browser reads the rider results independently and lets the next rider accept while support loads. Explain why automatically resending an interrupted payment would be risky and how the paid order snapshot resolves an uncertain response.

Open [Tomato Live](https://tomato-live-studio.onrender.com/). Allow time for the free instance to wake. Select **Rider timeout** and **Run live demo**. Follow the order total and signed mock payment. While the first rider considers the offer, open **Activity** to show when the restaurant marked it ready. Switch back to **Live demo**. Let the full 30 seconds elapse. Point out the rejected late acceptance and the second rider. Ask why the order was delayed. Follow the remaining distance and ETA to pickup and delivery. Open **Activity** again to show the single assignment.

For a shorter run choose **Standard**. To narrate every step yourself, start with **Place order**. Reloading restores the order paused. Resume with the top button. This is a synthetic delivery. Only the map and participants are simulated along with the mock payment. The worker, clock, order history, stream and support lookups run on the deployed service.

The longer practice sessions below remain for the presenter. Use the [evidence](coverage.md) with a timer. Keep credentials and local logs off screen.

### Extra minute for a tracking interruption

On the candidate, select **Pause rider updates** immediately after Rider B is assigned. Reload once to show the tracking stream reconnecting while location updates remain paused. Use the wait to explain how the offer deadline works. Once the ETA disappears, ask **Why is it delayed?**. Point out the latest rider update and the earlier offer expiry. Resume rider updates, ask again, then resume the demo and finish delivery. Compare with the [seven private observations](evidence/fault/timeout.json).

The [lock test](../test_live.py) uses a shortened deadline. It confirms in PostgreSQL that the acceptance is already waiting on the offer lock before the cutoff, then releases the lock after it. The first rider gets 409 and the second wins. The separate [fault trace](evidence/fault/timeout.trace.json) records an actual 30-second timeout. Keep the two examples distinct.

## Normal run · 15 minutes

|Clock|Action and explanation|
|---|---|
|0–2|Start the Rider timeout scenario. Explain one customer outcome, repeat creation, payment replay and a real deadline. Use the remaining seconds to show exclusive_slot.|
|2–4|Open api.create, pay and status. Explain minor units, retry conflicts, receipt uniqueness and atomic READY.|
|4–8|Sketch worker.CLAIM, dispatch and api.accept. Explain how attempted riders affect free supply. Use the two traces below.|
|8–10|Open api.read_snapshot and track. Compute a 500 m pickup plus 1 km drop as 360 seconds. Show seen and delivery zero.|
|10–12|Show api.evidence and support.answer. Explain a past expiry, unknown cause and local fallback.|
|12–14|Use audit.replay and the workload table. Explain 200 slots, service acceleration and client polling.|
|14–15|State exactly what is live, what was measured locally and what you would improve.|

## Interrupted run · 20 minutes

Use the same sequence. At minute 3 pause for a one-minute question about retrying different bytes. At minute 7 spend two minutes drawing a request blocked across the deadline. At minute 13 disconnect tracking and explain one minute of reconnect behavior. At minute 17 defend the fanout number for one minute. Resume the next step after each interruption and finish with the release decision.

## Debugging story

**A rider returns while other orders keep arriving.** The worker used to read availability signals only when it ran out of due jobs. In the [private dispatch test](coverage.md#dispatch-under-load--23-december-2026), a returning rider waited 5.09 seconds for an offer with one worker. The worker now checks a timer between jobs and processes a small batch after committing the current job. The same case took 0.66 seconds. The trade-off is an extra transaction during sustained demand. A signal can bring a future retry forward. Only the usual locked search can reserve a slot.

Run python local.py -m pytest -qs -k cross_radius. In the [failing trace](evidence/red.txt), rider A at 1 km timed out at 30.17 s. The free-slot query counted A again. The wave excluded A and the 3 km search missed B at 4 km. The worker reset the wave and picked A at 32.27 s. Supply now excludes attempted riders and the worker exhausts a bounded 6 km search before starting another wave. That costs a possible second lookup. The [passing trace](evidence/green.txt) shows B at 30.49 s in wave zero. The test also checks A’s 409, B’s safe retry and final release.

## Questions to practice

|Question|Short answer|Follow-up to defend|
|---|---|---|
|Why does READY survive a crash?|The status and durable job commit together.|api.status inserts the job before the order update. test_killed_claim demonstrates rollback before commit.|
|How can two workers avoid double assignment and overbooking?|Draw the order lock, a pending reservation and the conditional acceptance.|In 001.sql, exclusive_order allows one pending or active offer per order. exclusive_slot does the same per numbered rider slot. The foreign key requires that slot to exist. unique_winner covers active and completed offers for the same order. A retry of the winning acceptance uses the existing reservation.|
|What if acceptance starts at 29.9 s?|The locked update must still beat the deadline.|api.accept locks the position and offer before checking freshness and database wall time. Equality loses.|
|Can a busy order block the whole queue?|The worker skips a locked order as well as a locked job.|In test_locked_orders_do_not_block_other_expiries, the first two orders stay locked while a third gets another rider. Both skipped jobs remain due. This favors progress over strict queue order.|
|What if the position record disappears after pickup?|Keep the assignment and suppress the ETA.|The route retains the stop, support explains stale tracking and the next rider ping restores the position. test_missing_position_recovers_on_ping exercises this on a private database.|
|Can a closer rider be skipped?|Yes, when locked.|test_brief_nearest_update covers the bounded retry. test_locked_nearest shows the eventual SKIP LOCKED fallback. This improves progress at the cost of strict distance order under contention.|
|What happens on silence or return?|At 60 s a position is ineligible. A ping restores eligibility.|A pending offer can still occupy a slot until expiry. The retry timer caps at 30 s. test_backoff_ceiling verifies that fresh supply can wake a waiting job within four seconds.|
|How can 300 orders fit?|Delivery releases each slot.|100 riders times two slots limits simultaneous reservations. The accelerated workload recycles them over 120 s.|
|What does signing prove?|A holder of the shared secret signed the exact bytes.|Time tolerance narrows replay. The receipt’s event and order uniqueness enforce one credit.|
|How is customer isolation enforced?|Identity is bound before streaming or tool selection.|Only distances from sibling destinations affect public ETA. The route is restricted to its rider.|
|What can the model decide?|It requests allowlisted reads.|Arguments must be empty. The code adds required tools, formats validated facts and keeps unverified causes unknown.|
|What fails at ten times the streams?|I would measure pool queues first.|100 readers saw 122 ms p95 from send on one local movement. At 1,000 idle readers reconciliation could require 2,000 reads/s. That extrapolation is untested.|
|How do you recover?|Check heartbeat, database and failed_jobs.|Use the architecture runbook. Restore the prior compatible image or requeue only a diagnosed exhausted job.|
|Which results are public?|Both browser scenarios, signed HTTP flows, SSE updates and persistence across a redeploy passed on Render.|The stress workloads and forced failures ran on private databases. The deployed support classifier is local. Official scoring and long-term uptime are unverified.|

## Before submission

Verify dashboard deadline, link requirements, allowed tools, walkthrough timing and character count. Check the final public SHA and history, secrets scan, docs on mobile, HTTPS through the proxy, monitoring owner, the free classifier setting and a fresh simulated payment. Confirm camera, microphone, lighting, connectivity, one screen, quiet room and available time before starting the single attempt. Keep a receipt. Do not submit from this script.

## Three-line draft

I built Tomato Live so customers can track a meal when the nearest rider misses an offer.
I used PostgreSQL slot reservations and verified 300 local deliveries with no overlapping claims.
I would next test road-based ETAs against actual travel times.
