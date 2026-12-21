"""Run the two browser journeys against the private Compose stack in CI."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(browser, name, width, height, scenario):
    page = browser.new_page(viewport=dict(width=width, height=height))
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto("http://127.0.0.1:8765/")
    expect(page.locator("#connection")).to_have_text("System online")
    page.locator("#scenario").select_option(scenario)
    page.screenshot(path=f"screenshots/{name}.png", full_page=True)
    page.locator("#run").click()
    expect(page.locator("#status")).to_have_text("Offered", timeout=20000)
    if scenario == "timeout":
        expect(page.locator("#expiry")).to_contain_text("409", timeout=45000)
    expect(page.locator("#status")).to_have_text("Assigned", timeout=10000)
    expect(page.locator("#stream")).to_have_text("Live tracking")
    expect(page.locator("#messages .reply").first).to_be_visible()
    page.screenshot(path=f"screenshots/{name}-assigned.png", full_page=True)
    expect(page.locator("#status")).to_have_text("In transit", timeout=20000)
    expect(page.locator("#status")).to_have_text("Delivered", timeout=20000)
    page.locator("nav [data-view=activity]").click()
    events = page.locator("#events")
    expect(events).to_contain_text("Delivered")
    expect(events).to_contain_text("Mock payment confirmed")
    if scenario == "timeout":
        expect(events).to_contain_text("Offer expired")
        expect(events).to_contain_text("Rider B")
    expect(page.locator("#error")).to_be_hidden()
    assert not errors, errors
    print(name, scenario, "delivered")
    page.close()


Path("screenshots").mkdir(exist_ok=True)
with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    run(browser, "desktop", 1440, 960, "standard")
    run(browser, "mobile", 390, 844, "timeout")
    browser.close()
