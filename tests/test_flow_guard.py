from tools import flow_guard as FG

FLOWS = [{"date": "2026-11-18", "foreign": -765.6}, {"date": "2026-11-17", "foreign": -120.3}]


def test_digit_slip_fixed():
    out = FG.fix("台股：外資賣超 76.5 億元、期貨空單創新高", FLOWS)
    assert "765.6 億" in out and FG.TAG in out


def test_correct_and_unrelated_left_alone():
    s = "外資賣超 765.6 億；外資買超 300 億；營收約 76.5 億歐元"
    assert FG.fix(s, FLOWS) == s


def test_no_flows_noop():
    assert FG.fix("外資賣超 76.5 億", []) == "外資賣超 76.5 億"


def test_margin_line():
    """11-25: a hand-written edition said 追繳線 130% a day after it dropped to 120%."""
    got = FG.fix_margin("融資戶跌破追繳線 130% 就要補錢", 120)
    assert "追繳線 120%" in got and FG.TAG_M in got
    assert FG.fix_margin("追繳線維持率 120% 已生效", 120) == "追繳線維持率 120% 已生效"               # right value
    for hist in ("追繳線由 130% 降到 120%", "追繳線從130%調降", "追繳線 130% 降到 120% 後"):            # history, not a claim
        assert FG.fix_margin(hist, 120) == hist, hist
    assert FG.fix_margin("追繳線 130%", 130) == "追繳線 130%"                                         # an older edition's day
    assert FG.fix_margin("追繳線 166%", 120) == "追繳線 166%"                                         # not a rule value
    assert FG.fix_margin("大盤維持率 130%", 120) == "大盤維持率 130%"                                 # not the line
    assert FG.fix_margin("", 120) == "" and FG.fix_margin("追繳線 130%", None) == "追繳線 130%"


def test_first_print_of_the_day():
    """12-27: the weekly deck quoted the afternoon print of 12/24 after the exchange had revised it."""
    fin = {"2026-12-24": {"trust": -49.9, "total": 223.8}, "2026-12-23": {"trust": -95.1, "total": -49.5}}
    got = FG.fix_day("<li>12/24 三大法人合計買超 246.59 億元，其中外資 252.99 億、投信賣超 27.09 億；成交值</li>", fin)
    assert "買超 223.8 億元（依" in got and "投信賣超 49.9 億" in got and got.count(FG.TAG_D) == 2 and "252.99" in got
    assert "49.9 億" in FG.fix_day("2026-12-24 投信賣超 27.09 億", fin)
    for same in ("12/24 三大法人合計買超 223.79 億、投信賣超 49.90 億",                 # right
                 "12/22～12/24 投信賣超 165.61 億", "12/24 為止三天合計投信賣超 165.61 億",       # ranges
                 "12/24 投信賣超從 27.09 億改為 49.90 億", "12/24 修正後投信賣超 27.09 億",     # tells the revision
                 "投信賣超 27.09 億", "12/18 投信賣超 27.09 億", "12/24 投信買超 27.09 億",       # no day / unknown day / other direction
                 "12/24 收紅。投信賣超 27.09 億"):
        assert FG.fix_day(same, fin) == same, same
    assert FG.fix_day("12/24 投信賣超 27.09 億", {}) == "12/24 投信賣超 27.09 億"


if __name__ == "__main__":
    test_digit_slip_fixed(); test_correct_and_unrelated_left_alone(); test_no_flows_noop(); test_margin_line(); test_first_print_of_the_day(); print("ok")
