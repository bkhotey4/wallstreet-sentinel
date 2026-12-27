"""Optional offline browser regression. From wallstreet_bot run python -m tests.check_field_charts with Playwright and Chrome."""
from tools import viz

HEAD = """<thead><tr><th>代碼</th><th>單日報酬</th><th>上漲機率</th><th>混合</th>
<th>資料日</th><th>範圍</th><th>受益人（萬）</th></tr></thead>"""


def table(values):
    rows = []
    for i in values:
        unit = "bp" if i < 0 else "%"
        rows.append(f"""<tr><td><a href="#original">A{i}</a></td><td>{i:+d}%</td>
<td>{abs(i)}%</td><td>1{unit}</td><td>2026-11-25</td><td>&lt;1%</td>
<td><span data-vz-primary>{abs(i)}</span><div>+4</div></td></tr>""")
    return f'<div class="scroll"><table class="mini">{HEAD}<tbody>{"".join(rows)}</tbody></table></div>'


def main():
    from playwright.sync_api import sync_playwright

    page_html = (f'<style>:root{{--ac:blue;--grid:#eee;--mu:gray}}.scroll{{overflow:auto}}{viz.CSS}</style>'
                 + '<section class="card">' + table([10, -20, 0])
                 + '<details class="sgx"><summary>看其餘 2 筆</summary>' + table([40, -60]) + '</details></section>')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 320, "height": 740})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_content(page_html)
        original = page.locator("table").all_text_contents()
        page.add_script_tag(content=viz.JS)
        sel = page.locator(".vz-field select")
        sel.wait_for(timeout=3000)
        assert sel.locator("option").all_text_contents() == ["單日報酬", "上漲機率", "受益人（萬）", "只看數字"]
        marks = page.locator(".vz-cell")
        sizes = lambda: marks.evaluate_all("(xs)=>xs.map(e=>parseFloat(e.style.getPropertyValue('--vz-size')))")
        assert sizes() == [8.333, 16.667, 0, 33.333, 50]
        assert page.locator(".vz-neg").count() == 2
        sel.select_option(label="上漲機率")
        assert sizes() == [10, 20, 0, 40, 60]
        assert page.locator("details[open]").count() == 0
        sel.select_option(label="受益人（萬）")
        assert sizes()[-1] == 100 and sizes()[2] == 0
        sel.select_option(value="off")
        assert not marks.count()
        assert original == page.locator("table").all_text_contents()
        assert page.locator('a[href="#original"]').count() == 5
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Added quantitative columns still reject mixed currency, codes and dates.
        headers = ["代碼", "回補天數", "分析師數", "加速（百分點）", "空單餘額", "回測 Brier", "規模", "日期"]
        extra = '<section class="card"><div class="scroll"><table class="mini"><thead><tr>' + ''.join(
            f"<th>{name}</th>" for name in headers) + '</tr></thead><tbody>'
        for i in (1, 2, 3):
            extra += (f'<tr><td>{100+i}</td><td>{i}</td><td>{i+1}</td><td>{i-2}</td><td>{i} 億股</td>'
                      f'<td>0.{i}</td><td>{i} {"億美元" if i==2 else "億元"}</td><td>2026120{i}</td></tr>')
        page.set_content(extra + "</tbody></table></div></section>")
        page.add_script_tag(content=viz.JS)
        sel.wait_for(timeout=3000)
        assert sel.locator("option").all_text_contents() == headers[1:6] + ["只看數字"]
        assert not errors, errors
        browser.close()
        print("Field chart interactions passed")


if __name__ == "__main__":
    main()
