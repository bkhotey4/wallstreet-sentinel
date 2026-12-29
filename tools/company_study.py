"""Auditable company actions and close-to-close comparisons for the public timeline."""
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import isfinite

DOCUMENTS = ("申報", "公告", "庫藏股")
OPEN = {"tw": "09:00", "us": "09:30", "hk": "09:30", "jp": "09:00"}
PERIODS = (1, 5, 20)
REVISED = re.compile(r"更正|勘誤|訂正|补充公告|補充公告|撤回|澄清|重編|/A\b")
# Only compare numbers with an explicit unit. Dates, form numbers and security codes are excluded.
FIGURE = re.compile(r"(?<![\d.,])([+\-−]?\d+(?:,\d{3})*(?:\.\d+)?)\s*"
                    r"(百分點|%|[萬万千百億亿兆]*(?:股|美元|日圓|港元|円|元)|億|万|萬|亿|shares\b)", re.I)


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def figures(title):
    return [v+u for v, u in FIGURE.findall(normalize(title))]


def fact_list(values):
    # Curated source fields only. Never copy source payloads through the cache.
    allowed = {"買回計畫股數": "股", "計畫最低價": "元", "計畫最高價": "元", "本次買回股數": "股",
               "本次買回總額": "元", "平均買回價": "元", "預計發行股數": "股", "申報持股比例": "%"}
    return [[k, v, u] for k, v, u in values if allowed.get(k) == u and isinstance(v, (int, float))
            and not isinstance(v, bool) and isfinite(v) and v >= 0 and (u != "股" or int(v) == v)]


def buyback_plan(item):
    return fact_list([["買回計畫股數", item.get("shares"), "股"], ["計畫最低價", item.get("lo"), "元"],
                      ["計畫最高價", item.get("hi"), "元"]])


# A correction may itself contain both values. Match unique labels and explicit identical units.
VALUE = re.compile(r"^\s*(?:\(\d+\))?\s*([\u4e00-\u9fff]{2,20})\s*:\s*"
                   r"([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*"
                   r"(仟元|千元|萬元|億元|元|股|%)\s*[。.]?\s*$", re.M)


def changes(values):
    out = []
    for label, old, new, unit in values:
        if (re.fullmatch(r"[\u4e00-\u9fff]{2,20}", label) and re.search("金額|限額|餘額|比率|比例|價|股數|收益|淨利", label)
                and all(re.fullmatch(r"[+-]?\d{1,18}(?:\.\d{1,8})?", v) for v in (old, new))
                and unit in ("仟元", "千元", "萬元", "億元", "元", "股", "%") and float(old) != float(new)):
            out.append([label, old, new, unit])
    return out


def tw_changes(item):
    body = normalize(item.get("desc") or "")
    match = re.search(r"更正前金額/內容/頁次:(.*?)\n\s*8\.更正後金額/內容/頁次:(.*?)(?:\n\s*9\.|$)", body, re.S)
    if not match:
        return []

    def fields(text):
        labels = defaultdict(list)
        for label, amount, unit in VALUE.findall(text):
            labels[label, unit].append(amount.replace(",", ""))
        return {k: a[0] for k, a in labels.items() if len(a) == 1}
    old, new = map(fields, match.groups())
    return changes([[k, v, new[k, u], u] for (k, u), v in old.items() if (k, u) in new])


def tw_facts(item):
    body = normalize(item.get("desc") or "")
    facts = []
    for label, pattern, unit in (
        ("本次買回股數", "本次買回股份數量", "股"), ("本次買回總額", "本次買回股份總金額", "元"),
        ("平均買回價", "本次平均每股買回價格", "元"), ("預計發行股數", "預計發行股數", "股")):
        m = re.search(pattern+r"\s*\("+unit+r"\)\s*:\s*([\d,]+(?:\.\d+)?)\s*(?:$|\n)", body)
        if m and re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", m[1]):
            facts.append([label, float(m[1].replace(",", "")), unit])
    return fact_list(facts)


def action(mk, event):
    """A filing is evidence of its stated step only, never of dilution or linked votes."""
    title = normalize(event["title"])
    has = lambda term: re.search(term, title)
    if event["kind"] == "庫藏股":
        return "股份回購", "買回計畫"
    if mk == "us":
        form = title.split(" · ")[0].removesuffix("/a").upper()
        if form in ("PRE 14A", "PREC14A", "PREM14A", "DEF 14A", "DEFM14A", "DEFA14A", "DFAN14A", "DEFC14A"):
            return "股東表決", "委託書文件"
        if form.startswith(("424B", "S-1", "S-3", "F-1", "F-3", "S-8")):
            return "籌資與轉售", "說明書" if form.startswith("424B") else "登記申報"
        if has("表決結果|投票結果"):
            return "股東表決", "表決結果"
        if has("私募發行|未登記.*發行|未註冊.*發行"):
            return "籌資與轉售", "未登記發行申報"
        if has("13d|13g"):
            return "持股異動", "持股申報"
        if form == "FORM 4":
            return "持股異動", "內部人申報"
        if has("不可再信賴|重編"):
            return "財報與展望", "財報重編通知"
    if mk in ("tw", "hk"):
        compact = re.sub(r"\s+", "", title)
        if re.search(r"資金貸與|資金貸放|背書保證|新增資金貸款|提供擔保|提供担保|贷款担保|财务资助|財務資助", compact):
            return "借貸與保證", "額度或進度公告"
        if re.search(r"認購.{0,20}基金|认购.{0,20}基金|私募基金|理财产品|理財產品|委托理财|委託理財|閒置募集資金|闲置募集资金|"
                     r"參與.{0,36}(?:認購|私募|增資)|放棄認購|對子公司增資|向.{0,18}子公司增资|质押股份延期购回", compact):
            return "投資與認購", "投資相關"
    if has("業績予想|配当予想|財測|財務預測|盈利警告|盈利预警|盈利預警|正面盈利|盈利喜讯|盈警|盈喜"):
        return "財報與展望", ("撤回" if has("撤回|取下げ") else "預測修訂" if has("修正|更正|調整") else "業績提示")
    if has("庫藏股|買回本公司|買回自己|购回|購回|回购|回購|自己株式の取得|自己株式取得|自社株買"):
        if has("終了|完了|執行完畢|实施完毕|完成回購|完成回购"):
            return "股份回購", "回購已結束"
        if has("註銷|注销|消却"):
            return "股份回購", "註銷相關"
        if has("取得状況|取得結果|買回達|買回股份達|達一定標準|達新台幣|回购进展|回购情况|回購進度"):
            return "股份回購", "執行進度"
        if has("決議|通過|決定|取得枠"):
            return "股份回購", "決議公告"
        return "股份回購", "計畫或說明"
    if has("增資(?!金)|增资(?!金)|私募|發行新股|发行(?:[ah]股)?股票|募集资金|配售|配股|认购.*(?:股|债)|供股|新株式発行|第三者割当|新株予約権"):
        if has("代(?:重要)?子公司|代本公司之子公司|代.*子公司"):
            return "籌資與轉售", "投資或代公告"
        if has("募集资金") and not has("发行|配售|配股|供股"):
            return "籌資與轉售", "募集資金用途"
        if has("终止|終止|撤回|失效|中止|取消"):
            return "籌資與轉售", "終止或撤回"
        if has("完成配售|配售完成|變更登記完成|払込完了|払込手続完了|股款收足"):
            return "籌資與轉售", "完成事項"
        if has("提案|擬|建议|建議|拟"):
            return "籌資與轉售", "提案"
        if has("決議|通過|通过|决议"):
            return "籌資與轉售", "決議公告"
        return "籌資與轉售", "相關公告"
    if has("議決権行使結果|投票表决结果|投票表決結果|股東.*決議事項|株主総会.*決議結果"):
        return "股東表決", "決議結果"
    if has("株式分割|株式併合|股份合并|股份合併|股份拆细|股票分割|減資|減少資本"):
        return "股本調整", "相關公告"
    if has("決算短信|年度业绩|中期业绩|季度业绩|季度業績|財務報告|財報|業績発表"):
        return "財報與展望", "財報相關"
    return "其他公告", "文件發布"


def title_key(text):
    return re.sub(r"[\W_]", "", normalize(text))


def evidence(events, mk):
    """Keep all distinct official IDs. Cross-link a correction only for one exact prior title."""
    by_title = defaultdict(list)
    for e in events:
        if e["kind"] not in DOCUMENTS:
            continue
        e["topic"], e["stage"] = action(mk, e)
        by_title[(e["s"], title_key(e["title"]))].append(e)
        if e.get("versions"):
            prev = e["versions"][-1]
            old, new = figures(prev["title"]), figures(e["title"])
            if old != new and old and new:
                e["numbers"] = [old, new]
        for r in e.get("reports", []):
            a, b = normalize(r["title"]), normalize(e["title"])
            if any(a == normalize(v["title"]) for v in e["versions"]):
                continue  # A report quoting the issuer's former version is not an independent conflict.
            if (a != b and figures(a) and figures(b) and figures(a) != figures(b)
                    and title_key(FIGURE.sub(r" \2", a)) == title_key(FIGURE.sub(r" \2", b))):
                e["disputed"] = True
    for e in events:
        if e["kind"] not in DOCUMENTS or not REVISED.search(e["title"]):
            continue
        title = normalize(e["title"])
        refs = re.findall(r"[「『《【“](.{10,205}?)[」』》】”]", title)
        refs.append(re.sub(r"^\s*[(【]?(?:更正|訂正|補充公告|补充公告|澄清|撤回)[)】\s:・]*", "", title))
        candidates = {}
        for ref in refs:
            key = title_key(ref)
            if len(key) < 10 or key == title_key(title):
                continue
            for old in by_title[(e["s"], key)]:
                if old["id"] == e["id"] or old["kind"] != e["kind"]:
                    continue
                if old["date"] < e["date"] or (old["date"] == e["date"] and old["at"] and old["at"] < e["at"]):
                    candidates[old["id"]] = old
        if len(candidates) == 1:
            old = next(iter(candidates.values()))
            e["priorId"] = old["id"]
            old.setdefault("updates", []).append(e["id"])


def reaction(events, stocks, dates, frames, calendar, mk):
    """First complete session after publication. Historical reactions only, no signal or scoring."""
    import numpy as np
    import pandas as pd
    if not dates or not calendar or not stocks:
        return
    days = calendar[:bisect_right(calendar, dates[-1])][-100:]
    if not days or days[-1] != dates[-1]:
        return
    symbols = list(stocks)
    index = {s: i for i, s in enumerate(symbols)}
    groups = defaultdict(list)
    for i, row in enumerate(stocks.values()):
        sector = row.get("ind")
        if sector and sector not in ("港股", "未分類", "其他", "ETF", "美股", "日股", "台股"):
            groups[sector].append(i)

    def matrix(df):
        if df is None or df.empty:
            return np.full((len(symbols), len(days)), np.nan)
        f = df.copy(deep=False)
        f.index = pd.to_datetime(f.index).strftime("%Y-%m-%d")
        return f[~f.index.duplicated(keep="last")].reindex(index=days, columns=symbols).to_numpy(dtype=float).T

    prices, volume = map(matrix, frames)
    valid = np.isfinite(prices) & np.isfinite(volume) & (prices > 0) & (volume > 0)
    # Reject conflicting bases even if the primary source now has a non-zero volume.
    for i, row in enumerate(stocks.values()):
        for d in row.get("basisCheck", {}):
            if d in days:
                valid[i, days.index(d)] = False
    bad = np.pad((~valid).cumsum(axis=1), ((0, 0), (1, 0)))
    cache = {}

    def median(values):
        values = values[np.isfinite(values)]
        return [round(float(np.median(values)), 2) if values.size >= 5 else None, int(values.size)]

    def stats(start, end, s):
        key = start, end
        if key not in cache:
            good = bad[:, end+1] == bad[:, start]
            returns = np.full(len(symbols), np.nan)
            returns[good] = (prices[good, end]/prices[good, start]-1)*100
            cache[key] = returns, median(returns), {}
        values, market, peers = cache[key]
        company = values[index[s]]
        sector = stocks[s].get("ind")
        if sector not in peers:
            peers[sector] = median(values[groups.get(sector, [])])
        return [round(float(company), 2) if np.isfinite(company) else None, *market, *peers[sector]]

    disclosures = defaultdict(list)
    for e in events:
        if e["kind"] in DOCUMENTS:
            disclosures[e["s"]].append(e["date"])
    for stamps in disclosures.values():
        stamps.sort()
    future = calendar[bisect_right(calendar, dates[-1]):]
    sessions = days + future
    for e in events:
        if e["kind"] not in DOCUMENTS or e["date"] < days[0]:
            continue
        s, d = e["s"], e["date"]
        i = bisect_left(sessions, d)
        if i >= len(sessions):
            continue
        if sessions[i] == d and (not e["at"] or e["at"] >= OPEN[mk]):
            i += 1
        if i == 0 or i >= len(sessions):
            continue
        base = i-1
        result = {"start": sessions[i], "base": sessions[base], "post": []}
        e["impact"] = result
        # Prior move ends strictly before the announcement day.
        prior = bisect_left(days, d)-1
        if prior >= 1 and d <= dates[-1]:
            result["before"] = [days[prior], stats(prior-1, prior, s)[0]]
        stamps = disclosures[s]
        for n in PERIODS:
            j = base+n
            line = [sessions[j] if j < len(sessions) else ""]
            if j < len(days):
                others = bisect_right(stamps, days[j])-bisect_left(stamps, d)-1
                line.extend([*stats(base, j, s), max(0, others)])
            result["post"].append(line)


def annotate(events, stocks, dates, frames, calendar, mk):
    evidence(events, mk)
    reaction(events, stocks, dates, frames, calendar, mk)
    docs = [e for e in events if e["kind"] in DOCUMENTS]
    actions = [e for e in docs if e["topic"] != "其他公告"]
    return dict(classified=len(actions), documents=len(docs), issuers=len({e["s"] for e in docs}),
                since=min((e["date"] for e in docs), default=""),
                latest=max((e["date"] for e in docs), default=""),
                symbol=next((e["s"] for e in actions or docs), next(iter(stocks), "")),
                revised=sum(bool(e.get("priorId") or e["versions"]) for e in docs),
                reported=sum(len(e.get("reports", [])) for e in docs),
                disputed=sum(bool(e.get("disputed")) for e in docs),
                measured=[sum(len(p[i]) > 1 and p[i][1] is not None for e in docs
                              if (p := e.get("impact", {}).get("post"))) for i in range(len(PERIODS))])
