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
