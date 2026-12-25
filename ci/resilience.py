"""Exercise the actual demo with controlled browser failures on loopback only."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if not __debug__:
    raise RuntimeError("Recovery checks require assertions")
if os.getenv("DEMO_ORIGIN"):
    raise RuntimeError("Do not inject faults against a public service")

url = f"http://127.0.0.1:{int(os.getenv('TEST_PORT', '8765'))}"
shots = Path(os.getenv("SCREENSHOTS", "screenshots"))
shots.mkdir(parents=True, exist_ok=True)


def mobile(page):
    # Never forward a second payment or an extra acceptance to make a test pass.
    errors, accepts, support, payments = [], [], [], []
    page.on("pageerror", lambda error: errors.append(type(error).__name__))
    page.on(
        "response",
        lambda r: accepts.append(r.status) if r.url.endswith("/accept") else None,
    )
    page.on("request", lambda r: payments.append(1) if r.url.endswith("/pay") else None)
    page.goto(url)
    expect(page.locator("#connection")).to_have_text("System online")
    page.locator("#scenario").select_option("timeout")
    page.locator("#run").click()
    expect(page.locator("#status")).to_have_text("Offered", timeout=20000)
    with page.expect_event(
        "requestfailed", predicate=lambda r: r.url.endswith("/offers")
    ):
        page.route("**/offers", lambda route: route.abort("connectionreset"), times=1)
    # Keep support waiting until the real late rejection is visible.
    page.route("**/api/support/ask", lambda route: support.append(route), times=1)
    # SSE can display the committed assignment before the browser receives
    # the HTTP response. Observe both signals in either order.
    with page.expect_response(
        lambda r: r.url.endswith("/accept") and r.status == 200, timeout=55000
    ):
        expect(page.locator("#expiry")).to_contain_text("409", timeout=45000)
        expect(page.locator("#status")).to_have_text("Assigned", timeout=8000)
    assert len(support) == 1 and accepts == [409, 200], (len(support), accepts)
    support[0].continue_()
    expect(page.locator("#messages .reply").last).to_contain_text(
        "Rider B", timeout=12000
    )
    expect(page.locator("#error")).to_be_hidden()
    expect(page.locator("#status")).to_have_text("Delivered", timeout=30000)
    assert payments == [1] and accepts == [409, 200] and not errors
    page.locator("nav [data-view=activity]").click()
    expect(page.locator("#events")).to_contain_text("Delivered")
    expect(page.locator("#events")).to_contain_text("Offer expired")
    expect(page.locator("#dispatch-summary")).to_contain_text("Rider B")
    expect(page.locator("#dispatch-summary")).to_contain_text("Rider A")
    assert page.evaluate("document.body.scrollWidth <= window.innerWidth")
    page.screenshot(path=shots / "recovered-dispatch.png", full_page=True)
    print(
        "Single payment, interrupted offer poll, 409 visible during slow support, B assigned and delivered",
        flush=True,
    )


def startup(page):
    calls = []

    def cold(route):
        calls.append(1)
        if len(calls) == 1:
            route.fulfill(status=503, content_type="text/html", body="Waking up")
        else:
            route.continue_()

    page.route("**/health", cold)
    page.goto(url)
    expect(page.locator("#connection")).to_have_text("System online", timeout=10000)
    assert len(calls) == 2
    print("Recovered startup after one 503", flush=True)
    payments = []

    def lose_receipt(route):
        payments.append(route.fetch().status)
        route.abort("connectionreset")

    page.route("**/pay", lose_receipt)
    # Simulate a suspended reader by hiding A's offers. The UI must use
    # authenticated event history when the first offer it sees belongs to B.
    hidden_reads = []

    def missed_window(route):
        if route.request.url.endswith(f"/riders/{first_rider}/offers"):
            hidden_reads.append(1)
            route.fulfill(json={"offers": []})
        else:
            route.continue_()

    page.route("**/offers", missed_window)
    page.locator("#scenario").select_option("timeout")
    with page.expect_response("**/demo/session") as response:
        page.locator("#run").click()
    first_rider = response.value.json()["riders"][0]["id"]
    expect(page.locator("#status")).to_have_text("Paid", timeout=15000)
    expect(page.locator("#run")).to_contain_text("Resume demo")
    expect(page.locator("#error")).to_be_visible()
    page.context.set_offline(True)
    expect(page.locator("#connection")).to_have_text("Offline")
    expect(page.locator("#run")).to_be_disabled()
    page.context.set_offline(False)
    expect(page.locator("#connection")).to_have_text("System online")
    expect(page.locator("#status")).to_have_text("Paid")
    page.locator("#run").click()
    expect(page.locator("#expiry")).to_contain_text("409", timeout=48000)
    expect(page.locator("#status")).to_have_text("Assigned", timeout=8000)
    expect(page.locator("#progress-text")).to_contain_text("Rider B")
    expect(page.locator("#status")).to_have_text("Delivered", timeout=35000)
    assert hidden_reads
    assert payments == [200]
    print(
        "Recovered a lost payment response, network outage and unseen A offer with one payment",
        flush=True,
    )


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
    page = browser.new_page(viewport={"width": 375, "height": 812})
    mobile(page)
    page.close()
    startup(browser.new_page())
    browser.close()
