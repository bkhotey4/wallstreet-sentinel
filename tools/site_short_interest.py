"""美股放空餘額與軋空名單卡（Gamma／暗池分頁，2026-12-16 使用者選的第 2 項）。資料在 wsb/data/short_interest.py。"""
from __future__ import annotations

from typing import Dict

from tools.sitekit import card, esc, fold_rows

NOTE = ("空單餘額＝結算日那天還被放空、沒有回補的股數（FINRA 每月兩次，結算日約 8 個營業日後公布）。"
        "「回補天數」＝空單股數 ÷ 平均每日成交量，本站自己算（FINRA 檔案最低只顯示 1 天）；"
        "「占流通股」＝空單 ÷ SEC 申報封面的流通股數，查不到流通股的公司空白，不猜。"
        "「軋空候選」＝{sq_rule}：股價如果上漲，空方可能被迫買回而加速上漲，"
        "但放空多也常常是因為基本面真的差，這張表不代表會軋空，也不是買賣建議。和「暗池指數」不同：暗池看的是每天成交裡放空的比例，"
        "這裡看的是累積沒回補的部位。只算普通股與 ADR（SEC 代號清單裡的），不算 Units、票據、特別股。來源：FINRA Equity Short Interest、SEC 公司申報。")


def sq_rule() -> str:
    from wsb.data import short_interest as SI
    return (f"占流通股 {SI.SQ_PCT:g}% 以上而且要 {SI.SQ_DTC:g} 天以上才補得回來、每天成交 {SI.MIN_ADV / 1e4:,.0f} 萬股以上、"
            f"市值 {SI.SQ_MCAP / 1e8:,.0f} 億美元以上")


def _sh(x) -> str:
    if x is None:
        return "—"
    return f"{x / 1e8:,.2f} 億股" if x >= 1e8 else f"{x / 1e4:,.0f} 萬股"


def _f(x, fmt: str) -> str:
    return "—" if x is None else format(x, fmt)


def _row(r: Dict) -> str:
    chg = "—" if r.get("chg") is None else _f(r["chg"], "+.1f") + "%"
    pct = "—" if r.get("pct") is None else _f(r["pct"], ".1f") + "%"
    return (f'<tr><td class="nw"><b>{esc(r["sym"])}</b></td><td class="small">{esc(str(r.get("name") or "")[:40])}</td>'
            f'<td class="r">{_sh(r.get("cur"))}</td><td class="r">{chg}</td><td class="r">{pct}</td>'
            f'<td class="r">{_f(r.get("dtc"), ".1f")}</td></tr>')


HEAD = ('<tr><th>代號</th><th>公司</th><th class="r">空單餘額</th><th class="r">比上期</th><th class="r">占流通股</th>'
        '<th class="r">回補天數</th></tr>')


def lead(v: Dict) -> str:
    s = f"一句話看懂：FINRA {v['settle'][5:].replace('-', '/')} 結算的空單餘額，"
    if v["sq"]:
        top = "、".join(f"{r['sym']}（{r['pct']:.0f}%、{r['dtc']:.0f} 天）" for r in v["sq"][:3])
        s += f"符合軋空候選的有 {len(v['sq'])} 檔，放空比例最高的是 {top}。"
    else:
        s += "沒有公司符合軋空候選的門檻。"
    big = [r for r in v["up"] if (r.get("chg") or 0) >= 15][:3]
    if big:
        s += "大型公司裡空單增加最多的是 " + "、".join(f"{r['sym']}（{r['chg']:+.0f}%）" for r in big) + "。"
    return s


def sec_short_interest(eng=None) -> str:
    try:
        from wsb.data import short_interest as SI
        v = SI.view(SI.load(), SI.tracked_syms())
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    from tools import viz as VZ

    def tip(r: Dict) -> str:
        return (f'{r["sym"]} {str(r.get("name") or "")[:40]}|空單餘額 {_sh(r.get("cur"))}|比上期 {_f(r.get("chg"), "+.1f")}%'
                f'|占流通股 {_f(r.get("pct"), ".1f")}%|回補天數 {_f(r.get("dtc"), ".1f")}')
    sq = [r for r in v["sq"] if r.get("pct") is not None][:10]
    c_sq = VZ.hbars([{"label": f'<b>{esc(r["sym"])}</b>', "v": float(r["pct"]), "kind": "ac",
                      "text": f'<b>{r["pct"]:.0f}%</b> <span class="muted">回補 {_f(r.get("dtc"), ".0f")} 天</span>', "tip": tip(r)} for r in sq]) if sq else ""
    up = [r for r in v["up"] if r.get("chg") is not None][:8]
    c_up = VZ.divbars([(f'<b>{esc(r["sym"])}</b>', float(r["chg"]), tip(r)) for r in up], unit="%", fmt="+.0f", kp="a2", kn="ac") if up else ""
    t_sq = fold_rows([_row(r) for r in v["sq"]], 10, HEAD, "檔") if v["sq"] else ""
    t_up = fold_rows([_row(r) for r in v["up"]], 8, HEAD, "檔") if v["up"] else ""
    n_sq, n_up = len(v["sq"]), len(v["up"])
    body = (f'<p class="rimp big2"><b>{esc(lead(v))}</b></p>'
            + (f'<h3>軋空候選（{sq_rule()}）</h3>'
               + (f'<p class="small muted">橫條＝空單占流通股的比例，前 {len(sq)} 檔。</p>' + c_sq + VZ.fold(f"看全部 {n_sq} 檔的數字表", t_sq) if c_sq else t_sq)
               if v["sq"] else "")
            + ('<h3>大型公司空單增加最多（市值 100 億美元以上）</h3>'
               + (f'<p class="small muted">橫條＝空單餘額比上一期增加的百分比，前 {len(up)} 檔。</p>' + c_up + VZ.fold(f"看全部 {n_up} 檔的數字表", t_up) if c_up else t_up)
               if v["up"] else "")
            + (f'<details><summary>本站追蹤的美股（{len(v["watch"])} 檔，依占流通股排序）</summary>'
               f'{fold_rows([_row(r) for r in v["watch"]], 30, HEAD, "檔")}</details>' if v["watch"] else "")
            + f'<p class="note">{NOTE.format(sq_rule=sq_rule())}</p>')
    return card("美股放空餘額：誰被放空最多、空單在增加還是回補", "US short interest", body, "wide",
                sub="FINRA 每月兩次的空單餘額，自己算回補天數與占流通股比例")
