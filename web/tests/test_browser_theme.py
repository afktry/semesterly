"""Theme preference and responsive planner controls."""
def test_theme_switch_persists(page):
    toggle = page.locator("#theme-toggle")
    initial = page.locator("html").get_attribute("data-theme")
    toggle.click()
    changed = "light" if initial == "dark" else "dark"
    assert page.locator("html").get_attribute("data-theme") == changed
    page.reload()
    page.wait_for_selector("#main[data-ready]")
    assert page.locator("html").get_attribute("data-theme") == changed
    toggle.click()
    assert page.locator("html").get_attribute("data-theme") == initial


def test_today_clock_updates_without_refresh(page):
    clock = page.locator("#today-clock")
    before = clock.inner_text()
    page.evaluate("""() => {
      const realNow = Date.now.bind(Date);
      Date.now = () => realNow() + 60000;
    }""")
    from playwright.sync_api import expect
    expect(clock).not_to_have_text(before, timeout=4000)
