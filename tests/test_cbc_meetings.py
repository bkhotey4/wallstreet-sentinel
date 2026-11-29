"""央行理監事會官方預定日期（2026-11-29）：新聞稿列表找標題、公告內文讀日期、找不到就回推算。"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import cbc_meetings as C  # noqa: E402

NOTICE = ("<div>中央銀行新聞稿 114年12月18日發布 (114)新聞發布第213號 115年中央銀行理監事聯席會議預定日期 "
          "茲預定本行115年理監事聯席會議日期如下：<br>115年3月19日<br>115年6月18日<br>115年9月17日<br>115年12月17日<br>"
          "並將於會後舉行新聞記者會。</div>")
LIST = ('<a href="/tw/cp-302-195236-07b35-1.html" title="115年10月存款不足退票概況">x</a>'
        '<a href="/tw/cp-302-199999-aaaaa-1.html" title="116年中央銀行理監事聯席會議預定日期">y</a>')
NOTICE116 = "茲預定本行116年理監事聯席會議日期如下： 116年3月18日 116年6月17日 116年9月16日 116年12月16日 並將於會後"


def main():
    assert C.parse_notice(NOTICE, "115") == ["2026-03-19", "2026-06-18", "2026-09-17", "2026-12-17"]
    assert C.parse_notice("沒有日期", "115") == []
    assert C.parse_list(LIST) == {"116": "https://www.cbc.gov.tw/tw/cp-302-199999-aaaaa-1.html"}
    C.FILE = pathlib.Path(tempfile.mkdtemp()) / "m.json"

    def fake(url):
        if "lp-302" in url:
            return LIST
        return NOTICE116 if "199999" in url else NOTICE
    st = C.refresh(force=True, get=fake)
    assert sorted(st["years"]) == ["115", "116"], st
    assert C.next_meeting(st, date(2026, 11, 30))["date"] == "2026-12-17"
    assert C.next_meeting(st, date(2026, 12, 18))["date"] == "2027-03-18"
    assert C.next_meeting(st, date(2028, 1, 1)) is None
    # the calendar: official date when known, rule otherwise
    from wsb.analytics import twmacro as TM
    real = C.refresh
    try:
        C.refresh = lambda *a, **k: st
        row = next(r for r in TM.calendar_rows({}, date(2026, 12, 18)) if r["zh"].startswith("央行理監事會"))
        assert row["when"] == date(2027, 3, 18) and row["approx"] is False and row["when_zh"] == "03-18", row
        C.refresh = lambda *a, **k: {}
        row = next(r for r in TM.calendar_rows({}, date(2026, 12, 18)) if r["zh"].startswith("央行理監事會"))
        assert row["when"] == date(2027, 3, 18) and row["approx"] is True and row["when_zh"] == "約 03-18", row   # 3rd Thursday
    finally:
        C.refresh = real
    # upcoming.json Taiwan items: the meeting (date only) + 台灣 50 自辦法說 in the window; forums and other codes left out
    from datetime import datetime
    from tools import site_events as E
    irs = {"rows": [{"code": "2881", "name": "富邦金", "date": "2026-12-02", "time": "14:30", "kind": "自辦法說", "place": "網路直播"},
                    {"code": "2330", "name": "台積電", "date": "2026-11-30", "time": "23:55", "kind": "券商論壇", "place": "Phoenix"},
                    {"code": "1451", "name": "年興", "date": "2026-12-01", "time": "16:00", "kind": "自辦法說", "place": "x"},
                    {"code": "2884", "name": "玉山金", "date": "2027-01-20", "time": "11:00", "kind": "自辦法說", "place": "x"}]}
    now = datetime(2026, 11, 29, 23, 0, tzinfo=E.TPE)
    it = E.tw_items(now, 21, irs=irs, cbc=st, tw50={"2881", "2330", "2884"})
    assert [(x["kind"], x.get("sym") or x.get("key"), x["tpe"]) for x in it] == [
        ("tw_macro", "cbc", "2026-12-17 23:59"), ("tw_conf", "2881", "2026-12-02 14:30")], it
    assert it[0]["date_only"] and it[1]["et"] == "2026-12-02 01:30"
    assert E.tw_items(now, 7, irs=irs, cbc=st, tw50=set()) == []                     # 12/17 is beyond 7 days
    print("test_cbc_meetings ok")


if __name__ == "__main__":
    main()
