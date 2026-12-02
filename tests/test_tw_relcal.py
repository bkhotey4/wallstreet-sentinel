"""台灣官方統計預告發布日（12-02）。Run: python -m tests.test_tw_relcal"""
import json
from datetime import date

from wsb.data import tw_relcal as RC


def _page(year=115, month=11):
    v = {"year": year, "month": month, "list": [
        {"DeptName": "行政院主計總處", "name": "消費者物價指數",
         "timedatas": [[{"date": "5", "time": "16:00", "notice": "(11510)"}], [{"date": "8", "time": "16:00", "notice": "(11511)"}],
                       [{"date": "12", "time": "16:00", "notice": "(11512)"}]]},
        {"DeptName": "中央銀行", "name": "全體貨幣機構存款餘額",
         "timedatas": [None, [{"date": "23日以前", "time": "", "notice": "(11511)"}]]},
        {"DeptName": "行政院主計總處", "name": "國民所得概估統計", "timedatas": [[{"date": "30", "time": "16:00", "notice": "(115Q3)"}]]}]}
    return "<html><script>var deptdata = ['all'];var VueData = " + json.dumps(v, ensure_ascii=False) + ";</script></html>"


def test_parse_columns_roll_over_the_year():
    d = RC.parse(_page())
    cpi = d["消費者物價指數"]["dates"]
    assert set(cpi) == {"2026-11-05", "2026-12-08", "2027-01-12"}           # 115-11 start, third column is next January
    assert cpi["2026-12-08"]["period"] == "2026-11" and not cpi["2026-12-08"]["by"]
    dep = d["全體貨幣機構存款餘額"]["dates"]["2026-12-23"]
    assert dep["by"] is True                                                   # 「23日以前」 is an upper bound
    assert d["國民所得概估統計"]["dates"]["2026-11-30"]["period"] is None        # quarters stay text
    assert RC.parse("<html>nothing</html>") == {}


def test_next_release_and_refresh_with_fake_get():
    import tempfile
    from pathlib import Path
    real = RC.FILE
    try:
        RC.FILE = Path(tempfile.mkdtemp()) / "c.json"
        d = RC.refresh(force=True, get=lambda url: _page())
        assert RC.next_release(d, "消費者物價指數", date(2026, 12, 2))["date"] == "2026-12-08"
        assert RC.next_release(d, "消費者物價指數", date(2026, 12, 8))["date"] == "2026-12-08"   # release day itself
        assert RC.next_release(d, "消費者物價指數", date(2027, 2, 1)) is None
        assert RC.next_release(d, "不存在", date(2026, 12, 2)) is None
        bad = RC.refresh(force=True, get=lambda url: "<html></html>")
        assert bad.get("error") and bad.get("items")                           # a broken page keeps the last good list
    finally:
        RC.FILE = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
