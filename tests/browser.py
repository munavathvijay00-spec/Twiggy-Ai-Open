import os
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    page.on("pageerror", lambda error: print(error))
    page.goto(os.environ["BASE_URL"])
    page.fill("#email", "genie@example.test")
    page.fill("#pw", "local-demo-123")
    page.get_by_text("Create account").click()

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()
        expect(page.locator("#ask button")).to_be_enabled()

    click("Dosa")
    expect(page.locator("#basket")).to_contain_text("Dosa")
    click("Make it two")
    expect(page.locator("#basket")).to_contain_text("2 ×")
    click("Swap for paneer")
    expect(page.locator("#basket")).to_contain_text("Paneer")
    click("Yes")
    expect(page.locator("#feed")).to_contain_text("Simulated order placed")
    expect(page.locator("#feed")).to_contain_text("ACCEPTED", timeout=18000)
    click("Cancel order")
    expect(page.locator("#feed")).to_contain_text("CANCELLED")
    click("Sign out")
    page.fill("#email", "genie@example.test")
    page.fill("#pw", "local-demo-123")
    page.locator("#auth .primary").click()
    click("Track order")
    expect(page.locator("#feed")).to_contain_text("CANCELLED")
    page.set_viewport_size(dict(width=375, height=760))
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    click("Sign out")
    page.locator("#guest").click()
    expect(page.locator("#basket")).to_contain_text("empty")
    click("Spicy under 350")
    expect(page.locator("#feed")).to_contain_text("Say yes")
    browser.close()
    print(
        "PASS Chromium signup, quantity, swap, checkout, SSE, cancel, login, mobile demo"
    )
