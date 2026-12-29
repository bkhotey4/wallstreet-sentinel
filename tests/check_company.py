"""Offline browser regression tests. Run python -m tests.check_company with Playwright and Chrome."""
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BUNDLES = ROOT / "experiments/kronos/stocks"
UI = ROOT / "tools/company"
CODES = {"tw": "2330.TW", "us": "BRK-B", "hk": "0700.HK", "jp": "285A.T"}
DAYS = [f"2026-12-{x}" for x in (11, 14, 15, 16, 17, 18, 21, 22, 23, 24)]
STAMP = "2026-12-24T20:00:00+00:00"


def report(mk):
    sym = CODES[mk]
    row = dict(name="公開測試", px=103, date=DAYS[-1], history_asof=DAYS[-1],
               r1d=1, series=[100, 99, None, 101, 104, 102, 101, 100, 102, 103], qc="OOMOOOOOOZ")
    stats = {}
    if mk == "jp":
        row["jpFinance"] = {"q":[[DAYS[0],300,-2,2,None,20],[DAYS[-1],450,18,9,10,None]],
                            "fy":[[DAYS[-1],2200,100,5,None,300]],"updated":DAYS[-1]}
    if mk == "hk":
        row.update(primary=row["qc"], rawHK={DAYS[2]:[100.2,10500,"T"]}, qc="OOROOOOOOZ")
        stats = {"recovery":[dict(day=d, missing=int(i==2), traded=int(i==2), zero=0, unresolved=0)
                             for i,d in enumerate(DAYS)]}
    stats["study"] = {"measured": [1,0,0]}
    event = dict(s=sym, id="abcd", topic="股份回購", stage="執行進度",
                 impact={"base":DAYS[-2],"start":DAYS[-1],"post":[[DAYS[-1],1.5,1,8,None,0,1],[""],[""]]}, title="更正後 25 億元", date=DAYS[-2], kind="公告",
                 at="16:21", first=STAMP, changed=STAMP, correction=True, sources=[{"source": "原文"}],
                 versions=[dict(title="原公告 20 億元", changed=STAMP)])
    return dict(schema=1, market=mk, stocks={sym: row}, context=[], dates=DAYS,
                localDate=DAYS[-1], built=STAMP, events=[event], count=1, stats=stats,
                health=[{v: 1} for v in row["qc"]])


def serve(route):
    u = urlparse(route.request.url)
    name = u.path.split("/")[-1] or "index.html"
    mk = name.split(".")[0]
    if u.hostname == "raw.githubusercontent.com":
        return route.fulfill(json=dict(version=1, market=mk, asof=DAYS[-1],
                                       items=[dict(s=CODES[mk], status="GAP", name="Test", ind="Test")]),
                             headers={"Access-Control-Allow-Origin": "*"})
    if u.hostname == "local.test" and name == "hk.json":
        return route.fulfill(status=504)
    if u.hostname == "bkhotey4.github.io":
        assert u.path == "/wallstreet-sentinel/intel/hk.json" and not u.query
        assert "referer" not in route.request.headers
        return route.fulfill(json=report("hk"), headers={"Access-Control-Allow-Origin": "*"})
    if name == "index.json":
        return route.fulfill(json={m: report(m) for m in CODES})
    if mk in CODES:
        return route.fulfill(json=report(mk))
    root = BUNDLES if u.path.startswith("/kronos/stocks/") else UI
    if (root / name).is_file():
        mime = {".mjs": "text/javascript", ".html": "text/html", ".css": "text/css"}[Path(name).suffix]
        return route.fulfill(path=root / name, content_type=mime+";charset=utf-8")
    route.fulfill(status=404)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in (1200, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 920}, has_touch=width < 400)
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", serve)
            page.goto("https://local.test/intel/")
            page.wait_for_selector("#plot svg")
            for mk, value in (("tw", "2330"), ("us", "BRK.B"), ("jp", "285A"), ("hk", "700")):
                page.select_option("#venue", mk)
                page.fill("#ticker", value)
                page.click("form button")
                page.wait_for_function("s=>document.getElementById('name').textContent.includes(s)", arg=CODES[mk])
                assert CODES[mk] in page.locator("#toK").get_attribute("href")
                assert page.locator("#plot path").get_attribute("d").count("M") == 2
                page.click("#plot summary")
                page.wait_for_function("()=>document.querySelector('#plot details').open")
                page.click("#plot summary")
                if mk=="jp":
                    assert page.locator(".jp-line").count()==2
                    page.locator(".jp-fin select").select_option("2")
                    assert "-0.02" in page.inner_text(".jp-chart")
                    page.locator(".jp-fin button").last.click()
                    assert page.locator(".jp-line").count()==1
                if mk in ("hk","jp"):
                    page.locator("#announcements button").first.click()
                    assert page.input_value("#kind")=="docs" and page.locator("#eventsList article").count()==1
                page.click("#changes button:nth-child(2)")
                page.locator("#eventsList summary").last.click()
                assert "20 億元" in page.inner_text("#eventsList")
                page.locator("#actions .topic-row").first.click()
                assert page.input_value("#kind")=="topic0"
                page.locator("#eventsList .reaction summary").first.click()
                assert "相對市場 +0.50 個百分點" in page.inner_text(".reaction")
                assert "另有 1 份" in page.inner_text(".reaction")
                assert "event=abcd" in page.locator("#eventsList .event-link").first.get_attribute("href")
                page.locator("#actions .quick button").last.click()
                assert page.input_value("#scope")=="market" and page.input_value("#kind")=="actions"
                assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
                assert page.locator("#map button").count() == 40
            page.locator(".marketRow").nth(2).locator("button").nth(2).click()
            page.locator("#recovery button").first.click()
            assert page.input_value("#reason")=="recovered" and "100.2 HKD" in page.inner_text("#auditRows")
            page.click(".marketRow:nth-child(3) button:last-child")
            page.select_option("#reason", "Z")
            assert "半日市零量" in page.inner_text("#auditRows")
            page.select_option("#reason", "k")
            page.get_by_text("缺價或報價異常", exact=False).last.wait_for()
            assert "0700.HK" in page.inner_text("#auditRows")
            assert not errors, errors
            page.close()
        browser.close()
        print("Company browser checks passed")


if __name__ == "__main__":
    main()
