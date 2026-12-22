"""Run the two browser journeys against the private Compose stack in CI."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if not __debug__:
    raise RuntimeError("Browser verification requires assertions. Remove -O.")

BASE = os.getenv("DEMO_ORIGIN", "http://127.0.0.1:" + os.getenv("TEST_PORT", "8765"))
assert BASE in (
    "https://tomato-live-studio.onrender.com",
    "http://127.0.0.1:" + os.getenv("TEST_PORT", "8765"),
)
SHOTS = Path(os.getenv("SCREENSHOTS", "screenshots"))


def run(browser, name, width, height, scenario):
    page = browser.new_page(viewport=dict(width=width, height=height))
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(BASE + "/", timeout=120000)
    expect(page.locator("#connection")).to_have_text("System online", timeout=95000)
    page.locator("#scenario").select_option(scenario)
    page.screenshot(path=SHOTS / f"{name}.png", full_page=True)
    if scenario == "standard":
        page.locator("#more").click()
        expect(page.locator("#total")).to_have_text("₹698")
        page.locator("#step").click()
        expect(page.locator("#status")).to_have_text("Placed", timeout=20000)
    page.locator("#run").click()
    expect(page.locator("#status")).to_have_text("Offered", timeout=20000)
    if scenario == "timeout":
        expect(page.locator("#expiry")).to_contain_text("409", timeout=45000)
    expect(page.locator("#status")).to_have_text("Assigned", timeout=10000)
    expect(page.locator("#stream")).to_have_text("Live tracking")
    expect(page.locator("#messages .reply").first).to_be_visible()
    page.screenshot(path=SHOTS / f"{name}-assigned.png", full_page=True)
    page.locator("#messages .evidence summary").first.click()
    expect(page.locator("#messages .evidence[open] small").first).to_contain_text(
        "get_order"
    )
    if scenario == "standard":
        page.screenshot(path=SHOTS / "support-evidence.png", full_page=True)
        page.reload()
        expect(page.locator("#stream")).to_have_text("Live tracking", timeout=10000)
        expect(page.locator("#total")).to_have_text("₹698")
        if page.locator("#run").is_enabled() and page.locator(
            "#run"
        ).inner_text().strip().lower().startswith(("resume", "run", "continue")):
            page.locator("#run").click()
    expect(page.locator("#status")).to_have_text("In transit", timeout=20000)
    expect(page.locator("#status")).to_have_text("Delivered", timeout=20000)
    if scenario == "timeout":
        page.get_by_role("button", name="Why is it delayed?").click()
        reply = page.locator("#messages .reply").last
        expect(reply).to_contain_text("An earlier rider offer expired.", timeout=15000)
        expect(reply).to_contain_text("delivered")
        expect(reply).to_contain_text("no confirmed cause of delay")
        page.locator("#messages .evidence summary").last.click()
        expect(page.locator("#messages .evidence[open]").last).to_contain_text(
            "get_delay, get_timeline"
        )
        page.screenshot(path=SHOTS / "timeout-evidence.png", full_page=True)
    page.locator("nav [data-view=activity]").click()
    events = page.locator("#events")
    expect(events).to_contain_text("Delivered")
    expect(events).to_contain_text("Mock payment confirmed")
    if scenario == "timeout":
        expect(events).to_contain_text("Offer expired")
        expect(events).to_contain_text("Rider B")
    expect(page.locator("#error")).to_be_hidden()
    page.locator("nav [data-view=checks]").click()
    expect(page.locator("#run-checks")).to_be_visible()
    if name == "desktop":
        page.locator("#run-checks").click()
        for item in ("surge", "batch"):
            expect(page.locator(f"#{item}-result")).to_have_attribute(
                "data-result", "pass", timeout=70000
            )
        page.locator("#check-limit").click()
        expect(page.locator("#limit-result")).to_have_attribute(
            "data-result", "pass", timeout=90000
        )
        print(
            "Verified",
            *[
                page.locator("#" + id).inner_text()
                for id in ("rider-distance", "route-a", "route-b", "limit-status")
            ],
        )
        for w, h, label in ((375, 812, "mobile"), (768, 1024, "tablet")):
            page.set_viewport_size(dict(width=w, height=h))
            page.screenshot(path=SHOTS / f"{label}-results.png", full_page=True)
            assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
        page.set_viewport_size(dict(width=width, height=height))
    page.screenshot(path=SHOTS / f"{name}-checks.png", full_page=True)
    assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
    page.locator("nav [data-view=demo]").click()
    expect(page.locator("#status")).to_have_text("Delivered")
    assert not errors, errors
    print(name, scenario, "delivered")
    page.close()


SHOTS.mkdir(exist_ok=True, parents=True)
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
    run(browser, "desktop", 1440, 960, "standard")
    run(browser, "mobile", 390, 844, "timeout")
    browser.close()
