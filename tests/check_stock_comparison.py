"""Offline browser checks for cross-stock charts and their annotations."""
from datetime import date, timedelta
from urllib.parse import urlparse

from tools.site_stock_calendar import STOCK


def ledger(symbol, ready):
    origin = date(2026, 12, 1)
    days = [(origin + timedelta(days=i)).isoformat() for i in range(1, 18)
            if (origin + timedelta(days=i)).weekday() < 5][:12]
    actual = {origin.isoformat(): [99, 105, 98, 100]}
    if ready:
        actual.update({d: [99, 104, 98, 103] for d in days[:5]})
    points = [dict(day=d, bar=[100, 104, 97, 102], med=102, lo=92, hi=107, risk=.125) for d in days]
    record = dict(asof=origin.isoformat(), ref=100, createdAt="2026-12-01T22:30:00.000Z", points=points)
    return dict(schema=1, model="Kronos-mini/40x64/v1", symbol=symbol, through=max(actual),
                actual=actual, records=[record], replay=None)


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 320, "height": 780})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def intercept(route):
            name = urlparse(route.request.url).path.split("/")[-1]
            cors = {"Access-Control-Allow-Origin": "*"}
            if name == "_watch.json":
                return route.fulfill(json=["2330.TW", "NVDA", "AMD"], headers=cors)
            if name in ("2330.TW.json", "NVDA.json"):
                return route.fulfill(json=ledger(name[:-5], name.startswith("2330")), headers=cors)
            if name.endswith(".mjs") or name == "index.html":
                return route.fulfill(path=STOCK / name, content_type="text/javascript" if name.endswith(".mjs") else "text/html")
            return route.fulfill(status=404, headers=cors)

        page.route("**/*", intercept)
        page.goto("https://example.test/index.html#compare")
        page.wait_for_selector(".kn-stock", timeout=5000)
        assert "2 / 3" in page.inner_text("#compareStatus") and "AMD" in page.inner_text("#compareStatus")
        assert page.locator(".kn-stock").count() == 2
        assert page.locator(".kn-stock em").first.inner_text() == "+2.00%"
        assert page.locator(".kn-stock a").first.get_attribute("href") == "?symbol=2330.TW"
        page.select_option("#groupMetric", "accuracy")
        assert page.locator(".kn-stock em").all_text_contents() == ["1 / 1", "待到期"]
        assert page.locator(".kn-stock u").count() == 1
        page.select_option("#groupHorizon", "12")
        assert page.locator(".kn-stock u").count() == 0
        page.select_option("#groupMarket", "us")
        page.select_option("#groupMetric", "risk")
        page.locator(".kn-select").click()
        assert "8 條" in page.locator("#compare .kn-note").inner_text()
        assert page.locator(".kn-stock em").inner_text() == "12.5%"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()
        print("Kronos comparison and annotations passed")


if __name__ == "__main__":
    main()
