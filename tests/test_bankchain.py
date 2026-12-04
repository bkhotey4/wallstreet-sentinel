"""銀行連鎖倒閉鏈（12-04）：FDIC 倒閉名單解析、各環節燈號、鈴鐺只響分水嶺。Run: python -m tests.test_bankchain"""
import tempfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from tools import site_bankchain as B
from wsb.data import fdic_failures as F


def _api(rows):
    return {"data": [{"data": {"NAME": n, "CITYST": "X, KS", "FAILDATE": d, "QBFASSET": a, "QBFDEP": a * 0.9, "COST": 1000, "RESTYPE1": "PA"}}
                     for n, d, a in rows]}


def _fail_rows():
    rows = [("BANK %d" % i, "3/%d/2009" % (i % 28 + 1), 500_000) for i in range(140)]           # 140 failures in 2009
    rows += [("SILICON VALLEY BANK", "3/10/2023", 209_000_000), ("SMALL BANK", "7/17/2026", 72_947)]
    return rows


def test_parse_and_view():
    rs = F.parse(_api(_fail_rows() + [("BAD", "notadate", 1)]))
    assert len(rs) == 142 and rs[0]["name"] == "Small Bank" and rs[0]["date"] == "2026-07-17"
    assert abs(rs[0]["assets"] - 72.947) < 1e-9                       # 千美元 → 百萬美元
    v = F.view({"rows": rs}, today=date(2026, 12, 5))
    assert v["n12"] == 1 and v["by_year"][2009]["n"] == 140 and v["peak"][0] == 2009
    assert B.fail_state(v) == "ok"
    v23 = F.view({"rows": rs}, today=date(2023, 6, 1))
    assert B.fail_state(v23) == "alert"                               # SVB alone ≥ 500 億美元
    h = B.history_line(v)
    assert "2009 年 140 家" in h and "2,090 億美元" in h, h


def test_refresh_keeps_old_copy():
    real = F.FILE
    try:
        F.FILE = Path(tempfile.mkdtemp()) / "f.json"
        d = F.refresh(force=True, get=lambda: _api(_fail_rows()))
        assert len(d["rows"]) == 142 and F.FILE.exists()
        d2 = F.refresh(force=True, get=lambda: _api(_fail_rows()[:5]))   # a stub answer never replaces the list
        assert len(d2["rows"]) == 142
        d3 = F.refresh(force=True, get=lambda: (_ for _ in ()).throw(OSError("down")))
        assert len(d3["rows"]) == 142
    finally:
        F.FILE = real


class _Mkt:
    def __init__(self, crash=False):
        i = pd.bdate_range("2021-01-01", periods=1300)
        spy = pd.Series(np.linspace(300, 600, len(i)), index=i)
        kre = spy * 0.2
        if crash:
            kre.iloc[-30:] = kre.iloc[-31] * 0.6
        self.s = {"SPY": spy, "KRE": kre}

    def series(self, t):
        return self.s.get(t, pd.Series(dtype=float))


class _Eng:
    def __init__(self, canary, crash=False):
        self.canary, self.market = canary, _Mkt(crash)

        class Fr:
            def get(self, sid):
                return pd.Series([4.9, 5.07], index=pd.to_datetime(["2026-12-01", "2026-12-02"]))
        self.fred = Fr()


BK = {"date": "2026-09-30", "unreal": -0.04866, "ratio": -18.9, "ratio_1y": -13.0, "worst": -31.7, "worst_date": "2022-09-30",
      "unins": 42.0, "unins_pct": 83.0, "since": 2010, "emoji": "🟢"}
FV = {"n12": 4, "assets12": 644.0, "latest": {"name": "Small Bank", "city": "X, KS", "date": "2026-07-17", "assets": 72.9}, "last12": [],
      "by_year": {}}


def _c(**st):
    return {"rows": [{"id": k, "state": v, "score": 90, "value": 1.0, "unit": "%", "asof": "2026-12-03"} for k, v in st.items()]}


def test_steps_and_lead():
    eng = _Eng(_c(hike_pricing="alert", bank_deposits="ok", discount_window="watch", sofr_iorb="alert", rrp_buffer="watch",
                  pc_tenders="alert", ccc_bb="watch"))
    kr = B.kre_rel(eng.market)
    assert kr and abs(kr["rel"]) < 1e-6
    ss = B.steps(eng, FV, BK, kr)
    st = {s["k"]: s["state"] for s in ss}
    assert st == {"rate": "alert", "loss": "watch", "unins": "watch", "run": "ok", "cash": "watch", "fail": "ok", "spread": "watch"}, st
    assert "6.4 億美元" in [s for s in ss if s["k"] == "fail"][0]["now"]          # 644 百萬美元 = 6.4 億
    ld = B.lead(ss)
    assert "不是連鎖倒閉正在發生" in ld and "5 個亮燈" in ld, ld
    assert B.alert_items(ss, FV, today=date(2026, 12, 5)) == []
    # the gate: deposits leaving + a large recent failure ring the bell
    eng2 = _Eng(_c(bank_deposits="alert", discount_window="alert"), crash=True)
    fv2 = dict(FV, latest={"name": "Big Bank", "city": "Y, CA", "date": "2026-12-01", "assets": 20_000.0})
    ss2 = B.steps(eng2, fv2, BK, B.kre_rel(eng2.market))
    st2 = {s["k"]: s["state"] for s in ss2}
    assert st2["run"] == "alert" and st2["cash"] == "alert", st2
    assert "分水嶺也亮了" in B.lead(ss2)
    al = B.alert_items(ss2, fv2, today=date(2026, 12, 5))
    assert [a["lv"] for a in al] == ["alert", "alert"] and "200.0 億美元" in al[1]["zh"], al
    assert B.alert_items(ss2, fv2, today=date(2026, 12, 20))[1:] == []           # an old failure stops ringing


def test_licensed_value_hidden():
    t = B._ctxt({"licensed": True, "value": 3.21, "score": 97})
    assert "3.21" not in t and "97" in t


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("bankchain tests passed")
