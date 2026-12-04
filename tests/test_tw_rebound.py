"""反彈體檢（12-04）。Run: python -m tests.test_tw_rebound"""
from datetime import date, timedelta

from tools import site_tw_rebound as R


def _series():
    """Flat 1000 for 300 days, then three waves: a deep fall + bounce that holds, a shallow fall + bounce that fails, an open one."""
    px = [1000.0] * 300
    px += [1000 - 20 * k for k in range(1, 11)]            # −20% → 800
    px += [800 * 1.012 ** k for k in range(1, 6)]           # +6% in 5 days
    px += [850.0] * 80                                     # holds
    px += [850 - 8 * k for k in range(1, 9)]               # −7.5% → 786
    px += [786 * 1.008 ** k for k in range(1, 6)]           # +4%
    px += [760.0] * 80                                     # breaks the start low → failed bounce
    px += [760 - 12 * k for k in range(1, 9)]              # −12.6% → 664
    px += [664 * 1.01 ** k for k in range(1, 6)]            # open bounce, 0 days of follow-up beyond 3
    px += [700.0] * 3
    d0 = date(2018, 1, 1)
    days = [(d0 + timedelta(days=i)).isoformat() for i in range(len(px))]
    rows = [[d, 1000.0, p] for d, p in zip(days, px)]
    mg = {d: 100.0 + i * 0.01 for i, d in enumerate(days)}
    return rows, mg


def test_events_and_stats():
    rows, mg = _series()
    ev = R.events(rows, mg)
    assert len(ev) >= 3
    held = [e for e in ev if e["done"] and not e["broke"]]
    failed = [e for e in ev if e["broke"]]
    assert held and failed and held[0]["dd"] < -15 and failed[0]["dd"] > -15
    assert not ev[-1]["done"] and ev[-1]["left"] > 0
    st = R.stats(ev)
    assert st["n"] == len([e for e in ev if e["done"]]) and st["fail"] == len(failed)
    assert st["by"]["deep"]["yes"][0] == 0 and st["by"]["deep"]["no"][0] >= 1


def test_card_text():
    rows, mg = _series()
    real = R.stats
    try:
        R.stats = lambda evs: {**real(evs), "n": max(10, real(evs)["n"])}   # the toy series has too few bounces for the 10-sample floor
        h = R.build(rows, mg, ['<p class="small">extra</p>'])
    finally:
        R.stats = real
    assert "還在觀察期" in h and "只能事後確認" in h and "【符合】" in h and "extra" in h and 'id="twrebound"' in h
    for w in ("買進", "賣出", "買點", "目標價", "低估", "高估"):
        assert w not in h, w
    assert R.build(rows[:100], mg) == ""


def test_foreign_flows_line():
    rows, mg = _series()
    ev = R.events(rows, mg)
    inst = {k: {"f": -100.0, "t": 10.0, "d": -5.0} for e in ev for k in e["days5"]}
    ev2 = R.events(rows, mg, inst)
    assert all(e["fx5"] == -500.0 for e in ev2) and R.stats(ev2)["by"]["fsell"]["yes"][1] == len([e for e in ev2 if e["done"]])
    real = R.stats
    try:
        R.stats = lambda evs: {**real(evs), "n": max(10, real(evs)["n"])}
        h = R.build(rows, mg, None, inst)
    finally:
        R.stats = real
    assert "這波反彈誰在買" in h and "三大法人以外的錢" in h and "外資 -500 億元" in h


def test_alert_items():
    rows, mg = _series()
    assert R.alert_items(rows, mg, recent=1) == []                      # the open bounce began more than 1 day ago
    items = R.alert_items(rows, mg, recent=10)
    assert [x["key"].split(":")[1] for x in items] == ["start"] and items[0]["lv"] == "watch" and items[0]["tab"] == "taiwan"
    cut = rows + [["2019-12-31", 1000.0, 600.0]]                       # next day closes below the start → alert
    items = R.alert_items(cut, mg, recent=1)
    assert items and items[0]["lv"] == "alert" and "跌破起點" in items[0]["zh"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
