"""Run only against a disposable local Compose stack with the mock generator."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    with sync_playwright() as automation:
        browser = automation.chromium.launch(
            channel=os.getenv("BROWSER_CHANNEL", "msedge"), headless=True
        )
        page = browser.new_page(viewport={"width": 1360, "height": 940})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:8000/")
        for policy in json.loads(Path("demo_data/policies.json").read_text()):
            result = page.request.post(
                "http://127.0.0.1:8000/v1/documents", data=policy, timeout=180000
            )
            assert result.ok, result.status

        def run(name):
            page.click("#create")
            page.select_option("#operation", name)
            page.fill("#prompt", "Who approves laptop purchases above USD 1500?")
            if name == "propose_purchase":
                page.fill("#buyer", os.environ["BUYER_TOKEN"])
                page.check("#retrieve")
            page.click("#launch button:not([type])")
            if name == "propose_purchase":
                expect(page.locator("#review")).to_be_visible(timeout=180000)
            else:
                expect(page.locator("#status")).to_have_text("Completed", timeout=30000)

        run("lookup_supplier")
        expect(page.locator("#tool")).to_contain_text("Example Office")
        run("propose_purchase")
        expect(page.locator("#sources")).to_contain_text("hardware.md")
        page.fill("#review input", os.environ["APPROVER_TOKEN"])
        page.click("#review button[value=approve]")
        expect(page.locator("#output")).to_contain_text(
            "Simulated purchase", timeout=30000
        )
        expect(page.locator("#connection")).to_have_text("Stream closed")
        page.locator("#sources summary").first.click()
        page.screenshot(path="docs/run-monitor.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        run("propose_purchase")
        page.fill("#review input", os.environ["APPROVER_TOKEN"])
        page.click("#review button[value=reject]")
        expect(page.locator("#status")).to_have_text("Rejected")
        run("propose_purchase")
        page.click("#cancel")
        page.fill("#stop input", os.environ["BUYER_TOKEN"])
        page.click("#stop button:not([type])")
        expect(page.locator("#status")).to_have_text("Cancelled")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
