"""Readiness recovery on a private server. Never writes an order."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

if os.getenv("DEMO_ORIGIN") or not __debug__:
    raise RuntimeError("Use an isolated test server with assertions enabled.")

url = f"http://127.0.0.1:{int(os.getenv('TEST_PORT', '8765'))}"
shots = Path(os.getenv("SCREENSHOTS", "screenshots"))
shots.mkdir(parents=True, exist_ok=True)


def run(browser, case):
    page = browser.new_page(viewport={"width": 360, "height": 800})
    writes, failures, attempts, stalled = [], [], [], []
    page.on("pageerror", lambda e: failures.append(str(e)))
    page.on("request", lambda r: writes.append(r.method) if r.method != "GET" else None)
    if case == "legacy":
        page.add_init_script(
            "Object.defineProperty(AbortSignal, 'timeout', {value: undefined})"
        )

    def probe(route):
        attempts.append(route.request.method)
        if len(attempts) == 1:
            if case == "html":
                return route.fulfill(
                    status=200, content_type="text/html", body="Starting..."
                )
            if case == "worker":
                return route.fulfill(json={"worker": True, "failed_jobs": 1})
            if case in ("stall", "manual"):
                stalled.append(route)
                return
            if case == "limited":
                return route.fulfill(
                    status=429, headers={"Retry-After": "3"}, body="Please wait"
                )
            if case == "offline":
                return route.abort("connectionreset")
        if case == "sequence" and len(attempts) <= 3:
            return route.fulfill(
                status=503, json={"error": {"message": "Worker unhealthy"}}
            )
        return route.continue_()

    page.route("**/health", probe)
    page.goto(url)
    button = page.locator("#run")
    if case == "limited":
        expect(page.locator("#recovery")).to_contain_text("limiting requests")
        expect(page.locator("#retry-health")).to_be_hidden()
        expect(button).to_be_disabled()
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(page.locator("#connection")).to_have_text("Not ready")
        assert len(attempts) == 1
    if case in ("manual", "worker"):
        retry = page.get_by_role("button", name="Retry now")
        expect(retry).to_be_visible(timeout=6000)
        expect(button).to_be_disabled()
        expect(page.locator("#step")).to_be_disabled()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        if case == "worker":
            expect(page.locator("#recovery")).to_contain_text("worker")
            page.screenshot(path=shots / "worker-check.png")
        retry.click()
    expect(page.locator("#connection")).to_have_text(
        "System online", timeout=21000 if case in ("sequence", "stall") else 7000
    )
    expect(button).to_be_enabled()
    for route in stalled:
        route.fulfill(status=503, body="late error")
    expect(page.locator("#connection")).to_have_text("System online")
    expect(page.locator("#recovery")).to_be_hidden()
    assert attempts == ["GET"] * ({"legacy": 1, "sequence": 4}.get(case, 2)), attempts
    assert not writes and not failures
    print(case, "healthy", len(attempts), "health reads, zero writes", flush=True)
    page.close()


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
    for case in (
        "html",
        "legacy",
        "offline",
        "worker",
        "manual",
        "limited",
        "stall",
        "sequence",
    ):
        run(browser, case)
    browser.close()
