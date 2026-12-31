"""12-31: China's official PMI result (the countdown named the day, the number was nowhere).  Offline.  Run: python -m tests.test_cn_pmi"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("WSB_OFFLINE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wsb.data import cn_pmi as C  # noqa: E402

LINK = """<a class="fl" href="./202612/t20261231_1966220.html" target="_blank" title='2026年12月中国采购经理指数运行情况'> x </a>"""


def _rows(n, last, prev):
    """13 months, the last two as published on 2026-12-31, the rest filled with 50.0."""
    ks = [(2025, 12)] + [(2026, m) for m in range(1, 13)]
    v = {(2026, 12): last, (2026, 11): prev, (2026, 10): [49.3] + [50.0] * (n - 1)}
    return "".join(f"<tr><td>{y}<span>年</span> {m}月</td>" + "".join(f"<td>{x}</td>" for x in v.get((y, m), [50.0] * n)) + "</tr>" for y, m in ks)


PAGE = ("<p>12月份，制造业采购经理指数（PMI）为49.5%</p><p>表1 中国制造业PMI及构成指数</p>".replace("制造业PMI及", "制造业 PMI 及")
        + "<table>" + _rows(6, [49.5, 51.2, 49.3, 47.6, 48.2, 50.2], [49.4, 50.5, 49.4, 47.8, 48.3, 50.1]) + "</table>"
        + "<p> 表 2 中国制造业 PMI 其他相关指标情况</p><table>" + _rows(8, [48.5] + [47.0] * 7, [48.9] + [47.0] * 7) + "</table>"
        + "<p> 表 3 中国非制造业主要分类指数</p><table>" + _rows(6, [50.0] + [45.0] * 5, [49.7] + [45.0] * 5) + "</table>")
CAL = {"years": {"2026": {"rows": [{"key": "cn_pmi", "date": "2026-11-30", "time": "09:30", "period": "2026-11"},
                                   {"key": "cn_pmi", "date": "2026-12-31", "time": "09:30", "period": "2026-12"}]}}}


def test_parse_and_words():
    r = C.parse(PAGE)
    assert len(r) == 13 and r["2026-12"] == {"mfg": 49.5, "output": 51.2, "orders": 49.3, "exports": 48.5, "svc": 50.0}, r.get("2026-12")
    v = C.view({"rows": r, "url": "u"})
    assert v["below"] == 3 and v["prev"]["mfg"] == 49.4
    s = C.sentence(v)
    assert "49.5，比上月高 0.1" in s and "連續 3 個月" in s and "速度放慢" in s and "新出口訂單 48.5，比上月低 0.4" in s, s
    up = C.sentence({**v, "below": 0, "cur": {"mfg": 50.4}, "prev": {"mfg": 50.4}})
    assert "和上月相同" in up and "比上月好" in up and "變差" not in up, up
    assert C.parse(PAGE.replace("<td>49.3</td>", "", 1)) .get("2026-10") is None        # a row with a missing column is dropped, not shifted
    assert C.view({"rows": {}}) is None and C.sentence(None) == ""


def test_refresh_due_and_missing():
    with tempfile.TemporaryDirectory() as tmp:
        f0, s0 = C.FILE, C.SEED
        C.FILE, C.SEED = Path(tmp) / "c.json", Path(tmp) / "s.json"
        try:
            t = lambda h, m=0: datetime(2026, 12, 31, h, m, tzinfo=C.TPE).timestamp()  # noqa: E731
            assert C.due(t(9), CAL) == "2026-11" and C.due(t(9, 31), CAL) == "2026-12"
            urls = []

            def get(u):
                urls.append(u)
                return "<a href='x'>其他</a>" if u == C.LIST else LINK if "index_1" in u else PAGE
            d = C.refresh(False, get, t(10), CAL)
            assert urls[-1].endswith("202612/t20261231_1966220.html") and max(d["rows"]) == "2026-12"      # found on the second list page
            assert C.missing(t(14), d, CAL) == "" and C.missing(t(14), {"rows": {"2026-11": {}}}, CAL) == "2026-12"
            assert C.missing(t(10), {"rows": {"2026-11": {}}}, CAL) == ""                                     # inside the grace time
            n = len(urls)
            C.refresh(False, get, t(11), CAL)
            assert len(urls) == n                                                                               # up to date: not asked again

            def boom(u):
                raise OSError("blocked")
            assert max(C.refresh(True, boom, t(12), CAL)["rows"]) == "2026-12"                                 # a failed read keeps the numbers
            assert C.write_seed(C.SEED) == 13
            C.FILE.unlink()
            assert max(C.load()["rows"]) == "2026-12"
        finally:
            C.FILE, C.SEED = f0, s0


def test_credit_words_name_the_gauge():
    from tools.site_research import credit_words as W
    s = W("1973", 47, True)
    assert "利差在歷史低檔" in s and "不一致" in s and "非常樂觀" not in s, s
    assert W("1973", 10, False).endswith("：信用定價非常樂觀。") and W("1973", 47, False).endswith("：信用定價正常。") and W("", None, True).endswith("偏樂觀。")


if __name__ == "__main__":
    test_credit_words_name_the_gauge()
    test_parse_and_words()
    test_refresh_due_and_missing()
    print("ok")
