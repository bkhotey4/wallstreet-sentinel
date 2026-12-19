"""輝達依賴地圖（2026-12-06）。

12/4 輝達交了延遲申報通知（獨立調查、重大內控缺失、出口管制審查、重新檢查台灣的受管制產品出貨），站上的置頂和主線
當天就寫了；但和 OpenAI 那次一樣，站上沒有一張表說「輝達出事，哪些公司被拖到、綁多深」，尤其是台灣。這張卡只放各公司交給
SEC 的原文（research_feed/nvda_links.json，Claude 逐家讀過才放上來），分兩半：輝達自己對外綁了什麼（客戶集中、採購承諾、
擔保、投資），以及哪些公司的營收或供貨綁在輝達身上。每天檢查：輝達交了比 self_filed 更新的 10-Q／10-K，上半段標待重讀；
其他公司交了新財報，該列標待重讀（沿用 site_openai_links 的檢查）。"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from tools import site_openai_links as SOL
from tools.sitekit import T, card, esc

FILE = Path(__file__).resolve().parents[1] / "research_feed" / "nvda_links.json"
NVDA_CIK = 1045810


def _a(url: str, label: str) -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>'


def checked_ts(d: Dict):
    """Same rule as the OpenAI map, plus NVIDIA's own half (self_filed)."""
    return SOL.checked_ts(d, {NVDA_CIK: d.get("self_filed") or ""})


def lead(d: Dict) -> str:
    it = [x for x in d.get("items") or [] if x.get("depth") == 1]
    if not it:
        return ""
    return (f"輝達出事，最先被拖到的是{'、'.join(x['zh'] for x in it)}：它們的供貨或營收直接綁在輝達身上；"
            "輝達自己則替客戶擔保了上千億美元、對供應商答應了更多的採購。調查會不會拖累出貨，要看它補交的季報怎麼寫。")


def sec_nvda_links(eng=None) -> str:
    d = SOL.load(FILE)
    items, self_ = d.get("items") or [], d.get("self") or []
    if len(items) < 3 or not self_:
        return ""
    ciks = sorted({int(x["cik"]) for x in items if x.get("cik")} | {NVDA_CIK})
    try:
        latest = SOL.latest_periodic(ciks)
    except Exception:  # noqa: BLE001
        latest = {}
    st = SOL.stale(items, latest)
    nv_new = latest.get(str(NVDA_CIK), "")
    nv_flag = (f'<p class="small"><b>⚠️ 輝達 {esc(nv_new)} 交了新財報，下面輝達自己的數字待重讀</b></p>'
               if nv_new and nv_new > str(d.get("self_filed") or "9999") else "")
    now = d.get("now") or {}
    head = (f'<p class="small"><b>現在發生什麼</b>（{esc(now.get("date", ""))}，{_a(now.get("url", ""), "原文")}）：{esc(now.get("text", ""))}</p>'
            if now.get("text") else "")
    srows = "".join(f'<tr><td class="nw"><b>{esc(x["k"])}</b></td><td>{esc(x["v"])}</td>'
                    f'<td class="small nw">{_a(x["url"], x["src"])}</td></tr>' for x in self_)
    rows = []
    for x in items:
        flag = (f'<div class="small"><b>⚠️ {esc(x["zh"])} {esc(st[x["sym"]])} 交了新財報，這列待重讀</b></div>' if x["sym"] in st else "")
        src = _a(x["url"], x["form"]) + (f'、{_a(x["url2"], "另一份")}' if x.get("url2") else "")
        rows.append(f'<tr><td class="nw"><b>{esc(x["zh"])}</b> <span class="muted small">{esc(x["sym"])}</span>'
                    f'<div class="small muted">{esc(x["role"])}・{SOL.DEPTH.get(x.get("depth"), "")}</div></td>'
                    f'<td>{esc(x["what"])}<div class="small"><b>如果輝達出事</b>：{esc(x["if"])}</div>{flag}</td>'
                    f'<td class="small nw">{src}<br>{esc(x.get("filed") or "")}</td></tr>')
    chain = ('<p class="small"><b>壓力會怎麼傳</b>：調查或出口管制審查 → 輝達出貨變慢或要補文件（台灣的受管制產品出貨正在重新檢查）→ '
             '總部在台灣的客戶（代工廠等）拿不到晶片 → 等著上線的雲端業者（CoreWeave 這類靠舉債買 GPU 的最敏感）收入晚到 → '
             '回頭影響輝達自己擔保和投資的那些客戶。另一條路是會計：季報如果要重編，市場先看的是營收認列和客戶付款條件'
             '（輝達寫明對部分客戶給到 90 天到一年的付款期）。</p>'
             '<p class="small"><b>和 OpenAI 的關係</b>：1,050 億美元的擔保是替 OpenAI 的俄亥俄機房租約做的，'
             '所以 OpenAI 付不付得出租金，和輝達自己的風險是連在一起的（看同一頁的 OpenAI 依賴地圖）。</p>')
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + lead(d), "")}</b></p>' + head + nv_flag
            + '<h4>輝達自己對外綁了什麼</h4>'
            + f'<div class="scroll"><table class="mini"><tbody>{srows}</tbody></table></div>'
            + '<h4>誰綁在輝達身上</h4>'
            + f'<div class="scroll"><table class="mini"><thead><tr><th>公司</th><th>官方文件寫了什麼</th><th>出處</th></tr></thead>'
              f'<tbody>{"".join(rows)}</tbody></table></div>'
            + f'<details class="sgx"><summary>{T("看壓力怎麼傳、這張表的限制", "Details")}</summary>' + chain
            + '<p class="small"><b>限制</b>：輝達、台積電、美超微都不寫大客戶或大供應商的名字，表上只寫文件真的寫了的；'
              '鴻海、廣達、緯創等台灣代工廠和 SK 海力士、三星不交 SEC 文件，所以只能用輝達揭露的「台灣總部客戶」合計數；'
              '擔保是上限，要客戶違約才要付。</p></details>'
            + f'<p class="note">只放各公司交給美國 SEC 的原文（10-Q、10-K、20-F、延遲申報通知、財務長說明）寫了什麼，不估算。'
              f'每天檢查各公司有沒有交更新的 10-Q／10-K，有的話標 ⚠️ 待重讀。整理時間：{esc(d.get("updated", ""))}。描述現況，不是預測。</p>')
    return card("輝達依賴地圖：輝達出事，誰會被拖到", "NVIDIA dependency map", body, "wide")
