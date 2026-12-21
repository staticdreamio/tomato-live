# Twenty-minute rehearsal

|Minutes|Show|Explain in your own words|
|---|---|---|
|0–2|/docs and demo.py|Why a ready meal must result in exactly one rider, and why checkout retries are common.|
|2–5|api.create, pay and status|Why two equal creation keys return the same order. Why a valid signature alone cannot authorize a second credit.|
|5–10|001.sql, worker.dispatch, api.accept|Sketch one order, two workers and the last slot. Point to the two partial unique indexes. Explain why the HTTP thread never searches for a rider.|
|10–12|test_expiry and test_offline_then_recovery|At 30 seconds a pending row can still exist. Its conditional update fails. At 60 seconds the position becomes ineligible.|
|12–15|api.snapshot, track and route|Compute a sample ETA. Explain the stale flag, the 400 m detour limit and the cost of polling many streams.|
|15–17|support.py and test_support.py|Show how a question selects authorized tools. Demonstrate an unknown reason and an attempted instruction to invent delivery.|
|17–20|audit.py, simulator output and limitations|Explain why 300 orders can pass through 200 slots. Distinguish client poll latency from server dispatch time. Identify one scaling improvement.|

## Debugging example

An integration test asked about an assigned order. Evidence classification read the internal rider field from a public snapshot whose property is rider_id. The handler returned 500. The fix uses the public field name. The tracking test now exercises both support questions on the same assigned order. Reproduce with `python local.py -m pytest -q -k tracking_support`.

## Three-line submission draft

I built Tomato Live to dispatch ready orders, track riders and answer delivery questions from real order records.
FastAPI and PostgreSQL reserve rider slots atomically. A local 300-order simulation completed with no overlapping slot claims.
Next I would replace straight-line estimates with road travel times and benchmark tracking at higher subscriber counts.

## Last checks

Verify a fresh public repository created inside the allowed window, genuine incremental history, required README sections, architecture diagram and no credentials in history. Test the public origin from a clean browser and repeat the signed payment demo. Confirm the exact live link before submission. The dashboard locks links after submission.
