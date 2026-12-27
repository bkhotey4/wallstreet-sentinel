"""台指選擇權隱含機率卡（台股專業判讀分頁，籌碼卡下面；2026-12-19）。計算在 wsb/analytics/txo_implied.py。"""
from __future__ import annotations

from typing import Dict, Optional

from tools.sitekit import card, esc

NOTE = ("怎麼算：期交所每天收盤後公布每個履約價的結算價（一般交易時段）。同一個履約價的買權減賣權，算出市場認定的到期時期貨價和資金成本；"
        "再用價外的買權、賣權反推隱含波動，把整條微笑曲線換算成「到期時加權指數落在哪裡」的機率（Breeden–Litzenberger，和美股那張卡同一套）。"
        "漲跌都從今天的位置算（最近一個到期日的遠期價，等於 13:45 台指期的位置）；遠月的遠期價比較高是資金成本，不是市場看漲。"
        "選擇權價格含保險費（風險中性），大跌的機率通常比實際發生的高一點，這不代表市場一定猜錯。"
        "歷史：加權指數過去 20 年，所有同樣長度（交易日）的區間，結束時漲跌超過該幅度的比例；「波動相近」只看近 20 日波動落在同一個五分位的日子。"
        "到期日遇休市順延、交易日數扣掉證交所休市日。每天記一筆，到期後用加權指數收盤（近似最後結算價）對答案。統計描述，不是投資建議。")


def _p(x: Optional[float]) -> str:
    return "—" if x is None else "<1%" if x < 0.01 else f"{x * 100:.0f}%"


def _md(iso: str) -> str:
    return f"{int(iso[5:7])}/{int(iso[8:10])}"


def _hist(r: Dict, key: str) -> str:
    h = r.get("hist") or {}
    if not h:
        return "—"
    a = (h.get("all") or {}).get(key)
    s = (h.get("same") or {}).get(key)
    return _p(a) + (f'<div class="small muted">波動相近 {_p(s)}</div>' if s is not None else "")


def _read_at(v: Dict) -> str:
    """Fetch time in Taipei from the epoch (12-19 PC: the cloud build's local clock is UTC, so the stored string was 8 h off)."""
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(float(v["ts"]), ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M 台北")
    except (KeyError, TypeError, ValueError):
        return v.get("fetched") or ""


def lead(v: Dict) -> str:
    mo = [r for r in v["show"] if r["kind"] == "月選"]
    r = mo[0] if mo else (v["show"][0] if v["show"] else None)
    if not r:
        return ""
    p = r["p"]
    s = (f'一句話看懂：台指選擇權（{_md(v["day"])} 結算價，台指期位置約 {v["ref"]:,.0f}）押 {_md(r["day"])} 到期（{r["sessions"]} 個交易日）'
         f'跌 ≥5% 的機率 {_p(p["-0.05"])}、漲 ≥5% {_p(p["+0.05"])}；市場 90% 區間 {r["q"]["0.05"]:,.0f}–{r["q"]["0.95"]:,.0f}。')
    h = (r.get("hist") or {}).get("all") or {}
    if h.get("-0.05") is not None:
        s += f'過去 20 年同樣長度的區間，實際跌 ≥5% 的比例 {_p(h["-0.05"])}、漲 ≥5% {_p(h["+0.05"])}。'
    us = v.get("spx30") or {}
    if us.get("p", {}).get("-0.05") is not None:
        s += f'同一段時間美股標普選擇權押跌 ≥5% 的機率是 {_p(us["p"]["-0.05"])}。'
    return s


HEAD = ('<tr><th>契約</th><th class="r">到期（交易日）</th><th class="r">跌 ≥10%</th><th class="r">跌 ≥5%</th><th class="r">漲 ≥5%</th>'
        '<th class="r">漲 ≥10%</th><th class="r">市場 90% 區間</th><th class="r">歷史：跌 ≥5%</th><th class="r">歷史：漲 ≥5%</th><th class="r">下檔偏斜</th></tr>')


def _row(r: Dict) -> str:
    p = r["p"]
    nm = f'{r["code"][:4]}/{r["code"][4:6]}' + (f' {r["code"][6:]}' if len(r["code"]) > 6 else "")
    return (f'<tr><td><b>{esc(nm)}</b> <span class="small muted">{esc(r["kind"])}</span></td><td class="r">{_md(r["day"])}（{r["sessions"]}）</td>'
            f'<td class="r">{_p(p["-0.10"])}</td><td class="r"><b>{_p(p["-0.05"])}</b></td><td class="r"><b>{_p(p["+0.05"])}</b></td><td class="r">{_p(p["+0.10"])}</td>'
            f'<td class="r">{r["q"]["0.05"]:,.0f}–{r["q"]["0.95"]:,.0f}</td><td class="r">{_hist(r, "-0.05")}</td><td class="r">{_hist(r, "+0.05")}</td>'
            f'<td class="r">{r["skew"]:+.1f}</td></tr>')


def cal_block(c: Dict) -> str:
    if not c.get("n"):
        return f'<p class="small muted">對答案：從 2026-12-19 開始每天記錄，第一個契約到期後出現（等待到期 {c.get("pending", 0)} 筆）。</p>'
    return (f'<p class="small"><b>對答案：已到期 {c["n"]} 筆。</b>到期時加權指數落在市場 90% 區間內 {c["in90"]} 筆（應約 {c["n"] * 0.9:.0f}）、'
            f'50% 區間內 {c["in50"]} 筆（應約 {c["n"] * 0.5:.0f}）、低於市場中位數 {c["below_med"]} 筆（應約一半）。連續日子的紀錄會重疊，筆數多了才有意義。</p>')


def _contract_ranges(v):
    from tools import viz as VZ
    rows = []
    for r in v.get("show") or []:
        a, b = r["q"]["0.05"], r["q"]["0.95"]
        if a is None or b is None or a >= b:
            continue
        label = f'{_md(r["day"])} · {r["sessions"]} 日'
        rows.append((label, a, b, 0.65, f'{r["code"]} · {label}|{a:,.0f} – {b:,.0f} 點', ""))
    if not rows:
        return ""
    ref = v["ref"]
    lo, hi = min(ref, min(x[1] for x in rows)), max(ref, max(x[2] for x in rows))
    pad = (hi - lo) * 0.04
    return '<div class="vz-contracts">' + VZ.ranges([{"title": "到期日與市場隱含 90% 區間", "now": ref,
                       "now_txt": f'台指期約 {ref:,.0f}', "now_tip": f'參考點位|{ref:,.0f}',
                       "lo": lo-pad, "hi": hi+pad, "lo_txt": f"{lo-pad:,.0f}", "hi_txt": f"{hi+pad:,.0f}",
                       "rows": rows}]) + "</div>"


def sec_txo(eng=None) -> str:
    try:
        from wsb.analytics import txo_implied as TX
        v = TX.view(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not v or not v.get("show"):
        return ""
    body = f'<p class="rimp big2"><b>{esc(lead(v))}</b></p>'
    body += _contract_ranges(v)
    body += f'<div class="scroll"><table class="mini"><thead>{HEAD}</thead><tbody>{"".join(_row(r) for r in v["show"])}</tbody></table></div>'
    body += ('<p class="small muted">下檔偏斜：同樣價外程度（約 25 delta）的賣權波動率減買權波動率，單位百分點；越大代表跌的保險相對越貴。'
             f'資料：期交所選擇權每日行情 {esc(v["day"])}（讀取 {esc(_read_at(v))}）。</p>')
    body += cal_block(v.get("cal") or {}) + f'<p class="note">{NOTE}</p>'
    return card("台指選擇權隱含機率：市場押加權指數到期會在哪裡", "TAIEX option-implied odds", body, "wide",
                sub="期交所 TXO 結算價換算到期時的機率，跟加權指數 20 年歷史並排，每天記錄、到期對答案")
