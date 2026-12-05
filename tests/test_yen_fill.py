"""12-05: FRED DEXJPUS stopped at 11-23; Yahoo JPY=X fills only the days after FRED's last date."""
from wsb.data import transmission as TRM


def main() -> None:
    fred = {"2026-11-20": 158.76, "2026-11-23": 159.28}
    yh = {"2026-11-23": 159.5, "2026-11-24": 156.1, "2026-11-28": 155.0,   # 11-28 = Saturday
          "2026-12-04": 150.2, "2026-12-05": 149.0}                         # 12-05 = today, still moving
    fill = TRM.jpy_fill(fred, yh, today="2026-12-05")
    assert fill == {"2026-11-24": 156.1, "2026-12-04": 150.2}, fill
    s = TRM.jpy_series({"jpy": fred, "jpy_fill": fill})
    assert s["2026-11-23"] == 159.28 and max(s) == "2026-12-04", s
    # once FRED catches up, its own number wins and the fill adds nothing older
    fred2 = dict(fred, **{"2026-12-04": 150.0})
    s2 = TRM.jpy_series({"jpy": fred2, "jpy_fill": fill})
    assert s2["2026-12-04"] == 150.0 and "2026-11-24" not in s2, s2
    print("test_yen_fill ok")


if __name__ == "__main__":
    main()
