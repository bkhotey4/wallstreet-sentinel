"""證券劃撥存款（12-28，央行月表）。Run: python -m tests.test_tw_broker_cash"""
import io
import tempfile
import zipfile
from pathlib import Path

from wsb.data import tw_broker_cash as C


def _cell(v):
    return (f'<table:table-cell office:value-type="float" office:value="{v}"><text:p>{v:,.0f}</text:p></table:table-cell>' if isinstance(v, (int, float))
            else f'<table:table-cell office:value-type="string"><text:p>{v}</text:p></table:table-cell>')


def _ods(rows):
    x = "<office:document-content>" + "".join('<table:table-row table:style-name="r">' + "".join(_cell(c) for c in r) + "</table:table-row>" for r in rows) + "</office:document-content>"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("content.xml", x)
    return b.getvalue()


def _table(n=431):
    out, avg = [["年月", "餘額"]], 1000.0
    for i in range(n):
        y, mo = 80 + i // 12, i % 12 + 1
        new = avg * (0.86 if i == n - 1 or (i % 40 == 39) else 1.01)
        out.append([f"{y}/{mo}" if y == 99 else f"{y}/{mo:02d}", new, new - avg, new, round(new - avg, 1), 0.5, new * 0.15, 100.0, 4000.0 + i * 10])
        avg = new
    return out


def _get(ods):
    pages = {C.PAGE: b"<script>location.href='/tw/cp-974-104914-490d9-1.html';</script>",
             C.BASE + "/tw/cp-974-104914-490d9-1.html": '<a href="/tw/dl-1-aa.html" title="x"><span>ODS</span></a><a href="/tw/dl-2-bb.html">PDF</a>'.encode(),
             C.BASE + "/tw/dl-1-aa.html": ods}
    return lambda u: pages[u]


def test_parse():
    rows = C.parse(_ods(_table()))
    assert len(rows) == 431 and min(rows) == "1991-01" and max(rows) == "2026-11" and "2010-01" in rows     # 「99/1」 is January 2010
    assert C.parse(b"<html>") == {} and C.parse(_ods([["80/01", 1837.0, "—"]])) == {}


def test_refresh_keeps_last_good_and_rejects_holes():
    real = (C.FILE, C.SEED)
    try:
        t = Path(tempfile.mkdtemp())
        C.FILE, C.SEED = t / "c.json", t / "s.json"
        d = C.refresh(True, _get(_ods(_table())), now=1000.0)
        assert max(d["m"]) == "2026-11" and d["ts"] == 1000.0 and C.write_seed() == "2026-11"
        tb = _table()
        for bad in (_ods(tb[:200] + tb[201:]), _ods(tb[:50]), b"blocked"):               # a hole, a stub, not a file
            d = C.refresh(True, _get(bad), now=9e4)
            assert len(d["m"]) == 431 and d["ts"] == 1000.0                             # same copy, old read time
        C.SEED.unlink()
        C.FILE.write_text('{"m": {"2026-11": {}}}', encoding="utf-8")
        assert C.write_seed() == "" and not C.SEED.exists()
    finally:
        C.FILE, C.SEED = real


def test_view_and_card():
    v = C.view({"m": C.parse(_ods(_table()))})
    assert v["ym"] == "2026-11" and round(v["pct"], 1) == -14.0 and v["biggest"] and v["ahead"][3]["n"] == 10
    from tools import site_twbubble as S
    line, det = S.cash_section(v)
    assert "11 月平均" in line and "金額最大的單月減少" in line and "接手的錢都比較薄" in line
    assert "3 個月後中位數" in det and "不是預測" in det and "中央銀行證券劃撥存款月表" in det and "不全是散戶的錢" in det
    assert S.cash_section({}) == ("", "") and C.view({"m": {}}) == {}
    from tools import site_stamp as ST
    assert "twcash" in ST.SOURCES and "twcash" in ST.CARD["sec_tw_bubble"]


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok test_tw_broker_cash")
