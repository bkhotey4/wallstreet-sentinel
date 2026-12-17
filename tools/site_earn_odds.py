"""財報前預判（量化）卡（美股財報分頁，財報前瞻下面；2026-12-17，SK 選 A～D 的 D）。計算在 wsb/analytics/earn_odds.py。"""
from __future__ import annotations

from typing import Dict

from tools.sitekit import card, esc, fold_rows

NOTE = ("選擇權預期：公布日之後第一個到期的價平跨式組合 ÷ 股價，等於市場替「公布前收盤 → 公布後第一個收盤」兩天付的波動。"
        "超過預期的機率：這家公司過去幾次（最多 8 次）裡實際波動大過今天選擇權預期的次數，向全站紀錄收縮（全站 20 筆以上才用全站比例，"
        "否則用定價剛好時的約 42%），樣本少的公司不會出現極端數字。上漲機率：過去上漲次數向 50% 收縮；財報方向本來就難猜，數字通常接近 50%。"
        "本站估的波動：選擇權預期 × 這家公司過去實際 ÷ 預期的比例（向全站中位數收縮）。"
        "公布前記一筆、公布後自動對答案；Brier 分數越低越準，跟「一律報同一個比例」比。只含有掛牌選擇權、未來 14 天公布的追蹤池公司。"
        "統計描述，不是預測，也不是買賣建議。")


def _p(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def _row(p: Dict) -> str:
    when = {"before": "盤前", "after": "盤後"}.get(p["time"], "")
    hist = f'{p["n"]} 次：平均 ±{p["avg"]:.1f}%，超過 {p["over_n"]} 次、上漲 {p["ups"]} 次' if p["n"] and p.get("avg") is not None else "沒有紀錄"
    hot = ' class="r" style="font-weight:700"' if p["p_over"] >= 0.55 else ' class="r"'
    return (f'<tr><td class="nw"><b>{esc(p["name"])}</b><div class="small muted">{esc(p["sym"])}</div></td>'
            f'<td class="nw">{esc(p["date"][5:].replace("-", "/"))} {when}</td><td class="r">±{p["mv"]:.1f}%</td>'
            f'<td class="r"><b>±{p["e"]:.1f}%</b></td><td{hot}>{_p(p["p_over"])}</td><td class="r">{_p(p["p_up"])}</td>'
            f'<td class="small">{esc(hist)}</td></tr>')


HEAD = ('<tr><th>公司</th><th>公布</th><th class="r">選擇權預期</th><th class="r">本站估的波動</th><th class="r">超過選擇權預期</th>'
        '<th class="r">上漲機率</th><th>這家公司過去的財報</th></tr>')


def stats_block(st: Dict, prior: Dict) -> str:
    src = (f'全站財報跳空紀錄 {prior["n"]} 筆：實際超過選擇權預期 {prior["over"] * 100:.0f}%、實際 ÷ 預期中位數 {prior["k"]:.2f}。'
           if prior.get("src") == "site" else f'全站財報跳空紀錄 {prior.get("n", 0)} 筆，還不到 20 筆，先用定價剛好時的理論值（超過約 42%、比例 0.85）。')
    if not st.get("n"):
        return f'<p class="small muted">{esc(src)} 對答案：從 2026-12-17 開始記錄，第一批公布後就會出現（等待公布 {st.get("pending", 0)} 家）。</p>'
    good = "比較準" if st["brier_over"] < st["brier_over_base"] else "沒有比較準"
    return (f'<p class="small">{esc(src)} <b>對答案：已公布 {st["n"]} 家。</b>「超過選擇權預期」Brier {st["brier_over"]:.2f}，'
            f'一律報同一個比例 {st["brier_over_base"]:.2f}（{good}）；上漲機率 Brier {st["brier_up"]:.2f}（一律報 50% 是 0.25）；'
            f'本站波動估計平均誤差 {st["mae"]:.1f} 個百分點，直接用選擇權 × 0.85 是 {st["mae_opt"]:.1f}。等待公布 {st.get("pending", 0)} 家。</p>')


def sec_earn_odds(eng) -> str:
    try:
        from wsb.analytics import earn_odds as EO
        v = EO.build(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not v["rows"] and not v["stats"].get("n"):
        return ""
    rows = v["rows"]
    lead = ""
    if rows:
        hot = sorted(rows, key=lambda p: -p["p_over"])[0]
        lead = (f'一句話看懂：未來 14 天有 {len(rows)} 家有選擇權的追蹤公司要公布；最可能跳得比選擇權預期還大的是 {hot["name"]}'
                f'（{hot["date"][5:].replace("-", "/")}，選擇權 ±{hot["mv"]:.1f}%，本站估超過的機率 {_p(hot["p_over"])}）。')
    body = (f'<p class="rimp big2"><b>{esc(lead)}</b></p>' if lead else "") + fold_rows([_row(p) for p in rows], 12, HEAD, "家")
    body += stats_block(v["stats"], v["prior"]) + f'<p class="note">{NOTE}</p>'
    return card("財報前預判（量化）：選擇權定價 vs 這家公司自己的歷史", "Pre-earnings odds", body, "wide",
                sub="每家公司三個數字：會不會跳得比選擇權預期大、上漲機率、本站估的波動；公布後自動對答案")
