"""眾議院表決（2026-12-16）：用真實 roll 351（國防授權法案議事規則被否決 197–224）與 362 測解析、主題、推播條件、主線歸類。
Run: PYTHONPATH=. python tests/test_house_votes.py"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wsb.data import house_votes as H  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "samples_1216"
X351 = (FX / "house_roll351.xml").read_text(encoding="utf-8")
X362 = (FX / "house_roll362.xml").read_text(encoding="utf-8")
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]


def test_parse():
    a = H.parse(X351, 2026, 351)
    assert (a["date"], a["time"], a["yea"], a["nay"], a["kind"], a["topic"]) == ("2026-12-10", "15:32", 197, 224, "rule_failed", "國防授權"), a
    assert a["party"]["R"] == [196, 14] and a["party"]["D"] == [0, 210]
    assert "議事規則被否決 197–224" in H.line_zh(a) and "否決否決" not in H.line_zh(a)
    assert "無黨籍 1–0" in H.line_zh(a), H.line_zh(a)                  # 196 + 0 + 1 = 197 (12-16 PC run: totals looked off by one)
    b = H.parse(X362, 2026, 362)
    assert b["kind"] == "passage" and b.get("topic") is None and "需三分之二" in H.line_zh(b), b
    assert H.parse('<xml>Error sanitizing file "roll999.xml"</xml>', 2026, 999) is None and H.parse("", 2026, 1) is None
    assert H.topic("Making further continuing appropriations for fiscal year 2027")["topic"] == "撥款與政府停擺"
    assert "中國與台灣" in H.topic("Taiwan Relations Reinforcement Act")["topic"]
    assert H.topic("Designating the facility of the United States Postal Service") is None


def fake(top: int):
    def f(y, n):
        if n > top:
            return '<xml>Error sanitizing file</xml>'
        return X351.replace("<rollcall-num>351", f"<rollcall-num>{n}")
    return f


def test_refresh_alerts_threads():
    tmp = pathlib.Path(tempfile.mkdtemp())
    old = H.FILE, H.SEED
    H.FILE, H.SEED = tmp / "hv.json", tmp / "seed.json"
    try:
        now = datetime(2026, 12, 11, 9, tzinfo=timezone(timedelta(hours=-5))).timestamp()
        d = H.refresh(force=True, now=now, fetch=fake(351))
        assert len(d["votes"]) == 25 and d["last"]["2026"] == 336, d["last"]
        assert H.alerts(d, now) == []                                 # the first fill never pushes
        d = H.refresh(force=True, now=now + 3600, fetch=fake(353))
        assert d["last"]["2026"] == 353 and len(d["votes"]) == 42, (d["last"], len(d["votes"]))
        al = H.alerts(d, now + 3600)
        assert len(al) == 3 and al[0]["key"] == "house:2026:353" and al[0]["lv"] == 2, al[:1]
        items = H.thread_items(d)
        assert items and items[0]["off"] and items[0]["u"].endswith("roll353.xml"), items[:1]
        from wsb.analytics import threads as T
        assert "us_politics" in T.match(items[0]["t"]), items[0]["t"]
        from tools import site_votes as SV
        h = SV.sec_votes()
        assert "議事規則被否決" in h and "國防授權" in h and "roll353.xml" in h, h[:600]
        assert not any(w in h for w in BANNED), [w for w in BANNED if w in h]
    finally:
        H.FILE, H.SEED = old


if __name__ == "__main__":
    for f in (test_parse, test_refresh_alerts_threads):
        f()
        print("ok", f.__name__)
