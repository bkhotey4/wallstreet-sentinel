"""VIX 期限結構訊號卡（市場溫度分頁「情緒與警報」，VIX 期限結構卡下面；2026-12-19）。計算在 wsb/analytics/vix_signal.py。"""
from __future__ import annotations

from typing import Dict, Optional

from tools.sitekit import card, esc
from wsb.data.freshness import close_word

NOTE = ("怎麼分形狀：VIX（未來 30 天）÷ VIX3M（未來 3 個月）。平常近月比遠月便宜，比值約 0.85–0.95；比值 ≥ 1 叫倒掛（眼前的恐慌比遠期還貴），"
        "< 0.85 代表近月特別便宜、市場很平靜。「21 天內跌 ≥5%」＝之後 21 個交易日裡，標普任何一天收盤比當天低 5% 以上。"
        "連續的日子結果高度重疊，所以「約幾段」是天數 ÷ 21，真正獨立的樣本比天數少很多。"
        "樣本外檢查：把歷史切成前 2/3 和後 1/3 各算一次，兩段都比同一段的全部日子高 1.3 倍以上（或都低到 0.77 倍以下）才算「兩段一致」；"
        "兩段都在 0.85–1.18 倍之間是「兩段都跟平常差不多」；其他情況是「沒有兩段都過門檻」，不拿來下結論。"
        "選擇權押的 VIX：Cboe VIX 選擇權每個到期日用買權減賣權算出的遠期值，等同那天到期的 VIX 期貨價格；它含保險費，通常比之後實際的 VIX 高一點。"
        "每天記一筆「當天這個形狀的歷史比例」（只用當天已經知道結果的資料），21 個交易日後自動對答案。統計描述，不是投資建議。")
HL = ' class="now"'          # tr.now is the site's highlighted-row style (site_entry.CSS)
VERD = {"up": "兩段一致：比平常容易大跌", "down": "兩段一致：比平常少大跌", "same": "兩段都跟平常差不多",
        "mixed": "沒有兩段都過門檻", "few": "天數太少，不判斷"}


def verd(r: Dict) -> str:
    """Verdict text, plus a thin-sample note when either half has fewer than ~10 independent 21-day stretches."""
    from wsb.analytics.vix_signal import FEW_EPS, H
    s = VERD[r["verdict"]]
    thin = min(r.get("n_a", 0), r.get("n_b", 0)) / H
    if r["verdict"] in ("up", "down", "same") and thin < FEW_EPS:
        s += f"（其中一段只有約 {max(1, round(thin))} 段獨立樣本，樣本少）"
    return s


def _after_close(asof: Optional[str], day: str) -> bool:
    """True when the option quote comes from a later US session than the curve's close (12-19 PC: an 08:57 Taipei quote is
    19:57 New York the same evening — nothing has traded since the close, so 'VIX may have moved' misled)."""
    try:
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        ny = datetime.strptime(str(asof), "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/New_York"))
    except (TypeError, ValueError):
        return False
    return ny.date().isoformat() > day and ny.weekday() < 5 and ny.hour * 60 + ny.minute >= 9 * 60 + 30   # a later regular session


def _tpe(asof: Optional[str]) -> str:
    """'2026-12-18 15:52 UTC' → '12/18 23:52 台北'."""
    try:
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        d = datetime.strptime(str(asof), "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Asia/Taipei"))
        return f"{d.month}/{d.day} {d:%H:%M} 台北"
    except (TypeError, ValueError):
        return ""


def _md(iso: str) -> str:
    return f"{int(iso[5:7])}/{int(iso[8:10])}"


def _n(x: Optional[float], d: int = 1, suf: str = "") -> str:
    return "—" if x is None else f"{x:.{d}f}{suf}"


def _h(x: Optional[float], n: int) -> str:
    """A half's share, or 樣本少 when that half has too few days to mean anything."""
    from wsb.analytics.vix_signal import MIN_N
    return "樣本少" if n < MIN_N else _n(x, 0, "%")


def lead(v: Dict) -> str:
    now, row, base = v["now"], v.get("row") or {}, v["base"]
    if not row:
        return f'一句話看懂：今天 VIX÷VIX3M＝{now["r"]:.2f}。'
    s = (f'一句話看懂：{_md(now["date"])} 收盤 VIX {now["vix"]:.1f}、VIX3M {now["vix3m"]:.1f}，比值 {now["r"]:.2f}＝「{row["zh"]}」形狀'
         f'（{v["since"][:4]} 年以來第 {now["pct"]:.0f} 百分位）。過去同樣形狀的 {row["n"]:,} 天（約 {row["eps"]} 段），'
         f'之後 21 個交易日內標普曾跌 ≥5% 的比例 {row["dd"]:.0f}%，全部日子是 {base["dd"]:.0f}%；{verd(row)}。')
    one = v.get("match")
    if one and v.get("hist_vix"):
        s += (f'約 21 個交易日後（{_md(one["day"])} 到期），選擇權押 VIX 約 {one["F"]:.1f}；'
              f'過去同樣形狀 21 個交易日後，VIX 中位數是當時的 {row["vx"]:.2f} 倍（換算約 {v["hist_vix"]:.1f}）。')
    return s


def table(v: Dict) -> str:
    b, ba, bb = v["base"], v["base_a"], v["base_b"]
    head = ('<tr><th>形狀（VIX÷VIX3M）</th><th class="r">天數（約幾段）</th><th class="r">21 天內跌 ≥5%</th>'
            f'<th class="r">前 2/3（到 {esc(v["cut"][:7])}）</th><th class="r">後 1/3</th><th class="r">21 天後上漲比例</th>'
            '<th class="r">報酬中位數</th><th class="r">VIX 變幾倍</th><th>穩定度</th></tr>')
    rows = []
    for r in v["rows"]:
        if not r.get("n"):
            continue
        rng = f'≥ {r["lo"]:.2f}' if r["hi"] > 50 else f'< {r["hi"]:.2f}' if r["lo"] <= 0 else f'{r["lo"]:.2f}–{r["hi"]:.2f}'
        me = r["k"] == v["now"]["b"]
        hl = HL if me else ""
        rows.append(f'<tr{hl}><td><b>{esc(r["zh"])}</b> <span class="small muted">{rng}</span>'
                    f'{" ← 今天" if me else ""}</td><td class="r">{r["n"]:,}（{r["eps"]}）</td><td class="r"><b>{_n(r["dd"], 0, "%")}</b></td>'
                    f'<td class="r">{_h(r["dd_a"], r["n_a"])}</td><td class="r">{_h(r["dd_b"], r["n_b"])}</td><td class="r">{_n(r["up"], 0, "%")}</td>'
                    f'<td class="r">{r["ret"]:+.1f}%</td><td class="r">{r["vx"]:.2f}</td><td class="small">{esc(verd(r))}</td></tr>')
    sh = v.get("short")
    if sh and sh.get("n"):
        me = (v["now"].get("r9") or 0) > 1
        hl = HL if me else ""
        rows.append(f'<tr{hl}><td><b>短天期也倒掛</b> <span class="small muted">VIX9D÷VIX &gt; 1</span>{" ← 今天" if me else ""}</td>'
                    f'<td class="r">{sh["n"]:,}（{sh["eps"]}）</td><td class="r"><b>{_n(sh["dd"], 0, "%")}</b></td><td class="r">{_h(sh["dd_a"], sh["n_a"])}</td>'
                    f'<td class="r">{_h(sh["dd_b"], sh["n_b"])}</td><td class="r">{_n(sh["up"], 0, "%")}</td><td class="r">{sh["ret"]:+.1f}%</td>'
                    f'<td class="r">{sh["vx"]:.2f}</td><td class="small">{esc(verd(sh))}</td></tr>')
    rows.append(f'<tr class="muted"><td>全部日子</td><td class="r">{b["n"]:,}</td><td class="r">{_n(b["dd"], 0, "%")}</td><td class="r">{_n(ba.get("dd"), 0, "%")}</td>'
                f'<td class="r">{_n(bb.get("dd"), 0, "%")}</td><td class="r">{_n(b["up"], 0, "%")}</td><td class="r">{b["ret"]:+.1f}%</td><td class="r">{b["vx"]:.2f}</td><td></td></tr>')
    return f'<div class="scroll"><table class="mini"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>'


def curve(v: Dict) -> str:
    now = v["now"]
    pts = [("VIX9D（9 天）", now.get("vix9d")), ("VIX（30 天）", now["vix"]), ("VIX3M（3 個月）", now["vix3m"]), ("VIX6M（6 個月）", now.get("vix6m"))]
    s = "・".join(f"{a} {b:.1f}" for a, b in pts if b is not None)
    out = f'<p class="small">曲線（{esc(now["date"])} {close_word("^VIX", now["date"])}）：{esc(s)}。</p>'
    if v.get("path"):
        m = v.get("match")
        show = [p for p in v["path"] if p["dte"] <= max(45, m["dte"] if m else 0)][:6] or v["path"][:3]
        fw = "、".join(f'{_md(p["day"])} 到期 {p["F"]:.1f}' for p in show)
        at = _tpe(v.get("path_asof"))
        later = _after_close(v.get("path_asof"), now["date"])
        out += (f'<p class="small">選擇權押的 VIX（每個到期日的遠期值，等同 VIX 期貨）：{esc(fw)}'
                + (f'（報價時間 {esc(at)}' + ("，比上面的收盤晚，VIX 可能已經動了" if later else "") + "）" if at else "") + '。</p>')
    return out


def shape_chart(v: Dict) -> str:
    """12-24 chart: for each curve shape, how often the S&P 500 fell 5% within 21 days (tick = all days), today's shape
    marked; then the curve itself and the VIX the options price for each coming expiry, on one scale."""
    from tools import viz as VZ
    base = v["base"]["dd"]
    its = []
    for r in list(v["rows"]) + ([dict(v["short"], zh="短天期也倒掛", k="_short")] if (v.get("short") or {}).get("n") else []):
        if not r.get("n") or r.get("dd") is None:
            continue
        me = (r["k"] == v["now"]["b"]) if r["k"] != "_short" else (v["now"].get("r9") or 0) > 1
        kind = "dn" if r["dd"] >= base * 1.25 else "up" if r["dd"] <= base * 0.75 else "ac"
        its.append({"label": f'<b>{esc(r["zh"])}</b>' + (" ← 今天" if me else ""), "sub": f'{r["n"]:,} 天', "v": r["dd"], "base": base, "kind": kind,
                    "text": f'<b>{r["dd"]:.0f}%</b><span class="muted small">・全部日子 {base:.0f}%</span>',
                    "tip": f'{r["zh"]}|{r["n"]:,} 天（約 {r["eps"]} 段）|21 天內標普曾跌 5% 以上 {r["dd"]:.0f}%|全部日子 {base:.0f}%|21 天後報酬中位數 {r["ret"]:+.1f}%'})
    out = ""
    if len(its) >= 2:
        out += ('<h4>每種曲線形狀之後 21 個交易日內，標普曾跌 5% 以上的比例（直線＝全部日子）</h4>' + VZ.hbars(its, cls_="v-rw2")
                + VZ.legend([("dn", "box", "比平常多大跌"), ("ac", "box", "差不多"), ("up", "box", "比平常少大跌"), ("mid", "tick", "全部日子")]))
    now = v["now"]
    lv = [(a, b_, "ac") for a, b_ in (("VIX9D（9 天）", now.get("vix9d")), ("VIX（30 天）", now["vix"]), ("VIX3M（3 個月）", now["vix3m"]),
                                      ("VIX6M（6 個月）", now.get("vix6m"))) if b_ is not None]
    m = v.get("match")
    path = [p for p in (v.get("path") or []) if p["dte"] <= max(45, m["dte"] if m else 0)][:6] or (v.get("path") or [])[:3]
    lv += [(f'{_md(p["day"])} 到期', p["F"], "a2") for p in path]
    if len(lv) >= 3:
        bars = [{"label": f"<b>{esc(a)}</b>", "v": x, "kind": k, "text": f"<b>{x:.1f}</b>",
                 "tip": f'{a}|{"現在的曲線" if k == "ac" else "選擇權押的 VIX（遠期值）"} {x:.1f}'} for a, x, k in lv]
        out += ('<h4>現在的 VIX 曲線，和選擇權押的未來 VIX</h4>' + VZ.hbars(bars)
                + VZ.legend([("ac", "box", f'現在的曲線（{now["date"]} {close_word("^VIX", now["date"])}）'), ("a2", "box", "選擇權押的 VIX（每個到期日）")]))
    return out


def score_block(st: Dict) -> str:
    if not st.get("n"):
        return f'<p class="small muted">對答案：從 2026-12-19 開始每天記一筆，滿 21 個交易日後出現第一筆（等待中 {st.get("pending", 0)} 筆）。</p>'
    return (f'<p class="small"><b>對答案：已滿 21 天 {st["n"]} 筆，其中 {st["hits"]} 筆真的跌 ≥5%。</b>當時平均報 {st["p_avg"]:.0f}%；'
            f'Brier {st["brier"]:.3f}，一律報全部日子比例是 {st["brier_base"]:.3f}（越低越準；連續日子高度重疊，筆數多了才有意義）。</p>')


def sec_vix_signal(eng) -> str:
    try:
        from wsb.analytics import vix_signal as VS
        v = VS.view(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    body = (f'<p class="rimp big2"><b>{esc(lead(v))}</b></p>' + shape_chart(v) + curve(v) + table(v) + score_block(v.get("stats") or {})
            + f'<p class="note">{NOTE}</p>')
    return card("VIX 期限結構訊號：曲線形狀之後一個月，標普怎麼走", "VIX term-structure signal", body, "wide",
                sub="四種曲線形狀的歷史結果、前後兩段樣本外檢查、選擇權押的 VIX 路徑，每天記錄、21 天後對答案")
