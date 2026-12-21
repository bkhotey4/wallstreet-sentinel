"""upcoming.json carries the econ calendar's ★★+ releases (11-23: Thanksgiving-week PCE/GDP were on 總經 but not in the file)."""
from datetime import datetime
from types import SimpleNamespace

from tools import site_events as SE

NOW = datetime(2026, 11, 23, 10, 40, tzinfo=SE.TPE)


def _eng(avail=True):
    evs = [
        {"key": "pce", "zh": "PCE 物價", "imp": 3, "released": False, "utc": "2026-11-25T13:30:00Z"},
        {"key": "gdp", "zh": "GDP", "imp": 2, "released": False, "utc": "2026-11-25T13:30:00Z"},
        {"key": "claims", "zh": "初領", "imp": 1, "released": False, "utc": "2026-11-25T13:30:00Z"},      # below ★★
        {"key": "cpi", "zh": "CPI", "imp": 3, "released": True, "utc": "2026-11-13T13:30:00Z"},          # already out
        {"key": "nfp", "zh": "非農", "imp": 3, "released": False, "utc": "2026-12-04T13:30:00Z"},        # outside 7 days
        {"key": "fomc", "zh": "FOMC", "imp": 3, "released": False, "utc": "2026-11-26T19:00:00Z"},       # countdown gave it
        {"key": "ppi", "zh": "PPI", "imp": 2, "released": False},                                        # no time → skip
    ]
    return SimpleNamespace(econ_view={"available": avail, "events": evs})


def test_econ_items_window_and_dedupe():
    got = SE.econ_items(_eng(), NOW, 7, {("fomc", "2026-11-26")})
    assert [x["key"] for x in got] == ["pce", "gdp"], got
    assert got[0]["tpe"] == "2026-11-25 21:30" and got[0]["et"] == "2026-11-25T08:30" and got[0]["kind"] == "macro"


def test_econ_items_unavailable():
    assert SE.econ_items(_eng(False), NOW, 7, set()) == []
    assert SE.econ_items(SimpleNamespace(), NOW, 7, set()) == []


def test_earn_unconfirmed_date():
    """11-28: BHP on 12/1 had no session and no analyst EPS (it reports half-yearly) — say 日期未確認, not a firm countdown."""
    import json
    import tempfile
    from pathlib import Path
    import wsb.config as C
    tmp_path = Path(tempfile.mkdtemp())
    cal = {"2026-11-25": {"rows": [
        {"sym": "BHP", "name": "BHP Group", "mcap": 1.8e11, "time": "", "eps_f": None},
        {"sym": "CRM", "name": "Salesforce", "mcap": 2.5e11, "time": "after", "eps_f": "2.80"},
        {"sym": "XYZ", "name": "XYZ", "mcap": 2.0e11, "time": "", "eps_f": "1.00"},
        {"sym": "FHONLY", "src": "finnhub", "mcap": 9e12, "time": "after", "eps_f": "999"}]}}
    (tmp_path / "earn_days.json").write_text(json.dumps(cal), encoding="utf-8")
    keep = (C.DATA_DIR, SE.ai_syms, SE.released_today)
    C.DATA_DIR, SE.ai_syms, SE.released_today = tmp_path, (lambda: set()), (lambda d: set())
    try:
        got = {r["sym"]: r for r in SE.earn_events(SimpleNamespace(sx={}), NOW, floor=1e11, days=7)}
    finally:
        C.DATA_DIR, SE.ai_syms, SE.released_today = keep
    assert set(got) == {"BHP", "CRM", "XYZ"}
    assert got["BHP"]["unconf"] and "日期未確認" in got["BHP"]["zh"]
    assert not got["CRM"]["unconf"] and "日期未確認" not in got["CRM"]["zh"]
    assert not got["XYZ"]["unconf"] and "時間未定" in got["XYZ"]["zh"]          # has an estimate: date real, session unknown
    assert "日曆商推估" in SE._earn_tile(got["BHP"]) and "日曆商推估" not in SE._earn_tile(got["CRM"])



def test_released_today_list():
    """11-19 evening: macro_voice wrote 「今晚九點公布」 for reports already out — upcoming.json now lists what is out today."""
    now = datetime(2026, 11, 13, 22, 0, tzinfo=SE.TPE)                       # 09:00 New York, CPI out at 08:30
    got = SE.released_list(_eng(), now, rel={"WMT"})
    assert {"kind": "earnings", "sym": "WMT", "zh": got[0]["zh"]} == got[0]
    assert [x["key"] for x in got if x["kind"] == "macro"] == ["cpi"] and got[1]["tpe"] == "2026-11-13 21:30"
    assert [x for x in SE.released_list(_eng(), datetime(2026, 11, 14, 22, 0, tzinfo=SE.TPE), rel=set())] == []   # next day: nothing


if __name__ == "__main__":
    test_econ_items_window_and_dedupe(); test_econ_items_unavailable(); test_earn_unconfirmed_date(); test_released_today_list()
    print("ok")
