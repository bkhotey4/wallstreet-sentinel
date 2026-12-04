"""散戶開戶人數（12-04，待辦 #209）。Run: python -m tests.test_tw_accounts"""
import tempfile
from datetime import date
from pathlib import Path

from wsb.data import tw_accounts as A

FIELDS = ["年齡層", "", "0--19", "20--30", "31--40", "41--50", "51--60", "61以上", "其他(法人)", "總計"]


def _table(total, young=(100, 200)):
    return {"stat": "OK", "fields": FIELDS, "data": [
        ["開戶人數", "男", "1", "1", "1", "1", "1", "1", "-", "6"],
        ["", "合計", f"{young[0]:,}", f"{young[1]:,}", "1", "1", "1", "1", "5", f"{total:,}"],
        ["占率", "", "1%", "1%", "1%", "1%", "1%", "1%", "1%", "100%"]]}


def test_parse():
    v = A.parse(_table(14_863_566))
    assert v["total"] == 14_863_566 and v["ages"]["0--19"] == 100 and v["ages"]["其他(法人)"] == 5
    assert A.parse({"stat": "OK", "fields": FIELDS, "data": []}) is None and A.parse({}) is None


def test_refresh_view_and_card():
    real = (A.FILE, A.SEED)
    try:
        tmp = Path(tempfile.mkdtemp())
        A.FILE, A.SEED = tmp / "c.json", tmp / "s.json"
        tot = {}
        t = 1_000_000
        for y in (2024, 2025, 2026):
            for mo in range(1, 13):
                if (y, mo) <= (2026, 11):
                    t += 300_000 if (y, mo) == (2026, 3) else 40_000
                    tot[f"{y}-{mo:02d}"] = t
        calls = []

        def get(ym):
            calls.append(ym)
            return _table(tot[ym], (t // 10, t // 10)) if ym in tot else {"stat": "OK", "fields": FIELDS, "data": []}
        d = A.refresh(force=True, max_n=100, pause=0, today=date(2026, 12, 4), get=get)
        assert calls[0] == "2026-12" and len(d["m"]) == len(tot)
        calls.clear()
        A.refresh(force=True, max_n=100, pause=0, today=date(2026, 12, 4), get=get)
        assert calls == ["2026-12"]                                  # old empty months are not retried; the newest is
        v = A.view()
        assert v["last"]["ym"] == "2026-11" and v["last"]["new"] == 40_000 and v["max"]["ym"] == "2026-03"
        assert v["y12"] == 11 * 40_000 + 300_000
        from tools import site_twbubble as S
        line, det = S.accounts_section(v)
        assert "散戶新開戶" in line and "退了一大半" in line and "證交所投資人開戶數" in det
        assert S.accounts_section({}) == ("", "")
        assert A.write_seed() >= 24 and A.SEED.exists()
    finally:
        A.FILE, A.SEED = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
