"""國會重要表決卡（新聞日曆分頁，2026-12-16 使用者選的第 3 項）。資料在 wsb/data/house_votes.py；當天漲跌沿用聯邦公報卡的算法。"""
from __future__ import annotations

from datetime import timedelta

import pandas as pd

from tools.sitekit import T, card, esc, fold_rows, tpe_today

RECENT = 30
NOTE = ("來源：眾議院書記官官方表決紀錄（clerk.house.gov 每一筆表決的 XML），每小時讀一次新的序號。"
        "主題是用英文說明的關鍵字對出來的（例如 appropriation＝撥款、tariff＝關稅），不是讀過法案全文的判斷；沒有主題的程序表決"
        "（例如命名郵局）只算在總數裡。「議事規則」是讓法案能上院會辯論的程序表決：多數黨自己的議事規則被否決很少見，代表黨內分裂、法案卡住。"
        "「需三分之二」是快速程序（暫停議事規則），不到三分之二就不通過，但之後還可以走一般程序。"
        "參議院官方表決檔目前擋自動讀取（回 403），沒有繞過，所以這裡只有眾議院；參議院的重要表決仍會出現在即時新聞。"
        "「當天最先會動的資產」用表決當天的收盤，遇休市用下一個交易日；同一天常有其他消息，漲跌不一定是表決造成的。")


def lead(votes, recent) -> str:
    mk = [v for v in recent if v.get("topic")]
    s = f"一句話看懂：過去 {RECENT} 天眾議院記名表決 {len(recent)} 次，其中 {len(mk)} 次和市場主題有關"
    if mk:
        tops = {}
        for v in mk:
            for t in str(v["topic"]).split("、"):
                tops[t] = tops.get(t, 0) + 1
        s += "（" + "、".join(f"{k} {n} 次" for k, n in sorted(tops.items(), key=lambda kv: -kv[1])[:5]) + "）"
    s += "。"
    rf = [v for v in recent if v.get("kind") == "rule_failed"]
    if rf:
        v = rf[0]
        s += f"注意：{v['date'][5:].replace('-', '/')} 議事規則被否決 {v['yea']}–{v['nay']}（{v.get('topic') or '程序'}），相關法案卡住。"
    return s


def sec_votes(eng=None) -> str:
    try:
        from wsb.data import house_votes as HV
        votes = HV.load().get("votes") or []
    except Exception:  # noqa: BLE001
        return ""
    if not votes:
        return ""
    cut = (tpe_today() - timedelta(days=RECENT)).isoformat()
    recent = [v for v in votes if v.get("date", "") >= cut]
    try:
        from tools.site_fedreg import _mv, day_move
    except Exception:  # noqa: BLE001
        _mv = day_move = None
    px = {}

    def series(sym):
        if sym not in px:
            try:
                px[sym] = eng.market.series(sym)
            except Exception:  # noqa: BLE001
                px[sym] = pd.Series(dtype=float)
        return px[sym]
    desk = []
    try:                                           # 12-24: what happened to the passed bills after the vote (official status file)
        from datetime import datetime
        from wsb.data import bill_watch as BW
        et_day = datetime.now(BW.ET).date()
        for b in BW.load()["bills"].values():
            desk.append(f'<li><a href="{esc(b["page"])}" target="_blank" rel="noopener">{esc(BW.line_zh(b, et_day))}</a></li>')
        if desk:
            desk = [f'<p class="small"><b>{T("通過之後走到哪裡", "Where the passed bills are now")}</b></p><ul class="small">'] + desk + [
                f'</ul><p class="note">{esc(BW.RULE_ZH)}。</p>']
    except Exception:  # noqa: BLE001
        desk = []
    rows = []
    for v in [v for v in votes if v.get("topic")]:
        mv = "—"
        if v.get("sym") and _mv and eng is not None:
            try:
                mv = _mv(day_move(series(v["sym"]), v["date"], roll=True), v["sym_zh"])
            except Exception:  # noqa: BLE001
                mv = "—"
        flag = "🔴 " if v.get("kind") == "rule_failed" else ""
        rows.append(f'<tr><td class="nw">{esc(v["date"][5:])} {esc(v.get("time", ""))}</td>'
                    f'<td>{flag}<a href="{esc(v["url"])}" target="_blank" rel="noopener">{esc(HV.line_zh(v))}</a>'
                    f'<div class="small muted">{esc(str(v.get("desc") or "")[:260])}</div></td>'
                    f'<td class="small">{esc(v.get("topic") or "")}</td><td class="small">{esc(mv)}</td></tr>')
    head = (f'<tr><th>{T("日期（美東）", "Date (ET)")}</th><th>{T("表決", "Vote")}</th><th>{T("主題", "Topic")}</th>'
            f'<th>{T("當天最先會動的資產", "First-moving asset that day")}</th></tr>')
    body = (f'<p class="rimp big2"><b>{esc(lead(votes, recent))}</b></p>' + "".join(desk)
            + (fold_rows(rows, 12, head, "次") if rows else '<p class="muted">最近沒有和市場主題有關的表決。</p>')
            + f'<p class="note">{NOTE}</p>')
    return card("國會重要表決：眾議院對撥款、關稅、晶片、國防怎麼投", "US House roll-call votes", body, "wide",
                sub="眾議院官方表決紀錄，自動對到市場主題；議事規則被否決會標紅")
