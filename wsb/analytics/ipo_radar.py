"""美股 IPO 全域預知預警與外溢效應評估引擎 (Global IPO Early Warning & Ripple Impact Radar)

雙信號上市預知架構：
  - 信號 1（倒數 5～7 交易日）：S-1/A 修正案填上每股價格區間 (lo ~ hi)，代表正式啟動路演 (Roadshow)，預定定價窗口鎖定。
  - 信號 2（倒數 1 交易日）：424B4 招股說明書公布官方最終發行定價 (offer_price)，美東次日開盤（台灣時間 22:30）敲鐘掛牌。

全域外溢效應評估 (Ripple Impact Assessment)：
  - 自動分析任何申請上市企業之產業、關鍵字、招股書摘要與集資規模。
  - 每個產業類別列出「相關公司」，和你的持股檔（portfolio.load_holdings）交集後才算「和你的持股有關」；
    每檔只附你自己的持股規則現在的狀態（wsb/analytics/rulebook，2026-11-15 起取代寫死的出場價與指示）：
    * AI 大模型（如 Anthropic, OpenAI, xAI）➔ 牽動 GOOG (持股重估)、NVDA/TSM/ORCL/KLAC (算力基建)
    * AI 算力雲 / Neo-Cloud（如 CoreWeave, Lambda Labs）➔ 牽動 NVDA, ORCL, TSM
    * AI 客製化晶片 / ASIC（如 Cerebras, Groq）➔ 牽動 TSM, KLAC, NVDA
    * 純網銀 / FinTech（如 Klarna, Stripe）➔ 牽動 NU (同業估值乘數重估)
    * 小型核反應爐 / 核能（如 TerraPower, X-energy）➔ 牽動 OKLO、SMR
  - 大盤流動性抽水效應（大型集資案對美股科技權值股的短期資金排擠）。
  - 狀態記憶與去重 (Edge-Triggered)，避免重複洗版。
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from ..config import DATA_DIR
from ..data import ipo_data as IPD

log = logging.getLogger(__name__)

STATE_FILE = DATA_DIR / "ipo_alert_state.json"

# ----------------------------------------------------------------------
# 你的持股與你自己的規則（2026-11-15：取代原本寫死的出場價、日期與「掛單出清」指示）
#   持股：wsb/analytics/portfolio.load_holdings()（你的持股檔，當下讀）
#   規則：wsb/analytics/rulebook（settings.yaml 的 rulebook: 門檻；引擎每次算完存一份到 data_cache/rulebook_state.json）
#   這裡只說「你的哪幾條規則成立」，不給價位、不給買賣指令。
# ----------------------------------------------------------------------
ALIAS = {"GOOG": "GOOGL", "GOOGL": "GOOG"}               # 同一家公司的兩種股票


def _held() -> Set[str]:
    try:
        from . import portfolio as PF
        return {str(s).upper() for s in (PF.load_holdings() or {})}
    except Exception as e:  # noqa: BLE001
        log.info("ipo radar holdings: %s", e)
        return set()


def _rules() -> Dict[str, Dict]:
    try:
        from . import rulebook as RB
        return RB.load_state()
    except Exception as e:  # noqa: BLE001
        log.info("ipo radar rulebook: %s", e)
        return {}


def _in_holdings(related: List[str], held: Set[str]) -> List[str]:
    """The related names you actually hold (GOOG and GOOGL count as the same company)."""
    out = []
    for r in related:
        for s_ in (r, ALIAS.get(r)):
            if s_ and s_ in held and s_ not in out:
                out.append(s_)
    return sorted(out)


def rule_line(sym: str, rules: Dict[str, Dict]) -> str:
    r = rules.get(sym) or rules.get(ALIAS.get(sym, "")) or {}
    if not r:
        return "你的規則：還沒有檢查結果（機器人算完一輪後才有）"
    from .rulebook import ICON
    return f"你的規則：{ICON.get(r.get('state'), '')} {r.get('zh')}" + (f"（價格資料 {r['asof']}）" if r.get("asof") else "")


# ----------------------------------------------------------------------
# 產業連動與外溢規則庫 (Sector Ripple Taxonomy)
# ----------------------------------------------------------------------
RIPPLE_CATEGORIES: List[Dict[str, Any]] = [
    {
        "id": "AI_LLM_MODELS",
        "label": "AI 大模型與基礎模型 (Frontier LLMs)",
        "keywords": [
            "anthropic", "openai", "xai", "x.ai", "cohere", "mistral",
            "foundation model", "large language model", "llm", "claude",
            "chatgpt", "generative ai", "frontier ai", "deep learning models"
        ],
        "related": ["GOOG", "NVDA", "TSM", "ORCL", "KLAC"],
        "sector_effect": "全面推升生成式 AI 估值乘數，確立 AI 商業化資本定錨；對二線軟體股造成短暫資金抽水。"
    },
    {
        "id": "AI_NEOCLOUD",
        "label": "AI 算力雲與 GPU 基礎設施 (Neo-Cloud & Infra)",
        "keywords": [
            "coreweave", "lambda labs", "nebius", "applied digital", "crwv",
            "gpu cloud", "cloud infrastructure", "ai datacenter", "specialized cloud",
            "gpu compute cluster"
        ],
        "related": ["NVDA", "ORCL", "TSM"],
        "sector_effect": "驗證 GPU 算力租賃與 AI 資料中心資本支出（CapEx）的可持續性，強化硬體供應鏈確定性。"
    },
    {
        "id": "AI_ASIC_SILICON",
        "label": "客製化晶片與 AI 專用加速器 (AI ASICs & Accelerators)",
        "keywords": [
            "cerebras", "groq", "sambanova", "tenstorrent", "d-wave",
            "wafer-scale", "ai accelerator", "custom silicon", "asic", "npu", "inference chip"
        ],
        "related": ["TSM", "KLAC", "NVDA"],
        "sector_effect": "晶圓級運算（Wafer-Scale）架構挑戰傳統架構，推高台積電先進封裝與晶圓製造核心價值。"
    },
    {
        "id": "FINTECH_NEOBANK",
        "label": "純網銀與金融科技 (FinTech & Digital Banking)",
        "keywords": [
            "klarna", "stripe", "chime", "revolut", "monzo", "sofi", "affirm",
            "neobank", "digital bank", "buy now pay later", "bnpl", "fintech",
            "payment processing", "digital wallet"
        ],
        "related": ["NU"],
        "sector_effect": "全球數位金融板塊重獲華爾街定價基準，帶動高成長、已獲利純網銀之估值乘數（P/S, P/E）向上重估。"
    },
    {
        "id": "NUCLEAR_CLEAN_ENERGY",
        "label": "新一代核能與小型反應爐 (Advanced Nuclear & SMR)",
        "keywords": [
            "terrapower", "x-energy", "westinghouse", "commonwealth fusion",
            "small modular reactor", "nuclear reactor", "advanced reactor", "smr",
            "clean baseload", "nuclear power"
        ],
        "related": ["OKLO", "SMR"],
        "sector_effect": "科技巨頭（微軟、Google、Amazon）資料中心核電購售電合約 (PPA) 帶動整體核能題材重回聚光燈。"
    },
    {
        "id": "AEROSPACE_SPACE",
        "label": "商業太空與國防航太 (Commercial Space & Defense)",
        "keywords": [
            "spacex", "starlink", "firefly", "axiom space", "sierra space",
            "rocket launch", "satellite constellation", "commercial spaceflight"
        ],
        "related": [],
        "sector_effect": "太空商業化發射與低軌衛星熱潮：同類公司（火箭發射、低軌衛星）的估值會被重新比較。"
    },
    {
        "id": "SEMICONDUCTOR_EQUIPMENT",
        "label": "半導體材料、製程設備與晶圓製造 (Semiconductors)",
        "keywords": [
            "semiconductor", "foundry", "wafer", "lithography", "photolithography",
            "etching", "metrology", "inspection", "integrated circuit"
        ],
        "related": ["TSM", "KLAC", "NVDA"],
        "sector_effect": "確認半導體擴產週期與先進封裝資本支出，帶動設備龍頭估值修復。"
    }
]


# ----------------------------------------------------------------------
# 核心資料類別
# ----------------------------------------------------------------------
@dataclass
class IpoImpactEvent:
    cik: str
    company_name: str
    symbol: Optional[str]
    exchange: Optional[str]
    stage: str  # "STAGE_1_PRICE_RANGE" | "STAGE_2_PRICED" | "STAGE_0_DISCOVERY"
    stage_label: str
    filing_date: str
    accession_number: Optional[str]
    price_lo: Optional[float]
    price_hi: Optional[float]
    offer_price: Optional[float]
    shares: Optional[float]
    estimated_raise: Optional[float]
    estimated_pricing_date: Optional[str]
    estimated_listing_date: Optional[str]
    matched_sectors: List[str] = field(default_factory=list)
    affected_holdings: List[str] = field(default_factory=list)
    sector_ripple_summary: str = ""
    holding_playbooks: Dict[str, str] = field(default_factory=dict)
    liquidity_drain_risk: str = "低"
    raw_excerpt: str = ""


# ----------------------------------------------------------------------
# 輔助函式
# ----------------------------------------------------------------------
def _load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            log.warning("ipo state read error: %s", e)
    return {}


def _save_state(st: Dict[str, Any]) -> None:
    try:
        STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.warning("ipo state write error: %s", e)


def _match_sector_and_holdings(text: str) -> Tuple[List[str], List[str], str, Dict[str, str]]:
    """根據公司名稱、代號、SIC描述、招股書摘要比對產業類別與受影響持股"""
    txt_lower = text.lower()
    matched_cats = []
    related: List[str] = []
    ripple_summaries = []

    for cat in RIPPLE_CATEGORIES:
        hits = [kw for kw in cat["keywords"] if re.search(r"\b" + re.escape(kw) + r"\b", txt_lower)]
        if hits:
            matched_cats.append(cat["label"])
            ripple_summaries.append(f"【{cat['label']}】：{cat['sector_effect']}")
            related += [h for h in cat["related"] if h not in related]

    summary = "\n".join(ripple_summaries) if ripple_summaries else "一般市場新股，對特定主題持股無直接強烈共振。"
    held = _held()
    mine = _in_holdings(related, held)
    rules = _rules() if mine else {}
    return matched_cats, mine, summary, {h: rule_line(h, rules) for h in mine}


def _next_us_session(d: date) -> date:
    """The first NYSE trading day after `d` (weekends and exchange holidays skipped; 12-08 audit: Thanksgiving / Christmas)."""
    try:
        from ..data import exchange_cal as XC
        hol = XC.us_holidays(d.year, d.year + 1)
    except Exception:  # noqa: BLE001  (holidays package missing → weekends only)
        hol = {}
    n = d + timedelta(days=1)
    while n.weekday() >= 5 or n.isoformat() in hol:
        n += timedelta(days=1)
    return n


def _calc_dates(filing_date_str: str, stage: str, is_priced: bool) -> Tuple[Optional[str], Optional[str]]:
    """依歷史實證統計計算預估定價日與敲鐘日"""
    try:
        d = date.fromisoformat(filing_date_str[:10])
    except Exception:
        d = date.today()

    if is_priced:
        # 已定價：下一個美股交易日開盤（敲鐘）
        return str(d), str(_next_us_session(d))

    if stage == "STAGE_1_PRICE_RANGE":
        # S-1/A 填寫每股價格區間：中位數 9 日曆天（約 5~7 個交易日）後定價
        price_d = d + timedelta(days=9)
        return str(price_d), str(_next_us_session(price_d))

    return None, None


# 12-08 audit: the radar kept every IPO it ever saw (Klarna 2025-09, Cerebras 2026-05 …) under 「信號 2：倒數 1 天」 and
# CoreWeave (listed 2025-03) under 「未定價候選」.  An event is only "live" while its next step can still be ahead.
LIVE_DAYS = {"STAGE_2_PRICED": 3, "STAGE_1_PRICE_RANGE": 45, "STAGE_0_DISCOVERY": 270}


def is_live(e: "IpoImpactEvent", today: Optional[date] = None) -> bool:
    """Priced: until ~3 days after pricing (listing day passed → it is a listed stock now).  Price range: 45 days (a
    roadshow that long without pricing has been postponed).  First filing: 9 months (SEC registration goes stale)."""
    try:
        d = date.fromisoformat(str(e.filing_date)[:10])
    except (TypeError, ValueError):
        return True
    return ((today or date.today()) - d).days <= LIVE_DAYS.get(e.stage, 270)


# ----------------------------------------------------------------------
# 核心分析引擎
# ----------------------------------------------------------------------
def analyze_filer(cik: str, filer: Dict[str, Any], prior_state: Optional[Dict[str, Any]] = None) -> Optional[IpoImpactEvent]:
    """評估單一申報者是否觸發預知信號，並產出外溢效應評估"""
    if filer.get("kind") != "ipo" or filer.get("rw"):
        return None

    name = filer.get("name") or f"CIK-{cik}"
    cv = filer.get("cover") or {}
    symbol = cv.get("symbol") or (filer.get("tickers") or [None])[0]
    exchange = cv.get("exchange")
    sicd = filer.get("sicd") or ""
    doc = filer.get("doc") or {}
    acc = doc.get("acc")
    form = doc.get("form", "")
    last_date = filer.get("last") or filer.get("seen") or str(date.today())

    lo = cv.get("lo")
    hi = cv.get("hi")
    shares = cv.get("shares") or filer.get("offer_shares")
    priced_date = filer.get("priced")
    offer = filer.get("offer")

    # 招股摘要節錄文本
    # 不含股票代號：Ategrity Specialty Insurance 的代號是 ASIC，曾被當成「AI 專用晶片」而牽動 TSM／KLAC／NVDA（12-08 稽核）
    searchable_text = f"{name} {sicd} {cv.get('excerpt', '')}"

    # 判定所處階段
    stage = "STAGE_0_DISCOVERY"
    stage_label = "首次公開申請 (S-1 / F-1)"
    is_priced = False

    if priced_date or offer:
        stage = "STAGE_2_PRICED"
        stage_label = "🔔 官方發行定價已確認 (T-1 敲鐘前夕)"
        is_priced = True
    elif lo and hi and lo > 0 and hi > 0:
        stage = "STAGE_1_PRICE_RANGE"
        stage_label = "⚡ S-1/A 已填寫每股價格區間 (T-5～T-7 倒數路演)"
    elif form.startswith("S-1") or form.startswith("F-1"):
        stage = "STAGE_0_DISCOVERY"
        stage_label = "📄 首次公開遞交註冊表 (S-1 / F-1)"

    # 募資金額估算
    est_raise = None
    if offer and shares:
        est_raise = offer * shares
    elif lo and hi and shares:
        est_raise = ((lo + hi) / 2.0) * shares

    # 評估市場流動性抽水風險
    drain_risk = "低"
    if est_raise and est_raise >= 2_000_000_000:
        drain_risk = "🔴 極高 (募資逾 20 億美元，對科技權值股具強烈流動性抽水效應)"
    elif est_raise and est_raise >= 800_000_000:
        drain_risk = "🟡 中度 (募資逾 8 億美元，定價日前後 2 天需防範資金分流)"

    # 比對產業與受影響持股
    sectors, holdings, ripple_sum, playbooks = _match_sector_and_holdings(searchable_text)

    # 若特定公司名稱（如 Anthropic）手動補齊最強特徵
    if "anthropic" in name.lower():
        extra = _in_holdings(RIPPLE_CATEGORIES[0]["related"], _held())
        if extra:
            holdings = sorted(set(holdings) | set(extra))
            rules = _rules()
            playbooks = {h: rule_line(h, rules) for h in holdings}
        if not sectors:
            sectors = [RIPPLE_CATEGORIES[0]["label"]]
        ripple_sum = RIPPLE_CATEGORIES[0]["sector_effect"]

    # 計算預估定價日與敲鐘日
    pricing_d, listing_d = _calc_dates(priced_date or last_date, stage, is_priced)

    event = IpoImpactEvent(
        cik=str(cik),
        company_name=name,
        symbol=symbol,
        exchange=exchange,
        stage=stage,
        stage_label=stage_label,
        filing_date=priced_date or last_date,
        accession_number=acc,
        price_lo=lo,
        price_hi=hi,
        offer_price=offer,
        shares=shares,
        estimated_raise=est_raise,
        estimated_pricing_date=pricing_d,
        estimated_listing_date=listing_d,
        matched_sectors=sectors,
        affected_holdings=sorted(holdings),
        sector_ripple_summary=ripple_sum,
        holding_playbooks=playbooks,
        liquidity_drain_risk=drain_risk,
        raw_excerpt=cv.get("excerpt", "")[:500] if cv.get("excerpt") else ""
    )
    return event


def scan_all_ipos(d: Optional[Dict] = None) -> List[IpoImpactEvent]:
    """掃描所有追蹤中的美股 IPO 並產出外溢效應分析列表"""
    d = d or IPD.load()
    if not d:
        return []

    filers = ((d.get("us") or {}).get("filers") or {})
    events: List[IpoImpactEvent] = []

    for cik, filer in filers.items():
        ev = analyze_filer(cik, filer)
        if ev:
            events.append(ev)

    # 排序：有受影響持股的優先、Signal 2 (已定價) 與 Signal 1 (已設價格區間) 優先，再來以最近更新日倒序
    def _rank(e: IpoImpactEvent):
        pf_score = 0 if e.affected_holdings else 1
        st_score = {"STAGE_2_PRICED": 0, "STAGE_1_PRICE_RANGE": 1, "STAGE_0_DISCOVERY": 2}.get(e.stage, 3)
        return (pf_score, st_score, -(datetime.fromisoformat(e.filing_date).timestamp() if e.filing_date else 0))

    events.sort(key=_rank)
    return events


# ----------------------------------------------------------------------
# 警報產出與狀態維護 (Alert Dispatcher & Deduplication)
# ----------------------------------------------------------------------
def event_time(filer: Dict[str, Any], stage: str) -> Optional[float]:
    """When the filing behind this stage became public on EDGAR (the 424B4 for 已定價, else the newest S-1／F-1), from the
    acceptance time in the company's submissions ("2026-12-17T16:05:12.000Z"); None when it was read before 12-20."""
    doc = (filer.get("p_doc") if stage == "STAGE_2_PRICED" else filer.get("doc")) or {}
    at = doc.get("at")
    if not at:
        return None
    try:
        acc = datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    from ..data.sec import public_ts
    return public_ts(acc, doc.get("form") or "")


def check_new_alerts(d: Optional[Dict] = None, force_all: bool = False, save: bool = True) -> List[Any]:
    """比對前次狀態，只針對新進入 Signal 1、Signal 2 或新發現重大關聯 IPO 產生警報"""
    from ..bot.app import Alert  # lazy import to avoid circular dependency

    st = _load_state()
    d = d or IPD.load()
    filers = ((d or {}).get("us") or {}).get("filers") or {}
    events = scan_all_ipos(d)
    alerts = []
    now_ts = datetime.now(timezone.utc).timestamp()

    for ev in events:
        cik_key = str(ev.cik)
        rec = st.get(cik_key, {})
        prior_stage = rec.get("stage")
        prior_lo = rec.get("lo")
        prior_hi = rec.get("hi")
        prior_offer = rec.get("offer")

        # 檢查是否觸發新警報
        fire = False
        if force_all:
            fire = True
        elif prior_stage != ev.stage:
            # 階段推進（如從 Discovery -> Signal 1，或 Signal 1 -> Signal 2）
            fire = True
        elif ev.stage == "STAGE_1_PRICE_RANGE" and (prior_lo != ev.price_lo or prior_hi != ev.price_hi):
            # 價格區間調整
            fire = True
        elif ev.stage == "STAGE_2_PRICED" and prior_offer != ev.offer_price:
            # 定價更新
            fire = True

        if not fire:
            continue
        if not force_all and not is_live(ev):
            # 過期的階段（例如幾個月前就定價、現在才第一次讀到）只記下來，不再發「倒數 1 天」
            st[cik_key] = {"stage": ev.stage, "lo": ev.price_lo, "hi": ev.price_hi, "offer": ev.offer_price,
                           "ts": now_ts, "name": ev.company_name, "symbol": ev.symbol}
            continue

        # 區分私密持股警報 (ipo_pf:) vs 公開新股速報 (ipo:)
        is_pf = bool(ev.affected_holdings)
        prefix = "ipo_pf" if is_pf else "ipo"
        key = f"{prefix}:{ev.cik}:{ev.stage}:{ev.filing_date}"

        # 標題與嚴重性
        if ev.stage == "STAGE_2_PRICED":
            sev = "🚨 CRITICAL" if is_pf else "⚠️ WARNING"
            title = f"🔔 美股上市倒數 1 天：{ev.company_name} ({ev.symbol or 'TBD'}) 官方定價出爐！"
        elif ev.stage == "STAGE_1_PRICE_RANGE":
            sev = "🚨 CRITICAL" if is_pf else "ℹ️ INFO"
            title = f"⚡ 美股上市倒數 5～7 天：{ev.company_name} ({ev.symbol or 'TBD'}) S-1/A 價格區間已公布！"
        else:
            sev = "⚠️ WARNING" if is_pf else "ℹ️ INFO"
            title = f"📄 美股新股申請追蹤：{ev.company_name} ({ev.symbol or 'TBD'}) 遞交 S-1/F-1"

        # 組合詳情內文 (Detail)
        lines = [
            f"**交易所／代號**：{ev.exchange or '未定'} · `{ev.symbol or 'TBD'}`",
            f"**當前進度**：{ev.stage_label}",
            f"**最新申報日**：{ev.filing_date}"
        ]

        if ev.offer_price:
            lines.append(f"💰 **官方最終定價**：**`${ev.offer_price:.2f} 美元`**")
            if ev.estimated_listing_date:
                lines.append(f"⏰ **預計敲鐘上市**：**`{ev.estimated_listing_date}`（美東上午／台灣 22:30 開盤）**")
        elif ev.price_lo and ev.price_hi:
            lines.append(f"📊 **路演預估定價區間**：**`${ev.price_lo:.2f} ～ ${ev.price_hi:.2f} 美元`**")
            if ev.estimated_pricing_date:
                lines.append(f"📅 **預期定價窗口**：約 `{ev.estimated_pricing_date}` 前後（5～7 個交易日）")
            if ev.estimated_listing_date:
                lines.append(f"⏰ **預期敲鐘上市**：約 `{ev.estimated_listing_date}` 前後")

        if ev.estimated_raise:
            lines.append(f"💵 **預估集資規模**：約 `${ev.estimated_raise / 1e6:,.1f}M 美元`（流動性抽水風險：{ev.liquidity_drain_risk}）")

        if ev.matched_sectors:
            lines.append(f"🌐 **對標產業板塊**：{', '.join(ev.matched_sectors)}")
            lines.append(f"🌊 **板塊外溢效應**：{ev.sector_ripple_summary}")

        if ev.affected_holdings:
            lines.append("─────────────────────────")
            lines.append("🎯 **和你的持股有關**（下面是你自己在 settings.yaml 設的規則現在的狀態，不是買賣指令）：")
            for h in ev.affected_holdings:
                lines.append(f"  • **{h}**：{ev.holding_playbooks.get(h) or rule_line(h, _rules())}")

        detail_text = "\n".join(lines)
        ev_ts = event_time(filers.get(cik_key) or {}, ev.stage)
        alerts.append(Alert(key, sev, title, detail_text, ev_ts if ev_ts and ev_ts <= now_ts else now_ts))

        # 更新已通知狀態
        st[cik_key] = {
            "stage": ev.stage,
            "lo": ev.price_lo,
            "hi": ev.price_hi,
            "offer": ev.offer_price,
            "ts": now_ts,
            "name": ev.company_name,
            "symbol": ev.symbol
        }

    if save:                     # 12-08: the CLI simulation (--sim-anthropic-*) must not write fake stages into the real state
        _save_state(st)
    return alerts


# ----------------------------------------------------------------------
# 格式化報表產出 (Markdown Report / Notepad Formatter)
# ----------------------------------------------------------------------
def format_full_radar_report(events: Optional[List[IpoImpactEvent]] = None, live_only: bool = True) -> str:
    """生成完整的美股全域 IPO 預知預警與外溢效應戰情報告（live_only=False：查詢特定公司時連過期的階段也列出）"""
    live = is_live if live_only else (lambda e: True)  # noqa: E731
    if events is None:
        events = scan_all_ipos()

    # 分組
    signal2_list = [e for e in events if e.stage == "STAGE_2_PRICED" and live(e)]
    signal1_list = [e for e in events if e.stage == "STAGE_1_PRICE_RANGE" and live(e)]
    key_pipeline = [e for e in events if e.stage == "STAGE_0_DISCOVERY" and e.affected_holdings and live(e)]

    lines = [
        "# 美股 IPO 全域預知預警與持股外溢效應戰情雷達 (Global IPO Ripple Radar)",
        f"> **生成時間**：{datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8))):%Y-%m-%d %H:%M:%S} (台北時間)",
        "> **雙信號機制**：",
        "> - **信號 1（倒數 5～7 天）**：S-1/A 填寫每股價格區間，啟動路演，預告敲鐘窗口。",
        "> - **信號 2（倒數 1 天）**：424B4 官方最終發行定價出爐，美東次日開盤（台灣 22:30）敲鐘掛牌！",
        "",
        "---",
        "## 一、🔔【信號 2】官方定價已出爐（倒數 1 天 / 次日敲鐘）",
    ]

    if not signal2_list:
        lines.append("*(目前全市場暫無 24 小時內定價即將敲鐘之標的)*\n")
    else:
        for e in signal2_list[:5]:
            lines.append(f"### 📍 {e.company_name} (`{e.symbol or 'TBD'}`) — {e.exchange or 'US'}")
            off_str = f"${e.offer_price:.2f}" if e.offer_price is not None else "已申報（定價更新中）"
            lines.append(f"- **官方最終定價**：**`{off_str}`** | **預計敲鐘日**：`{e.estimated_listing_date or '即將開盤'}`")
            if e.affected_holdings:
                lines.append(f"- **🔥 和你的持股有關**：{', '.join(e.affected_holdings)}")
                for h, act in e.holding_playbooks.items():
                    lines.append(f"  * **{h}**：{act}")
            lines.append(f"- **外溢效應**：{e.sector_ripple_summary}\n")

    lines.append("---")
    lines.append("## 二、⚡【信號 1】S-1/A 已填每股價格區間（倒數 5～7 交易日 / 路演中）")

    if not signal1_list:
        lines.append("*(目前無新設定價格區間之案件)*\n")
    else:
        for e in signal1_list[:10]:
            lines.append(f"### 🚀 {e.company_name} (`{e.symbol or 'TBD'}`) — {e.exchange or 'US'}")
            lines.append(f"- **價格區間**：**`${e.price_lo:.2f} ～ ${e.price_hi:.2f} 美元`** | **申報日期**：`{e.filing_date}`")
            lines.append(f"- **預估定價日**：約 `{e.estimated_pricing_date}` | **預估敲鐘日**：約 `{e.estimated_listing_date}`")
            if e.estimated_raise:
                lines.append(f"- **預估集資額**：約 `${e.estimated_raise / 1e6:,.1f}M 美元`（流動性抽水：{e.liquidity_drain_risk}）")
            if e.affected_holdings:
                lines.append(f"- **🎯 和你的持股有關**：{', '.join(e.affected_holdings)}")
                for h, act in e.holding_playbooks.items():
                    lines.append(f"  * **{h}**：{act}")
            lines.append(f"- **產業外溢**：{e.sector_ripple_summary}\n")

    lines.append("---")
    lines.append("## 三、🧬 重點持股連動候選庫 (Key Pipeline & Pre-Roadshow Watch)")
    if not key_pipeline:
        lines.append("*(目前管線庫內無未定價之重大關聯標的)*\n")
    else:
        for e in key_pipeline[:8]:
            lines.append(f"- **{e.company_name}** (`{e.symbol or 'TBD'}`) [CIK: `{e.cik}`]：最新修正 `{e.filing_date}`")
            lines.append(f"  * **牽動持股**：`{', '.join(e.affected_holdings)}`")
            lines.append(f"  * **外溢分析**：{e.sector_ripple_summary}")
            lines.append("")

    lines.append("---")
    lines.append("## 四、你的持股規則現況（依 settings.yaml 的 rulebook 門檻，引擎最近一次的檢查）")
    rules = _rules()
    if not rules:
        lines.append("*(還沒有檢查結果：機器人算完一輪後才有)*")
    else:
        from .rulebook import ICON
        lines.append("| 代號 | 名稱 | 你的規則 | 價格資料日期 |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for sym, r in rules.items():
            lines.append(f"| **{sym}** | {r.get('name') or sym} | {ICON.get(r.get('state'), '')} {r.get('zh')} | {r.get('asof') or '—'} |")
    lines.append("> 這裡只列你自己的規則哪幾條成立，不給價位、不給買賣指令。")
    lines.append("")
    return "\n".join(lines)
