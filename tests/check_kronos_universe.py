"""A large offline fixture must not fan out into one remote request per individual stock."""
from urllib.parse import urlparse

from tools.site_stock_calendar import STOCK


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 810})
        page.set_default_timeout(5000)
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def item(i):
            row = ["2026-12-31", (i % 20 - 10) / 100, -.11, .12, (i % 30) / 64, 5, 3, 1, 0, .02, 4, 1, 2, 2, 3]
            return dict(s=str(1000+i)+".TW", name="測試公司"+str(i), ind="半導體" if i % 2 else "其他",
                        asof="2026-12-24", through="2026-12-24", h=[row]*3, status="GAP" if i == 30 else None)

        def intercept(route):
            name = urlparse(route.request.url).path.split("/")[-1]
            cors = {"Access-Control-Allow-Origin": "*"}
            if name.endswith(".mjs") or name == "index.html":
                return route.fulfill(path=STOCK / name, content_type="text/javascript" if name.endswith(".mjs") else "text/html")
            requests.append(name)
            if name == "_watch.json":
                return route.fulfill(json=[str(i)+".TW" for i in range(1000, 6000)], headers=cors)
            if name in ("tw.json", "us.json", "hk.json", "jp.json"):
                return route.fulfill(json=dict(version=1, market=name[:2], asof="2026-12-24", roster="2026-12-24",
                                               items=[item(i) for i in range(5000)] if name == "tw.json" else []), headers=cors)
            return route.fulfill(status=404, headers=cors)

        page.route("**/*", intercept)
        page.goto("https://example.test/index.html#compare")
        page.wait_for_selector(".kn-stock")
        assert "4999 / 5000" in page.inner_text("#compareStatus")
        assert page.locator(".kn-stock").count() == 25
        assert page.locator("#watchlist a").count() == 60
        page.get_by_text("下一頁", exact=True).click()
        assert "26–50" in page.inner_text(".kn-pager")
        selected = page.locator(".kn-ticker").nth(3).inner_text()
        page.locator(".kn-select").nth(3).click()
        page.locator(".kn-select").nth(10).dispatch_event("pointerenter", {"pointerType": "mouse"})
        assert selected in page.locator(".kn-value").inner_text()
        page.fill("#squery", "測試公司4999")
        assert page.locator(".kn-stock").count() == 1
        page.select_option("#sector", "半導體")
        page.select_option("#groupMetric", "error")
        assert page.locator(".kn-stock em").inner_text() == "2.0%"
        page.select_option("#groupMetric", "coverage")
        assert page.locator(".kn-stock em").inner_text() == "80.0%"
        page.fill("#minSamples", "6")
        assert page.locator(".kn-stock").count() == 0
        page.fill("#minSamples", "0")
        page.fill("#squery", "")
        page.select_option("#groupMetric", "accuracy")
        assert "3 / 5" in page.locator(".kn-stock em").first.inner_text()
        page.get_by_text("模擬報酬與下跌風險散點圖", exact=True).click()
        page.wait_for_function("document.querySelector('canvas').getContext('2d').getImageData(0,0,200,180).data.some(v=>v)")
        for width in (320, 390, 1180):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert sorted(requests) == ["_watch.json", "hk.json", "jp.json", "tw.json", "us.json"], requests
        page.select_option("#sector", "")
        page.fill("#squery", "1030.TW")
        assert page.locator(".kn-stock").count() == 0
        assert "缺價" in page.inner_text("#coverageStatus")
        page.fill("#squery", "")
        page.locator(".kn-cover .kn-rate button").first.click()
        assert page.input_value("#groupHorizon") == "1"
        assert page.input_value("#groupMarket") == "tw"
        assert not errors, errors
        browser.close()
        print("5000 rows, compact requests, pagination, search, filters and scatter passed")


if __name__ == "__main__":
    main()
