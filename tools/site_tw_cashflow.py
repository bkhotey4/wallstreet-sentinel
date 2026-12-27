"""台股現金流體檢：帳上賺錢、現金在流出（台股財報頁；2026-12-06）。

使用者 12/6 問：「網頁上有人整理，台廠伺服器供貨給輝達的，目前現金流轉負」，接著說「要看全部台廠」。
站上原本只有損益表（營收、毛利、淨利），看不出賺到的錢有沒有變成現金。公開資訊觀測站的現金流量表彙總表
（ajax_t163sb20，和損益表彙總一起由電腦端接力進 tw_fin_seed）有全部上市櫃公司的年初至今累計數，
這張卡用同一套規則看每一家：

  賺錢但現金流出＝今年累計淨利 > 0，營業活動現金流 < 0（錢卡在存貨、應收帳款，或預付給供應商）
  和去年同期累計比（第 4 季常有大額收款，所以不和 0 比、也不和上一季比）

只描述財報寫了什麼，不判斷好壞：營業現金流為負在快速擴產時很常見，風險在於訂單放慢時存貨與應收收不回來。"""
from __future__ import annotations

import json
from typing import Dict, List, Optional

from tools.sitekit import T, card, esc, fold_rows

ELEC = ("半導體", "電腦及週邊", "電子零組件", "光電", "通信網路", "電子通路", "資訊服務", "其他電子")
SKIP_IND = ("金融保險",)
BIG_NI = 1e6          # 累計淨利 ≥ 10 億元（千元）才進「大型」名單


def _yq(k: str):
    return int(k.split("Q")[0]), int(k.split("Q")[1])


def rows_of(snaps: Dict, ind: Dict[str, str]) -> Dict:
    """Pure: newest quarter's year-to-date cash flow per company, with the same period a year earlier."""
    keys = sorted((k for k in snaps if any("ocf" in v for v in (snaps[k] or {}).values())), key=_yq, reverse=True)
    if not keys:
        return {}
    k0 = keys[0]
    y, q = _yq(k0)
    ly = snaps.get(f"{y - 1}Q{q}") or {}
    out = []
    for code, c in (snaps.get(k0) or {}).items():
        i = ind.get(code) or "其他"
        if i in SKIP_IND or c.get("ocf") is None or not c.get("rev"):
            continue
        p = ly.get(code) or {}
        out.append({"code": code, "name": c.get("name"), "ind": i, "rev": c["rev"], "ni": c.get("ni"), "ocf": c["ocf"],
                    "icf": c.get("icf"), "fin": c.get("fcf_fin"), "cash": c.get("cash_end"),
                    "ocf_ly": p.get("ocf"), "ni_ly": p.get("ni"), "rev_ly": p.get("rev")})
    return {"q": k0, "ly": f"{y - 1}Q{q}" if ly else None, "rows": out}


def gap(r: Dict) -> bool:
    return (r.get("ni") or 0) > 0 and r["ocf"] < 0


def market(rows: List[Dict], skip: tuple = ()) -> Dict:
    rs = [r for r in rows if r["code"] not in skip]
    both = [r for r in rs if r.get("ocf_ly") is not None and r.get("ni_ly") is not None]
    return {"n": len(rs), "gap": sum(gap(r) for r in rs),
            "gap_ly": sum(1 for r in both if (r["ni_ly"] or 0) > 0 and r["ocf_ly"] < 0), "n_ly": len(both),
            "ocf": sum(r["ocf"] for r in both), "ocf_ly": sum(r["ocf_ly"] for r in both),
            "ni": sum(r["ni"] or 0 for r in both), "ni_ly": sum(r["ni_ly"] or 0 for r in both)}


def industry_table(rows: List[Dict], min_n: int = 8) -> List[Dict]:
    g: Dict[str, Dict] = {}
    for r in rows:
        x = g.setdefault(r["ind"], {"ind": r["ind"], "n": 0, "gap": 0, "ocf": 0.0, "ocf_ly": 0.0, "ni": 0.0, "n_ly": 0})
        x["n"] += 1
        x["gap"] += gap(r)
        if r.get("ocf_ly") is not None:
            x["ocf"] += r["ocf"]
            x["ocf_ly"] += r["ocf_ly"]
            x["n_ly"] += 1
        x["ni"] += r.get("ni") or 0
    out = [x for x in g.values() if x["n"] >= min_n]
    for x in out:
        x["gap_pct"] = x["gap"] / x["n"] * 100
        x["chg"] = x["ocf"] - x["ocf_ly"]
    return sorted(out, key=lambda x: x["chg"])


def _yi(v) -> str:
    """千元 → 億元."""
    return "—" if v is None else f"{v / 1e5:,.0f}"


def lead(m: Dict, mx: Dict, it: List[Dict], q: str) -> str:
    y, n = _yq(q)
    worst = [x for x in it if x["chg"] < 0][:3]
    s = (f"{y + 1911} 年前 {n} 季，全部 {m['n']:,} 家非金融上市櫃公司裡，有 {m['gap']:,} 家帳上賺錢、營業現金卻是流出"
         f"（去年同期 {m['gap_ly']:,} 家）")
    s += (f"；扣掉台積電，淨利是去年同期的 {mx['ni'] / mx['ni_ly']:.1f} 倍，營業現金流卻從 {_yi(mx['ocf_ly'])} 億元"
          f"{'降' if mx['ocf'] < mx['ocf_ly'] else '升'}到 {_yi(mx['ocf'])} 億元" if mx["ni_ly"] > 0 else "")
    if worst:
        s += "；現金流變差最多的產業是" + "、".join(f"{x['ind']}（少 {abs(x['chg']) / 1e5:,.0f} 億）" for x in worst)
    return s + "。"


def _load():
    from wsb.data import tw_chips as C
    try:
        seed = json.loads(C.FIN_SEED.read_text(encoding="utf-8")) if C.FIN_SEED.exists() else {}
    except (OSError, ValueError):
        seed = {}
    try:
        from wsb.config import DATA_DIR
        lists = (json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8")).get("markets") or {}).get("tw") or []
        ind = {r.get("code"): r.get("ind") for r in lists}
    except Exception:  # noqa: BLE001
        ind = {}
    return seed, ind


def sec_tw_cashflow(eng=None) -> str:
    seed, ind = _load()
    v = rows_of(seed.get("snaps") or {}, ind)
    rows = v.get("rows") or []
    if len(rows) < 200:
        return ""
    q = v["q"]
    m, mx = market(rows), market(rows, skip=("2330",))
    it = industry_table(rows)
    irows = [f'<tr><td>{esc(x["ind"])}{" ⚡" if x["ind"] in ELEC else ""}</td><td class="r">{x["n"]}</td>'
             f'<td class="r">{x["gap"]}（{x["gap_pct"]:.0f}%）</td><td class="r">{_yi(x["ocf"])}</td><td class="r">{_yi(x["ocf_ly"])}</td>'
             f'<td class="r">{x["chg"] / 1e5:+,.0f}</td></tr>' for x in it]
    big = sorted([r for r in rows if gap(r) and (r.get("ni") or 0) >= BIG_NI], key=lambda r: r["ocf"])
    crow = []
    for r in big:
        crow.append(f'<tr><td class="nw"><b>{esc(r["name"] or "")}</b> <span class="muted small">{esc(r["code"])}・{esc(r["ind"])}</span></td>'
                    f'<td class="r">{_yi(r["ni"])}</td><td class="r">{_yi(r["ocf"])}</td><td class="r">{_yi(r.get("ocf_ly"))}</td>'
                    f'<td class="r">{_yi(r.get("fin"))}</td><td class="r">{_yi(r.get("cash"))}</td></tr>')
    head = ('<tr><th>公司</th><th class="r" data-vz-unit="億元">淨利</th><th class="r" data-vz-unit="億元">營業現金流</th><th class="r" data-vz-unit="億元">去年同期</th>'
            '<th class="r" data-vz-unit="億元">籌資現金流</th><th class="r" data-vz-unit="億元">期末現金</th></tr>')
    y, n = _yq(q)
    from tools import viz as VZ
    mark = lambda x: esc(x["ind"]) + (" ⚡" if x["ind"] in ELEC else "")   # noqa: E731
    share = sorted(it, key=lambda x: -x["gap_pct"])[:10]
    g_share = VZ.hbars([{"label": mark(x), "v": x["gap_pct"], "kind": "warn", "text": f'{x["gap"]} 家（{x["gap_pct"]:.0f}%）',
                         "tip": f'{x["ind"]}|{x["n"]} 家裡有 {x["gap"]} 家賺錢但現金流出'} for x in share], mx=100, cls_="v-nar")
    worst = [x for x in it if x["chg"] < 0][:10]
    g_chg = VZ.divbars([(mark(x), x["chg"] / 1e5, f'{x["ind"]}|營業現金流 {_yi(x["ocf"])} 億元|去年同期 {_yi(x["ocf_ly"])} 億元') for x in worst],
                       unit=" 億", cls_="v-rn") if worst else ""
    g_big = VZ.divbars([(f'<b>{esc(r["name"] or r["code"])}</b> <span class="muted small">{esc(r["code"])}</span>', r["ocf"] / 1e5,
                         f'{r["name"] or r["code"]}|淨利 {_yi(r["ni"])} 億元|營業現金流 {_yi(r["ocf"])} 億元|籌資現金流 {_yi(r.get("fin"))} 億元',
                         f'<b>{r["ocf"] / 1e5:+,.0f}</b> 億・淨利 {_yi(r["ni"])} 億') for r in big[:12]], unit=" 億", cls_="v-rw2") if big else ""
    charts = ('<div class="vz-two"><div><h4>哪些產業最多公司「賺錢但現金流出」（占該產業家數）</h4>' + g_share + '</div>'
              + ('<div><h4>營業現金流比去年同期少最多的產業（億元）</h4>' + g_chg + '</div>' if g_chg else "") + '</div>'
              + (f'<h4>現金流出最多的 {min(len(big), 12)} 家（累計營業現金流，億元；右邊是同期淨利）</h4>' + g_big if g_big else ""))
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + lead(m, mx, it, q), "")}</b></p>'
            + '<p class="small"><b>這代表什麼</b>：營業現金流是負的，不等於虧錢；通常是出貨快速增加時，錢先卡在存貨、應收帳款或預付款，'
              '公司再靠借錢或增資補上（看「籌資現金流」是不是大額流入）。風險在下一步：如果客戶延後拉貨或付款變慢，'
              '卡住的存貨與應收就收不回來，借來的錢還是要還。所以要一起看：現金流變差的是哪些產業、補洞的錢是不是借來的、期末現金還有多少。'
              '第 4 季常有大額收款（例如鴻海 2025 年第 4 季營業現金流入兩千多億），所以這裡只和去年同期累計比，不和 0 比。</p>'
            + charts
            + VZ.fold(f'各產業的完整數字（{y + 1911} 年前 {n} 季累計，億元；⚡＝電子相關）',
                      fold_rows(irows, 12, '<tr><th>產業</th><th class="r">家數</th><th class="r">賺錢但現金流出</th>'
                                '<th class="r" data-vz-unit="億元">營業現金流</th><th class="r" data-vz-unit="億元">去年同期</th><th class="r" data-vz-unit="億元">變化</th></tr>', "個產業"))
            + f'<details class="sgx"><summary>{T(f"看全部 {len(big)} 家：累計淨利 {BIG_NI / 1e5:g} 億元以上、營業現金卻流出的公司", "Details")}</summary>'
            + fold_rows(crow, 25, head, "家") + '</details>'
            + f'<p class="note">資料：公開資訊觀測站綜合損益表與現金流量表彙總表（全部上市櫃，年初至今累計，千元換算億元；電腦端接力，'
              f'抓取時間 {esc(seed.get("fetched") or "—")}）。不含金融保險業。產業別：證交所、櫃買中心公司基本資料。'
              '「賺錢但現金流出」＝今年累計淨利大於 0、營業活動現金流小於 0。描述現況，不是預測。</p>')
    return card("台股現金流體檢：帳上賺錢、現金在流出", "Taiwan cash-flow check", body, "wide")
