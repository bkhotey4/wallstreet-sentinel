"""穩定幣卡（12-06）：DefiLlama 解析、30 天變化排名、泰達安全墊重估、燈號與鈴鐺。Run: python -m tests.test_stablecoins"""
import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from tools import site_stablecoins as C
from wsb.data import stablecoins as S

REAL = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed" / "stablecoin_reserves.json"
BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")
T0 = 1_600_000_000


def _hist(drop_last30=0.0):
    vals = [100 + i * 0.05 for i in range(800)]
    if drop_last30:
        for k in range(30):
            vals[-30 + k] = vals[-31] * (1 - drop_last30 * (k + 1) / 30)
    return [{"date": str(T0 + i * 86400), "totalCirculatingUSD": {"peggedUSD": v * 1e9}} for i, v in enumerate(vals)]


def _prices(last=0.9988):
    return [{"date": str(T0 + i * 86400), "prices": {"tether": 1.0005 if i % 2 else 0.9995, "usd-coin": 1.0}} for i in range(799)] + \
        [{"date": str(T0 + 799 * 86400), "prices": {"tether": last, "usd-coin": 0.9999}}]


COINS = {"peggedAssets": [{"symbol": s, "name": s, "pegType": "peggedUSD", "price": 0.999, "pegMechanism": "fiat-backed",
                           "circulating": {"peggedUSD": a * 1e9}, "circulatingPrevMonth": {"peggedUSD": a * 1.03e9}}
                          for s, a in (("USDT", 171.8), ("USDC", 68.7), ("DAI", 3.6))]
                         + [{"symbol": "EURT", "pegType": "peggedEUR", "circulating": {"peggedEUR": 1e9}}]}
TETHER = {"asof": "2026-09-30", "assets": 191.451, "liab": 183.496, "buffer": 7.955, "bills": 122.84, "repo": 16.696,
          "gold": 19.085, "btc": 8.367, "equities": 4.178, "other": 6.004, "loans": 14.175, "btc_px": 83621.23, "gold_px": 4157.41,
          "note": "n", "url": "https://x"}


def _data(drop=0.0, last=0.9988):
    get = {"/stablecoins?includePrices=true": COINS, "/stablecoincharts/all": _hist(drop), "/stablecoinprices": _prices(last)}
    real = S.FILE
    try:
        S.FILE = Path(tempfile.mkdtemp()) / "s.json"
        return S.refresh(force=True, get=lambda p: get[p])
    finally:
        S.FILE = real


def test_parse_and_view():
    d = _data(drop=0.06)
    assert [c["sym"] for c in d["coins"]] == ["USDT", "USDC", "DAI"]              # EUR peg left out, sorted by size
    v = S.view(d)
    assert -6.5 < v["chg30"] < -5.5 and v["pct30"] < 1, v                          # a steady climb, then the only fall
    assert v["USDT"]["pct"] > 99 and abs(v["USDT"]["dev"] - 0.12) < 1e-6
    v0 = S.view(_data())
    assert v0["chg30"] > 0 and C.states(v0, None, {})["supply"] != "na"


def test_refresh_keeps_old_copy():
    real = S.FILE
    try:
        S.FILE = Path(tempfile.mkdtemp()) / "s.json"
        good = {"/stablecoins?includePrices=true": COINS, "/stablecoincharts/all": _hist(), "/stablecoinprices": _prices()}
        S.refresh(force=True, get=lambda p: good[p])
        d2 = S.refresh(force=True, get=lambda p: [] if "charts" in p else (_ for _ in ()).throw(OSError("down")))
        assert len(d2["hist"]) == 800 and len(d2["coins"]) == 3
    finally:
        S.FILE = real


def test_remark_and_states():
    rm = C.remark(TETHER, 43458.06, 3783.3)
    assert abs(rm["buffer"] - 2.22) < 0.05, rm                                      # 79.5 億 → about 22 億
    v = S.view(_data(drop=0.06, last=0.9988))
    st = C.states(v, rm, TETHER)
    assert st == {"supply": "alert", "peg": "watch", "buffer": "watch"}, st          # peg: dev 0.12 % but rarer than 95 % of days
    al = C.alert_items(v, st, rm)
    assert [a["key"].split(":")[1] for a in al] == ["supply"], al
    rm2 = C.remark(TETHER, 20000, 3000)
    st2 = C.states(v, rm2, TETHER)
    assert st2["buffer"] == "alert" and any("負的" in a["zh"] for a in C.alert_items(v, st2, rm2))
    v3 = S.view(_data(last=0.985))
    assert C.states(v3, rm, TETHER)["peg"] == "alert"


def test_card():
    real_sc, real_c = S.FILE, C.FILE
    try:
        d = _data(drop=0.06)
        S.FILE = Path(tempfile.mkdtemp()) / "s.json"
        S.FILE.write_text(json.dumps(d), encoding="utf-8")
        C.FILE = Path(tempfile.mkdtemp()) / "r.json"
        C.FILE.write_text(json.dumps({"updated": "2026-12-06", "tether": TETHER,
                                      "circle": {"asof": "2026-09-30", "fund": 62.5, "tsy": 2.1, "note": "n", "url": "https://y"}}), encoding="utf-8")

        class M:
            def series(self, t):
                return pd.Series([1.0, {"BTC-USD": 43458.06, "GC=F": 3783.3}[t]], index=pd.to_datetime(["2026-12-05", "2026-12-06"]))

        class E:
            market = M()
        h = C.sec_stablecoins(E())
        assert "一句話看懂" in h and "安全墊" in h and "約 22 億" in h and "整理時間" in h, h[:600]
        assert not any(b in h for b in BANNED)
        stale = (date.today() - date(2026, 9, 30)).days > C.STALE_DAYS
        assert ("待重讀" in h) == stale
    finally:
        S.FILE, C.FILE = real_sc, real_c


def test_real_file_shape():
    if not REAL.exists():
        return
    r = C.load(REAL)
    t = r["tether"]
    assert abs(t["assets"] - t["liab"] - t["buffer"]) < 0.01
    parts = t["bills"] + t["repo"] + t["gold"] + t["btc"] + t["equities"] + t["other"] + t["loans"] + t["bonds"]
    assert abs(parts - t["assets"]) < 0.05, parts                                  # the line items add up to total assets
    assert r["circle"]["url"].startswith("https://www.sec.gov/")


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("stablecoin tests passed")
