"""台指選擇權各履約價未平倉與最大痛點（2026-12-14）：只取 TXO 一般時段最近月契約、結算日、最大痛點算法、籌碼頁那段話不用禁用詞。"""
from __future__ import annotations

import pathlib
import sys
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import tw_opt_strikes as O  # noqa: E402

BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "何時放棄", "加碼參考區", "進場參考區", "精選池"]


def r(month, k, cp, oi, contract="TXO", sess="一般", day="20261211"):
    return {"Date": day, "Contract": contract, "ContractMonth(Week)": month, "StrikePrice": str(k), "CallPut": cp,
            "OpenInterest": str(oi), "TradingSession": sess}


def main():
    assert O.settle_day("202612") == date(2026, 12, 16), O.settle_day("202612")
    assert O.settle_day("202701") == date(2027, 1, 20), O.settle_day("202701")
    rows = [r("202612", 27000, "買權", 100), r("202612", 27000, "賣權", 5000),
            r("202612", 28000, "買權", 3000), r("202612", 28000, "賣權", 3000),
            r("202612", 29000, "買權", 8000), r("202612", 29000, "賣權", 50),
            r("202612", 29000, "買權", 99999, sess="盤後"),          # after-hours session: ignored
            r("202612W3", 28000, "買權", 99999),                     # weekly: ignored
            r("202701", 30000, "買權", 99999),                       # next month: ignored
            r("202612", 28000, "買權", 99999, contract="TEO")]       # other contract: ignored
    p = O.parse(rows)
    assert p["day"] == "2026-12-11" and p["contract"] == "202612" and p["settle"] == "2026-12-16", p
    assert p["strikes"] == [[27000.0, 100.0, 5000.0], [28000.0, 3000.0, 3000.0], [29000.0, 8000.0, 50.0]], p
    # owed at 27000: calls 0; puts 0 → but calls at 28000/29000 are out; puts at 28000 (1000*3000) + 29000 (2000*50) = 3.1M
    # owed at 28000: calls 1000*100=0.1M; puts 1000*50=0.05M → 0.15M (smallest)
    # owed at 29000: calls 2000*100 + 1000*3000 = 3.2M
    assert O.max_pain(p["strikes"]) == 28000.0, O.max_pain(p["strikes"])
    v = O.view(p)
    assert v["call_k"] == 29000.0 and v["put_k"] == 27000.0 and v["c_tot"] == 11100.0 and v["p_tot"] == 8050.0, v
    s = O.line(v)
    assert "28,000 點" in s and "12/16 結算" in s and "12/11 收盤" in s and "不是預測" in s, s
    assert not any(b in s for b in BANNED), s
    assert O.parse([]) is None and O.line(None) == "" and O.view({"strikes": []}) is None
    print("ok test_tw_opt_strikes")


if __name__ == "__main__":
    main()
