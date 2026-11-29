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


if __name__ == "__main__":
    test_digit_slip_fixed(); test_correct_and_unrelated_left_alone(); test_no_flows_noop(); test_margin_line(); print("ok")
