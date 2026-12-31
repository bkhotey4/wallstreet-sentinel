// Cloudflare Pages Function: GET /api/news → the latest headlines from a fixed list of reliable feeds, newest first, each tagged
// with the markets it is likely to touch (keyword rules below, not AI).  Chinese sources first-class (中央社, BBC 中文, 自由時報, 經濟日報),
// plus official releases (Fed, ECB, BOJ), English business desks (BBC, MarketWatch, WSJ, Bloomberg, NYT, Guardian, FT) and CNBC
// (markets, finance, top news, world, politics — world/politics carry statements like "Trump says Iran strikes unlikely" that move
// oil before any market desk writes it up).  General-news feeds (all: false) keep only headlines that carry a market tag;
// business desks (biz: true) keep the untagged ones too, marked q: they are not listed, only counted by bursts().
// Nothing stored; the merged list is cached 120 s at the edge.
// Aggregators (Google News) are left out on purpose: too many click-bait titles for a beginner's page.
// `o` is the newsroom: several feeds of one newsroom count once when we ask "how many outlets are reporting this?" (see bursts()).
const FEEDS = [
  { s: "中央社財經", o: "cna", u: "https://feeds.feedburner.com/rsscna/finance", lang: "zh", all: true },
  { s: "中央社國際", o: "cna", u: "https://feeds.feedburner.com/rsscna/intworld", lang: "zh" },
  { s: "BBC 中文", o: "bbc", u: "https://feeds.bbci.co.uk/zhongwen/trad/rss.xml", lang: "zh" },
  { s: "聯準會", o: "fed", u: "https://www.federalreserve.gov/feeds/press_all.xml", lang: "en", off: true, all: true },
  { s: "歐洲央行", o: "ecb", u: "https://www.ecb.europa.eu/rss/press.html", lang: "en", off: true, all: true },
  { s: "日本央行", o: "boj", u: "https://www.boj.or.jp/en/rss/whatsnew.xml", lang: "en", off: true, all: true },
  { s: "BBC Business", o: "bbc", u: "https://feeds.bbci.co.uk/news/business/rss.xml", lang: "en", biz: true },
  { s: "MarketWatch", o: "mw", u: "https://feeds.content.dowjones.io/public/rss/mw_topstories", lang: "en", biz: true },
  { s: "CNBC 市場", o: "cnbc", u: "https://www.cnbc.com/id/15839069/device/rss/rss.html", lang: "en", biz: true },
  { s: "CNBC 財經", o: "cnbc", u: "https://www.cnbc.com/id/10000664/device/rss/rss.html", lang: "en", biz: true },
  { s: "CNBC 頭條", o: "cnbc", u: "https://www.cnbc.com/id/100003114/device/rss/rss.html", lang: "en" },
  { s: "CNBC 國際", o: "cnbc", u: "https://www.cnbc.com/id/100727362/device/rss/rss.html", lang: "en" },
  { s: "CNBC 政治", o: "cnbc", u: "https://www.cnbc.com/id/10000113/device/rss/rss.html", lang: "en" },
  // added 2026-11-21: 「SpaceX 旗下 Cursor 考慮停用中國 AI 模型」(CNBC 11/20) ran only in CNBC's technology section and never reached this page
  { s: "CNBC 科技", o: "cnbc", u: "https://www.cnbc.com/id/19854910/device/rss/rss.html", lang: "en" },
  // added 2026-11-21 (blind-spot review): the Cursor story was a retelling of this committee's own report (11/20 19:25 UTC),
  // and Congress is not in the Federal Register.  Every item kept (official source); Nikkei Asia for Japan / Asia supply chains.
  { s: "美國眾議院中國委員會", o: "ccp", u: "https://chinaselectcommittee.house.gov/rss.xml", lang: "en", off: true, all: true },
  // 11-30: 日經亞洲 (asia.nikkei.com/rss/feed/nar) removed — its RSS 1.0 items carry no date at all, so parse() never kept one
  // (0 items in every snapshot).  Stamping fetch time would make old stories look new.
  // added 2026-11-21 (self-review): 金管會 announced a full ban on short-selling below the previous close on a Saturday and no
  // source on this page carried it.  Taiwan's regulator is first-hand for the forced flows the 台股 pages track.
  { s: "金管會", o: "fsc", u: "https://www.fsc.gov.tw/RSS/Messages?serno=201202290009&language=chinese", lang: "zh", off: true, all: true },
  // added 2026-12-03 (Gemini 代班): the ONCD/NSA/CISA joint statement that frontier AI models broke "some cryptography currently in
  // use" (12/2) sent CRWD/PANW/NET up ~9–11% the next morning, and no feed here carried it — only CNA's retelling a day later.
  // CISA's RSS is the official copy (its pubDate uses a 2-digit year, "02 Dec 26"; Date.parse reads it as 2026, see the test).
  { s: "美國資安署 CISA", o: "cisa", u: "https://www.cisa.gov/news.xml", lang: "en", off: true, all: true },
  // added 2026-12-31 (Gemini evening run): the 15% / 30% refined-copper tariff was signed 12/30 and posted here at 02:39 UTC; Shanghai
  // copper went limit-up, yet this page only had it once the news desks wrote it up.  The title says "Adjust Imports of Copper", never
  // "tariff", so TAGS lists that wording.  Not `all`: nominations and commemorative days are dropped.
  { s: "白宮公告", o: "wh", u: "https://www.whitehouse.gov/presidential-actions/feed/", lang: "en", off: true },
  // added 2026-12-22: NIST writes the post-quantum standards (IR 8547 transition guide 10/27) behind the 12/21 Taiwan 網通 rally.
  // Its news feed is mostly lab science, so only tagged items are kept (not `all`).  NSA's own RSS answers 403 to programs: not used.
  { s: "美國標準局 NIST", o: "nist", u: "https://www.nist.gov/news-events/news/rss.xml", lang: "en", off: true },
  // added 2026-11-14 so that "three newsrooms report the same thing within 45 minutes" has enough newsrooms to count
  { s: "自由時報財經", o: "ltn", u: "https://news.ltn.com.tw/rss/business.xml", lang: "zh", biz: true },
  { s: "經濟日報", o: "udn", u: "https://money.udn.com/rssfeed/news/1001/5591?ch=money", lang: "zh", biz: true },
  { s: "華爾街日報市場", o: "wsj", u: "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", lang: "en", biz: true },
  { s: "華爾街日報國際", o: "wsj", u: "https://feeds.content.dowjones.io/public/rss/RSSWorldNews", lang: "en" },
  { s: "彭博市場", o: "bbg", u: "https://www.bloomberg.com/feeds/markets/news.rss", lang: "en", biz: true },
  { s: "彭博政治", o: "bbg", u: "https://www.bloomberg.com/feeds/politics/news.rss", lang: "en" },
  { s: "紐約時報財經", o: "nyt", u: "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", lang: "en", biz: true },
  { s: "衛報財經", o: "gdn", u: "https://www.theguardian.com/uk/business/rss", lang: "en", biz: true },
  { s: "金融時報", o: "ft", u: "https://www.ft.com/rss/home/international", lang: "en" },
  { s: "半島電視台", o: "aj", u: "https://www.aljazeera.com/xml/rss/all.xml", lang: "en" },
  // added 2026-11-18: on 11/18 two stories that moved TSMC/NVIDIA at the open never reached this page — 「台積電傳出替 AI 客戶設信用額度」
  // (a 工商時報 report retold by 24/7 Wall St.) and UBS lowering its NVIDIA view.  The desks above carry neither Taiwan supply-chain
  // reports nor analyst notes; these four do.  Yahoo's per-ticker feed covers the AI supply chain and the largest US companies.
  { s: "工商時報", o: "ctee", u: "https://www.ctee.com.tw/rss_web/livenews/ctee", lang: "zh", biz: true },
  { s: "Yahoo 個股新聞", o: "yahoo", u: "https://feeds.finance.yahoo.com/rss/2.0/headline?s=NVDA,TSM,AVGO,AMD,MU,ASML,KLAC,LRCX,AMAT,MSFT,GOOGL,AMZN,META,AAPL,ORCL,TSLA,CRWV,SPCX&region=US&lang=en-US", lang: "en", biz: true },
  { s: "Seeking Alpha 快訊", o: "sa", u: "https://seekingalpha.com/market_currents.xml", lang: "en", biz: true },
  // added 2026-11-28 (blind-spot review): on 11/27 China's State Council put out a rare midday statement on market support (state
  // funds, Central Huijin); China's chip index had its biggest one-day gain on record and SMIC / Hua Hong / HKEX jumped in Hong Kong,
  // but no feed here is a Hong Kong or mainland newsroom and nothing reached the page or Discord.  Xinhua's English RSS is dead
  // (last item 2017) and gov.cn has no feed, so SCMP Business (it ran the statement at 06:56 UTC) is the Hong Kong / China desk.
  { s: "南華早報財經", o: "scmp", u: "https://www.scmp.com/rss/92/feed/", lang: "en", biz: true },
  // added 2026-12-30 (blind-spot review): China's draft AI law went to its first reading on 12/28 (Xinhua, People's Daily) and none of
  // the feeds here carried it.  CNA's cross-strait desk covers Beijing's laws and policy in Chinese; SCMP Tech covers China's AI and
  // chip companies (SCMP Business lists only some of them).  General feeds: only tagged headlines are kept.
  { s: "中央社兩岸", o: "cna", u: "https://feeds.feedburner.com/rsscna/mainland", lang: "zh" },
  { s: "南華早報科技", o: "scmp", u: "https://www.scmp.com/rss/36/feed/", lang: "en" },
  // added 2026-12-24 (blind-spot review): on 12/22 Japan's METI said it will put cloud AI computing for overseas users under export
  // controls (bill planned for 2027) and no source here carried it: the only Japanese feed was the BOJ.  METI's own site answers 403
  // to programs (not worked around), NHK's RSS stopped in August.  General feed, so only tagged headlines are kept.
  { s: "日本時報", o: "jt", u: "https://www.japantimes.co.jp/feed/", lang: "en" },
  { s: "24/7 Wall St.", o: "247", u: "https://247wallst.com/feed/", lang: "en", only: ["科技", "台股", "分析師"] },   // mostly personal-finance pieces: chips, Taiwan and analyst notes only
];
// tag → keywords.  Chinese: substring; English: whole word, any case.  A headline can carry several tags.
export const TAGS = [
  ["美股", ["美股", "道瓊", "標普", "那斯達克", "華爾街", "Wall Street", "S&P", "Nasdaq", "Dow Jones", "stocks", "shares"]],
  ["台股", ["台股", "加權指數", "台積電", "櫃買", "金管會", "融券", "借券", "放空", "平盤以下", "國安基金", "TSMC", "Taiwan stocks"]],
  // 11-21 self-review: topics the user's Taiwan / AI-chain view depends on but no tag kept (a general feed drops untagged headlines)
  ["兩岸", ["台海", "兩岸", "解放軍", "共軍", "軍演", "海警", "Taiwan Strait", "PLA", "cross-strait"]],
  ["礦產", ["稀土", "鎵", "鍺", "銻", "關鍵礦產", "rare earth", "rare earths", "mineral exports", "gallium", "germanium", "antimony", "critical minerals",
            "銅價", "精煉銅", "銅關稅", "期銅", "copper"]],   // 12-31: market_now() shows copper futures for this tag
  ["電力", ["電網", "核能", "核電", "電價", "小型模組化反應爐", "nuclear power", "nuclear energy", "nuclear plant", "nuclear reactor", "SMR", "power grid",
            "electricity demand", "power demand"]],   // not bare "nuclear" (Iran's programme) or "utilities"
  ["記憶體", ["記憶體", "DRAM", "HBM", "NAND", "memory chip", "memory chips", "Micron", "SK Hynix", "Samsung Electronics",
              "海力士", "三星電子", "美光", "長鑫存儲", "CXMT"]],   // 12-29: Chinese headlines on the Korean makers' China-fab licences had no tag
  ["利率", ["聯準會", "央行", "利率", "降息", "升息", "公債", "殖利率", "Fed", "Federal Reserve", "interest rate", "interest rates",
            "rate cut", "rate hike", "Treasury", "Treasuries", "yield", "yields", "bond", "bonds", "monetary policy"]],
  ["油價", ["油價", "原油", "石油", "OPEC", "天然氣", "oil", "crude", "natural gas"]],
  ["匯率", ["美元", "匯率", "日圓", "日元", "新台幣", "人民幣", "dollar", "yen", "currency", "currencies"]],
  ["黃金", ["黃金", "金價", "gold"]],
  ["科技", ["AI", "人工智慧", "輝達", "晶片", "半導體", "Nvidia", "chip", "chips", "semiconductor", "TSMC", "credit limit", "credit limits", "neocloud", "CoreWeave",
            "資料中心", "算力", "data center", "data centers", "data centre", "data centres", "computing power"]],
  ["地緣", ["關稅", "制裁", "戰爭", "飛彈", "台海", "古巴", "哈瓦那", "委內瑞拉", "Cuba", "Havana", "Venezuela", "伊朗", "以色列", "中東", "荷姆茲", "烏克蘭", "俄羅斯", "tariff", "tariffs", "adjust imports", "adjusting imports", "Section 232", "sanction",
            "sanctions", "war", "missile", "invasion", "strike", "strikes", "airstrike", "ceasefire", "Iran", "Iranian", "Israel", "Middle East", "Hormuz", "Ukraine", "Russia"]],
  // 11-21: one week, three stories of the same thread (BIS rule on remote chip use, TSMC curbing Chinese designers, Cursor and
  // Chinese AI models) — US–China tech decoupling gets its own tag
  ["美中科技", ["出口管制", "實體清單", "華為", "中芯", "DeepSeek", "中國 AI", "中國AI", "陸企", "export control", "export controls",
              "Entity List", "Huawei", "SMIC", "Chinese AI", "Chinese models", "Chinese chip", "Chinese chips", "China AI", "China chip",
              "China chips", "chip curbs", "chip bill", "chip export", "chip exports", "AI chips to China", "tech war", "decoupling", "CCP", "PRC",
              "中共", "美中"]],   // not bare "China": too much noise
  // 11-28: Beijing's market-support statements move Hong Kong and mainland stocks (and Taiwan's China-exposed names) the same day
  ["陸港股", ["港股", "陸股", "恆生", "恒生", "國務院", "國家隊", "中央匯金", "滬深", "Hang Seng", "Hong Kong stocks", "China stocks",
             "Chinese stocks", "State Council", "CSI 300", "national team", "Central Huijin", "STAR Market", "Shanghai Composite"]],
  ["分析師", ["調降評等", "調升評等", "price target", "downgrade", "downgrades", "downgraded", "upgrade", "upgrades", "upgraded"]],
  ["人事", ["辭職", "辭任", "下台", "接任", "執行長", "resigns", "steps down", "CEO"]],
  ["就業物價", ["通膨", "物價", "CPI", "就業", "非農", "失業", "inflation", "jobs", "payrolls", "unemployment"]],
  // 12-22 blind-spot review: 網通股 (中磊、智易、啟碁、合勤控、普萊德) went limit-up 12/21 and 12/22 on the US post-quantum (PQC)
  // rules (NSA advisory 12/2, CNSA 2.0 purchases from 2027-01-01) and no tag kept those headlines, so the general feeds dropped them.
  // 12-31: 「MyData逾45萬戶戶籍資料疑外洩」 (Taiwan's ministry, 12/29; 資安股 limit-up on 12/30) had none of the words.  Not bare 外洩 (gas leaks) nor 個資 (「18 個資料中心」).
  // Same words as the 資安 thread in wsb/analytics/threads.py; not bare "hack" / "breach" (sports and politics noise).
  ["資安", ["資安", "駭客", "遭駭", "網攻", "勒索軟體", "後量子", "抗量子", "量子密碼", "密碼學", "網通", "個資外洩", "個資恐", "個資遭", "個資可能", "個資疑", "戶籍資料", "MyData", "cybersecurity", "cyberattack",
           "cyberattacks", "hackers", "hacked", "ransomware", "data breach", "zero-day", "post-quantum", "PQC", "quantum-safe", "CNSA",
           "cryptography", "encryption"]],
];
const MAX_AGE_H = 36;
const TTL = 120;
const ASCII = /^[ -~’]+$/;
const esc = (k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// one regex per tag for the English keywords (whole word, any case) + the Chinese ones as plain substrings
const RX = TAGS.map(([z, ks]) => {
  const en = ks.filter((k) => ASCII.test(k)), zh = ks.filter((k) => !ASCII.test(k));
  return [z, en.length ? new RegExp("(^|[^A-Za-z])(?:" + en.map(esc).join("|") + ")(?![A-Za-z])", "i") : null, zh];
});

export function tag(t) {                          // "AI" must not match "said"; "國AI監" still counts
  return RX.filter(([, rx, zh]) => (rx && rx.test(t)) || zh.some((k) => t.includes(k))).map(([z]) => z);
}

const unesc = (x) => {
  if (x.indexOf("<") >= 0) x = x.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1").replace(/<[^>]+>/g, "");
  if (x.indexOf("&") >= 0) {
    x = x.replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16))).replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(+n))
      .replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  }
  return x.replace(/\s+/g, " ").trim();
};

const PICK = {};
const pickRx = (tg) => PICK[tg] || (PICK[tg] = new RegExp("<" + tg + "[^>]*>([\\s\\S]*?)</" + tg + ">"));

export function parse(xml, f) {
  const out = [];
  const items = [];                                 // only the first 40: a feed can carry 70, and this runs on every cache miss
  const open = /<(item|entry)[\s>]/g;
  for (let m; items.length < 40 && (m = open.exec(xml));) {
    const end = xml.indexOf("</" + m[1] + ">", m.index);
    if (end < 0) break;
    items.push(xml.slice(m.index, end));
    open.lastIndex = end;
  }
  for (const it of items) {
    const pick = (tg) => { const m = it.match(pickRx(tg)); return m ? unesc(m[1]) : ""; };
    const t = pick("title");
    let u = pick("link");
    if (!u) { const m = it.match(/<link[^>]*href="([^"]+)"/); u = m ? m[1] : ""; }
    u = u.replace(/^http:\/\//, "https://");
    const d = Date.parse(pick("pubDate") || pick("updated") || pick("dc:date") || pick("published"));
    if (!t || !/^https:\/\//.test(u) || !d) continue;
    const tags = tag(t);
    if (!f.all && !tags.length && !f.biz) continue;
    if (f.only && !tags.some((g) => f.only.includes(g))) continue;
    const x = { t, u, s: f.s, o: f.o || f.s, ts: Math.floor(d / 1000), lang: f.lang, off: !!f.off, tags };
    if (!f.all && !tags.length) x.q = true;          // a business-desk headline without a market tag: counted in bursts(), not listed
    out.push(x);
  }
  return out;
}

// ---- 台股重大訊息（2026-12-04）：公開資訊觀測站的官方即時 RSS（Big5，列出前一日 17:30 以後所有公司的重大訊息）。
// 只留 /sec_watch.json 的 tw（本站公開追蹤的台股，不含任何持股）；標題只有「(2330)台積電-重大訊息」，主旨在 description。
// 標紅類別與 wsb/data/mops_rt.py 的 RULES 等級 2 相同（主旨關鍵字比對，不是讀懂內容）；法說會邀請、股東會這類例行公告不列。
export const MOPS = "https://mopsov.twse.com.tw/nas/rss/mopsrss201001.xml";
const MOPS_RED = [
  ["營運事故", /火災|爆炸|災害|地震|停工|停產|停電|毒化|外洩|資安|遭駭|駭客|網路攻擊/],
  ["財務危機", /退票|違約|無法(?:償還|清償)|重整|破產|解散|停止買賣|終止上市|終止上櫃|變更交易方法|全額交割|繼續經營/],
  ["司法與裁罰", /搜索|約談|起訴|檢調|羈押|訴訟|仲裁|假扣押|假處分|裁罰|罰鍰|處分書/],
  ["高層異動", /(?:董事長|總經理|執行長|財務長|財務主管|會計主管|稽核主管|發言人).{0,12}(?:異動|辭任|辭職|解任|請辭|變動|逝世|新任|接任)/],
  ["澄清媒體報導", /澄清|媒體報導|報導/],
  ["更正財報", /(?:更正|重編|補正).{0,20}(?:財務報告|財報|營收|損益)|會計師.{0,12}(?:保留意見|否定意見|無法表示)/],
];
const MOPS_ROUTINE = /法人說明會|法說|受邀參加|業績發表|股東會|股東常會|更名|背書保證|資金貸與|董事會決議召開|停止過戶/;
// 12-04 live check: 金控 file several 「代子公司…取得／處分…公司債」 a day — treasury trades of a subsidiary, not company news
const MOPS_SUB_BOND = /代.{0,4}子公司.{0,60}(?:取得|處分).{0,60}(?:公司債|金融債|債券|票券|受益憑證|基金)/;

export function parseMops(xml, tw) {
  const out = [];
  if (!xml || !tw) return out;
  const open = /<item[\s>]/g;
  for (let m; out.length < 40 && (m = open.exec(xml));) {
    const end = xml.indexOf("</item>", m.index);
    if (end < 0) break;
    const it = xml.slice(m.index, end);
    open.lastIndex = end;
    const pick = (tg) => { const x = it.match(pickRx(tg)); return x ? unesc(x[1]) : ""; };
    const h = pick("title").match(/^\(([0-9A-Za-z]{4,6})\)\s*(.*?)\s*-\s*重大訊息/);
    if (!h || !tw[h[1]]) continue;
    const subj = pick("description"), u = pick("link").replace(/^http:\/\//, "https://"), d = Date.parse(pick("pubDate"));
    if (!subj || !/^https:\/\//.test(u) || !d) continue;
    const red = MOPS_RED.find(([, rx]) => rx.test(subj));
    if (!red && (MOPS_ROUTINE.test(subj) || MOPS_SUB_BOND.test(subj))) continue;
    const tags = ["台股"].concat(red && red[0] === "高層異動" ? ["人事"] : []);
    out.push({ t: tw[h[1]] + "（" + h[1] + "）" + (red ? "〔" + red[0] + "〕" : "") + "：" + subj, u, s: "公開資訊觀測站", o: "mops",
               ts: Math.floor(d / 1000), lang: "zh", off: true, tags, sym: h[1] + ".TW", lv: red ? 2 : 1 });
  }
  return out;
}

// Big5 bytes → text; null when this runtime's TextDecoder has no Big5 (then the feed is simply skipped)
export function big5(buf) {
  try { return new TextDecoder("big5").decode(buf); } catch (e) { return null; }
}

// every item once, newest first: SEC alerts live 72 h, headlines 36 h; the same title from two feeds of one newsroom counts once
export function dedupe(lists, nowSec) {
  const seen = new Set();
  return lists.flat().filter((x) => nowSec - x.ts < (x.alert ? 72 : MAX_AGE_H) * 3600 && x.ts <= nowSec + 600)
    .sort((a, b) => b.ts - a.ts)
    .filter((x) => { const k = x.alert ? x.u : x.t.replace(/\s+/g, "").slice(0, 40); if (seen.has(k)) return false; seen.add(k); return true; });
}

export function merge(lists, nowSec) {
  const all = dedupe(lists, nowSec);
  const al = all.filter((x) => x.alert).slice(0, 10);              // SEC alerts are never pushed out by a busy news day
  // 11-21: official sources (central banks, the House China committee…) likewise — the committee's 11/20 report was cut by the
  // 60-newest cap, so neither the page nor the story-thread archive saw it
  // 12-04: 台股重大訊息 at most 4 of those 10 slots (red ones first), so a busy filing evening never hides the central banks
  const mo = all.filter((x) => !x.alert && x.o === "mops").sort((a, b) => (b.lv || 0) - (a.lv || 0) || b.ts - a.ts).slice(0, 4);
  const of = mo.concat(all.filter((x) => !x.alert && x.off && !x.q && x.o !== "mops")).slice(0, 10);
  const rest = all.filter((x) => !x.alert && !x.off && !x.q).slice(0, 60 - al.length - of.length);
  return al.concat(of, rest).sort((a, b) => b.ts - a.ts);
}

// ---- 多家媒體同時報導（2026-11-14）：45 分鐘內有好幾家不同的新聞編輯室報導同一家公司（2 家以上）或同一件事（3 家以上），
// 而且至少是它前 6 小時最熱鬧那 45 分鐘的兩倍（天天上新聞的公司要比平常多一倍才算），就算一則「突發」，列 3 小時。
// 同一件事的判斷不用 AI：
//   * 公司：標題出現追蹤公司的中文名或英文名（/sec_watch.json 的 names，建置時產生）
//   * 事件：標題同時出現下面兩個主題，其中至少一個是「發生了什麼」（e）；只有「誰」加「哪個市場」（例如 聯準會＋美債）每天都有，不算
// 對得上只代表很多家同時在報，不代表消息是真的，也不代表市場一定會動。
export const TOPICS = [
  ["攻擊", "e", ["空襲", "飛彈", "開戰", "襲擊", "轟炸", "airstrike", "airstrikes", "missile", "missiles", "attack", "attacks", "invasion", "invades", "bombing", "strikes on",
    // 12-28: the US strike on Havana ran in ten newsrooms and no burst fired: Cuba was not a topic, and "strike on" (singular), "US strikes",
    // 「美攻古巴」 were not attack words. Not bare "strike": labour strikes.
    "strike on", "strike against", "strikes against", "military strike", "military strikes", "precision strike", "precision strikes",
    "air strike", "air strikes", "US strikes", "U.S. strikes", "US strike", "U.S. strike", "精準打擊", "軍事打擊", "美軍打擊", "美打擊", "美攻", "動武"]],
  ["停火", "e", ["停火", "和談", "ceasefire", "truce", "peace deal", "peace talks"]],
  ["關稅", "e", ["關稅", "tariff", "tariffs"]],
  ["制裁", "e", ["制裁", "出口管制", "sanction", "sanctions", "export controls", "export curbs"]],
  ["降息", "e", ["降息", "rate cut", "rate cuts", "cuts rates", "cut rates"]],
  ["升息", "e", ["升息", "rate hike", "rate hikes", "raises rates", "hikes rates"]],
  ["人事", "e", ["辭職", "辭任", "請辭", "下台", "免職", "撤換", "resigns", "resign", "resignation", "steps down", "ousted", "fired", "removal", "removed", "sacked"]],
  ["違約", "e", ["破產", "違約", "倒閉", "bankruptcy", "bankrupt", "Chapter 11", "default", "defaults", "collapse", "collapses"]],
  ["暴跌", "e", ["崩盤", "暴跌", "重挫", "熔斷", "plunge", "plunges", "plunged", "crash", "crashes", "selloff", "sell-off", "rout", "tumble", "tumbles", "circuit breaker", "halted"]],
  ["關門", "e", ["政府關門", "shutdown"]],
  ["收購", "e", ["收購", "併購", "acquire", "acquires", "acquisition", "merger", "takeover", "buyout"]],
  ["裁員", "e", ["裁員", "layoffs", "job cuts"]],
  ["天災", "e", ["地震", "海嘯", "earthquake", "tsunami"]],
  ["伊朗", "a", ["伊朗", "德黑蘭", "Iran", "Iranian", "Tehran"]],
  ["以色列", "a", ["以色列", "Israel", "Israeli"]],
  ["荷姆茲", "a", ["荷姆茲", "Hormuz"]],
  ["俄羅斯", "a", ["俄羅斯", "普丁", "蒲亭", "Russia", "Russian", "Putin"]],
  ["烏克蘭", "a", ["烏克蘭", "Ukraine", "Ukrainian"]],
  ["中國", "a", ["中國", "北京", "習近平", "China", "Chinese", "Beijing", "Xi Jinping"]],
  ["台灣", "a", ["台灣", "臺灣", "台海", "Taiwan"]],
  ["日本", "a", ["日本", "日銀", "Japan", "Japanese", "BOJ"]],
  ["北韓", "a", ["北韓", "North Korea"]],
  ["古巴", "a", ["古巴", "哈瓦那", "Cuba", "Havana"]],                       // not "Cuban": Mark Cuban
  ["委內瑞拉", "a", ["委內瑞拉", "Venezuela", "Venezuelan", "Caracas"]],
  ["葉門", "a", ["葉門", "胡塞", "青年運動", "Yemen", "Houthi", "Houthis"]],
  ["川普", "a", ["川普", "白宮", "Trump", "White House"]],
  ["聯準會", "a", ["聯準會", "鮑爾", "Fed", "Federal Reserve", "Powell", "FOMC"]],
  ["歐洲央行", "a", ["歐洲央行", "ECB", "Lagarde"]],
  ["產油國", "a", ["OPEC", "沙烏地", "Saudi"]],
  ["原油", "m", ["油價", "原油", "oil", "crude", "Brent"]],
  ["黃金", "m", ["黃金", "金價", "gold"]],
  ["銅", "m", ["銅價", "精煉銅", "銅關稅", "期銅", "copper"]],           // 12-31: "Copper Jumps After U.S. Imposes New Tariff" paired with nothing
  ["美債", "m", ["公債", "殖利率", "美債", "Treasury", "Treasuries", "yields", "bond market"]],
  ["美元", "m", ["美元", "匯率", "日圓", "dollar", "yen"]],
  ["股市", "m", ["美股", "台股", "股市", "標普", "那斯達克", "道瓊", "stocks", "Wall Street", "S&P 500", "Nasdaq", "Dow"]],
];
// English keyword → regex source: a lower-case keyword also matches with a capital first letter ("Tariffs"); names stay case-sensitive ("Fed")
const kwSrc = (k) => (/^[a-z]/.test(k) ? "[" + k[0].toUpperCase() + k[0] + "]" + esc(k.slice(1)) : esc(k));
const TRX = TOPICS.map(([id, kind, ks]) => {
  const en = ks.filter((k) => ASCII.test(k)), zh = ks.filter((k) => !ASCII.test(k));
  return [id, kind, en.length ? new RegExp("(^|[^A-Za-z])(?:" + en.map(kwSrc).join("|") + ")(?![A-Za-z])") : null, zh];
});
export const B_WIN = 45 * 60, B_KEEP = 3 * 3600, B_QUIET = 6 * 3600, B_MIN = { co: 2, topic: 3 };

// names: {SYM: [中文名, "English|Other spelling"]} → one regex for all English names, one for all Chinese names
export function matcher(names) {
  const en = new Map(), zh = new Map();
  for (const [sym, v] of Object.entries(names || {})) {
    if (v[0]) zh.set(v[0], sym);
    for (const a of String(v[1] || "").split("|")) if (a) en.set(a, sym);
  }
  const alt = (m) => [...m.keys()].sort((a, b) => b.length - a.length).map(esc).join("|");
  return { en, zh, enRx: en.size ? new RegExp("(?:^|[^A-Za-z0-9])(" + alt(en) + ")(?![A-Za-z0-9])", "g") : null,
           zhRx: zh.size ? new RegExp(alt(zh), "g") : null };
}

// what a headline is about: ["co:NVDA", "伊朗+攻擊", …]
export function sigs(t, m) {
  const out = new Set();
  if (m && m.enRx) for (const x of t.matchAll(m.enRx)) out.add("co:" + m.en.get(x[1]));
  if (m && m.zhRx) for (const x of t.matchAll(m.zhRx)) out.add("co:" + m.zh.get(x[0]));
  const tp = TRX.filter(([, , rx, zh]) => (rx && rx.test(t)) || zh.some((k) => t.includes(k)));
  for (let i = 0; i < tp.length; i++) for (let j = i + 1; j < tp.length; j++) {
    if (tp[i][1] === "e" || tp[j][1] === "e") out.add(tp[i][0] + "+" + tp[j][0]);
  }
  return [...out];
}

// newsrooms that carried it, counted in the busiest 45-minute stretch of a list
function busiest(xs) {
  let best = 0;
  for (let i = 0; i < xs.length; i++) {
    const s = new Set();
    for (let j = i; j < xs.length && xs[j].ts - xs[i].ts <= B_WIN; j++) s.add(xs[j].o || xs[j].s);
    if (s.size > best) best = s.size;
  }
  return best;
}

export function bursts(items, now, names, labels, min = B_MIN) {
  const m = matcher(names);
  const by = new Map();
  for (const x of items) {
    if (x.alert || now - x.ts > B_KEEP + B_WIN + B_QUIET || x.ts > now + 600) continue;
    for (const k of sigs(x.t, m)) { if (!by.has(k)) by.set(k, []); by.get(k).push(x); }
  }
  const out = [];
  for (const [key, all] of by) {
    const co = key.startsWith("co:"), sym = co ? key.slice(3) : "", need = co ? min.co : min.topic;
    const xs = all.slice().sort((a, b) => a.ts - b.ts);
    let hit = null;
    for (let i = 0; i < xs.length && !hit; i++) {                    // the first 45 minutes in the last 3 hours where it took off
      if (now - xs[i].ts > B_KEEP) continue;
      const end = xs[i].ts, win = xs.filter((x) => x.ts <= end && end - x.ts <= B_WIN);
      const n = new Set(win.map((x) => x.o || x.s)).size;
      if (n < need) continue;
      const start = win[0].ts;
      const base = busiest(xs.filter((x) => x.ts < start && start - x.ts <= B_QUIET));
      if (n >= 2 * base) hit = { start, n0: n, base };               // a name that is in the news all day needs twice its usual
    }
    if (!hit) continue;
    const story = xs.filter((x) => x.ts >= hit.start);
    const first = new Map();                                         // one headline per newsroom, the earliest
    for (const x of story) if (!first.has(x.o || x.s)) first.set(x.o || x.s, x);
    const heads = [...first.values()].sort((a, b) => (a.lang === "zh" ? 0 : 1) - (b.lang === "zh" ? 0 : 1) || a.ts - b.ts);
    const last = story[story.length - 1].ts;
    out.push({ key, kind: co ? "co" : "topic", sym, label: co ? ((labels || {})[sym] || sym) + "（" + sym + "）" : key.replace("+", "＋"),
               n: first.size, base: hit.base, first: hit.start, last, mins: Math.max(1, Math.round((last - hit.start) / 60)),
               sources: heads.map((x) => x.s), tags: [...new Set(story.flatMap((x) => x.tags || []))],
               items: heads.slice(0, 5).map((x) => ({ t: x.t, u: x.u, s: x.s, ts: x.ts, lang: x.lang })), _u: new Set(story.map((x) => x.u)) });
  }
  // the same headlines usually light several pairs (伊朗+攻擊, 以色列+攻擊): keep the company, then the one more newsrooms carry
  out.sort((a, b) => (b.kind === "co") - (a.kind === "co") || b.n - a.n || b._u.size - a._u.size);
  const keep = [];
  for (const b of out) {
    if (keep.some((k) => [...b._u].filter((u) => k._u.has(u)).length >= 2)) continue;
    keep.push(b);
  }
  return keep.slice(0, 6).map(({ _u, ...b }) => b).sort((a, b) => b.first - a.first);
}

// ---- 央行非例行動作（2026-11-14）：聯準會、歐洲央行、日本央行的官方公告，標題出現「緊急、臨時、非例行、聯合行動、換匯額度、
// 流動性工具」這類字，或聯準會在排定的會議日（/sec_watch.json 的 fomc，建置時產生）以外發利率聲明，就標 alert、kind=cb。
// 用關鍵字比對標題，不是 AI；例行的統計、演講、會議日的聲明都不會中。
const CB = new Set(["fed", "ecb", "boj"]);
const CB_RX = /unscheduled|emergency|extraordinary|ad hoc|inter-?meeting|coordinated (?:central bank )?action|swap lines?|liquidity (?:facility|measures|operations?|provision)|special (?:funds-supplying|operations)|temporary [^.]{0,40}facility|\bintervention\b/i;

export function cbSurprise(x, fomc) {
  if (!x || !x.off || !CB.has(x.o)) return false;
  if (CB_RX.test(x.t)) return true;
  if (x.o === "fed" && /FOMC statement/i.test(x.t) && Array.isArray(fomc) && fomc.length) {
    const day = new Date((x.ts - 5 * 3600) * 1000).toISOString().slice(0, 10);     // US Eastern date, near enough for a date test
    return !fomc.includes(day);
  }
  return false;
}

// ---- SEC 重大申報警報：SEC 最新 8-K 清單（官方 Atom，約最近 100 份）裡，追蹤公司（/sec_watch.json，建置時產生）申報第 5.02 項
// （董事或高階主管離職、任命、薪酬安排）或下面幾種少見的項目，就列成一則官方新聞並標 alert；人事申報會點進原文判斷是哪一種。
// 另外讀最新的 Schedule 13D（有人持股逾 5% 而且不排除介入經營）。規則和 wsb/data/sec_officers.py 相同。
const SEC_FEED = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&company=&dateb=&owner=include&count=100&output=atom";
const SEC_13D = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=SCHEDULE+13D&company=&dateb=&owner=include&count=100&output=atom";
// 2026-11-29: Form 425 = a company's public communication about a pending merger (CrowdStrike–Zscaler 11-23 was missed).
// One deal files many 425s, so it is listed (not pinned), one line per company per day; the signed agreement itself (8-K 1.01)
// is pinned by the build (sec_officers 1.01M → sec_alerts.json).
const SEC_425 = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=425&company=&dateb=&owner=include&count=100&output=atom";
// 2026-12-05: late-filing notices (NVIDIA's NT 10-Q of 12-04 16:45 ET — material weaknesses, controls conclusions no longer
// relied on) only reached the pinned list at the next build; the live list read 8-K / 13D / 425 only.  Same rules as
// wsb/data/sec_officers.parse_nt / nt_flags / title_of.
const SEC_NT = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=NT&company=&dateb=&owner=include&count=100&output=atom";
const NT_FLAGS = [["material weakness", "重大內控缺失"], ["investigation", "調查中"], ["no longer be relied", "先前結論不可再信賴"],
  ["restate", "可能重編財報"], ["export control", "出口管制"], ["subpoena", "收到傳票"], ["resign", "有人辭職"]];
const NT_SERIOUS = new Set(["重大內控缺失", "調查中", "先前結論不可再信賴", "可能重編財報"]);
const NT_WHAT = { "NT 10-Q": "季報", "NT 10-K": "年報", "NT 20-F": "年報" };
const SEC_UA = "WallStreet Sentinel research site https://wallstreet-sentinel.pages.dev";

const ITEMS = { "1.03": "破產或接管", "1.05": "重大資安事件", "2.06": "重大資產減損", "3.01": "收到下市或不符上市規定通知",
  "4.02": "過去財報不可再信賴（須重編）", "2.04": "債務被要求提前清償（觸發違約或加速條款）", "5.01": "公司控制權變動",
  "2.05": "裁員或關廠重整（認列退出成本）", "2.01": "完成重大收購或資產出售", "5.02": "高層人事異動" };
export const SEV = { "1.03": 4, "1.05": 4, "2.06": 4, "3.01": 4, "4.02": 4, "2.04": 4, "5.01": 4, "2.05": 3, "2.01": 2, "13D": 3, "13D/A": 1 };
const sev502 = (t) => (/離職|復職/.test(t) ? 2 : 0) + (/執行長|財務長|董事長/.test(t) ? 1 : 0);

// 2026-12-30: the SEC list prints no line for item 1.05 (Alphabet 12-29 09:24 ET, Gemini code stolen, was dropped here and in the
// build).  A watched company's 8-K without any item gets its items from the filing's own index page.  An 8-K with 1.05 plus other
// items looks complete here; the build (sec_officers.read_items) reads the index page of every watched 8-K and covers that case.
export async function fillItems(xml, watch, read) {
  let n = 0;
  for (const e of xml.match(/<entry>[\s\S]*?<\/entry>/g) || []) {
    const cm = e.match(/<title>[\s\S]*?\((\d{10})\)[\s\S]*?<\/title>/), u = (e.match(/<link[^>]*href="([^"]+)"/) || [])[1];
    if (!cm || !u || !watch[String(parseInt(cm[1], 10))] || /Item \d\.\d\d/.test(e) || ++n > 3) continue;
    let page = "";
    try { page = await read(u.replace(/^http:\/\//, "https://")); } catch (err) { continue; }
    const its = page.replace(/<[^>]+>/g, " ").split("Document Format Files")[0].match(/Item \d\.\d\d/g) || [];
    if (its.length) xml = xml.replace(e, () => e.replace("</summary>", () => " " + its.join(" ") + "</summary>"));
  }
  return xml;
}

export function parseSec(xml, watch) {
  const out = [];
  for (const e of xml.match(/<entry>[\s\S]*?<\/entry>/g) || []) {
    const sum = unesc((e.match(/<summary[^>]*>([\s\S]*?)<\/summary>/) || [])[1] || "");
    const have = (sum.match(/Item (\d\.\d\d)/g) || []).map((x) => x.slice(5));
    const rare = have.filter((i) => i !== "5.02" && ITEMS[i]).sort((a, b) => SEV[b] - SEV[a]);
    const item = rare[0] || (have.includes("5.02") ? "5.02" : null);
    if (!item) continue;
    const title = unesc((e.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || "");
    const cm = title.match(/\((\d{10})\)/);
    if (!cm) continue;
    const hit = watch[String(parseInt(cm[1], 10))];
    if (!hit) continue;
    const u = ((e.match(/<link[^>]*href="([^"]+)"/) || [])[1] || "").replace(/^http:\/\//, "https://");
    const d = Date.parse((e.match(/<updated>([^<]+)<\/updated>/) || [])[1] || "");
    if (!/^https:\/\/www\.sec\.gov\//.test(u) || !d) continue;
    out.push({ t: `SEC 申報：${hit[1]}（${hit[0]}）${ITEMS[item]}（8-K 第 ${item} 項）`, u, s: "SEC 申報", ts: Math.floor(d / 1000),
               lang: "zh", off: true, tags: ["美股", item === "5.02" ? "人事" : "重大申報"], alert: true, sym: hit[0], item,
               sev: item === "5.02" ? 0 : SEV[item] });
  }
  return out;
}

// Schedule 13D: one filing = two entries (Subject = the company held, Filed by = the holder).  A new 13D is an alert;
// a 13D/A (an update to an old one) is listed but not pinned, unless the build read its cover page and the holder moved ≥ 1 point
// or fell below 5 % (sec_officers.holder_move; merged from sec_alerts.json below).
export function parse13d(xml, watch) {
  const by = new Map();
  for (const e of xml.match(/<entry>[\s\S]*?<\/entry>/g) || []) {
    const title = unesc((e.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || "");
    const m = title.match(/^SCHEDULE 13D(\/A)?\s*-\s*(.*?)\s*\((\d{10})\)\s*\((Subject|Filed by)\)/);
    const acc = (e.match(/accession-number=([\d-]+)/) || [])[1];
    const u = ((e.match(/<link[^>]*href="([^"]+)"/) || [])[1] || "").replace(/^http:\/\//, "https://");
    const d = Date.parse((e.match(/<updated>([^<]+)<\/updated>/) || [])[1] || "");
    if (!m || !acc || !d || !/^https:\/\/www\.sec\.gov\//.test(u)) continue;
    if (!by.has(acc)) by.set(acc, { form: m[1] ? "13D/A" : "13D", ts: Math.floor(d / 1000), filer: "", cik: "", u: "" });
    const r = by.get(acc);
    if (m[4] === "Subject") { r.cik = String(parseInt(m[3], 10)); r.u = u; } else if (!r.filer) r.filer = m[2].trim();
  }
  const out = [];
  for (const r of by.values()) {
    const hit = watch[r.cik];
    if (!hit || !r.u) continue;
    const who = r.filer || "有股東";
    out.push({ t: r.form === "13D" ? `SEC 申報：${who} 申報持有 ${hit[1]}（${hit[0]}）逾 5% 股權，不排除介入經營（Schedule 13D）`
                 : `SEC 申報：${who} 更新對 ${hit[1]}（${hit[0]}）的大股東持股申報（Schedule 13D/A）`,
               u: r.u, s: "SEC 申報", ts: r.ts, lang: "zh", off: true, tags: ["美股", "大股東"], alert: r.form === "13D", sym: hit[0],
               item: r.form, sev: SEV[r.form] });
  }
  return out;
}

export function parse425(xml, watch) {
  const by = new Map();
  for (const e of xml.match(/<entry>[\s\S]*?<\/entry>/g) || []) {
    const title = unesc((e.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || "");
    const m = title.match(/^425\s*-\s*(.*?)\s*\((\d{10})\)\s*\((Subject|Filed by)\)/);
    const acc = (e.match(/accession-number=([\d-]+)/) || [])[1];
    const u = ((e.match(/<link[^>]*href="([^"]+)"/) || [])[1] || "").replace(/^http:\/\//, "https://");
    const d = Date.parse((e.match(/<updated>([^<]+)<\/updated>/) || [])[1] || "");
    if (!m || !acc || !d || !/^https:\/\/www\.sec\.gov\//.test(u)) continue;
    if (!by.has(acc)) by.set(acc, { ts: Math.floor(d / 1000), subj: "", subjName: "", filer: "", filerCik: "", u });
    const r = by.get(acc);
    if (m[3] === "Subject") { r.subj = String(parseInt(m[2], 10)); r.subjName = m[1].trim(); r.u = u; }
    else if (!r.filer) { r.filer = m[1].trim(); r.filerCik = String(parseInt(m[2], 10)); }
  }
  const out = [], seen = new Set();
  for (const r of [...by.values()].sort((a, b) => a.ts - b.ts)) {
    const hit = watch[r.subj] || watch[r.filerCik];
    if (!hit) continue;
    const day = new Date((r.ts - 5 * 3600) * 1000).toISOString().slice(0, 10);   // US Eastern date, near enough
    if (seen.has(hit[0] + day)) continue;
    seen.add(hit[0] + day);
    const other = watch[r.subj] ? (r.filer && r.filerCik !== r.subj ? r.filer : "") : r.subjName;
    out.push({ t: `SEC 申報：${hit[1]}（${hit[0]}）併購案的公開說明文件（Form 425${other ? "，另一方：" + other : ""}）`, u: r.u, s: "SEC 申報",
               ts: r.ts, lang: "zh", off: true, tags: ["美股", "併購"], alert: false, sym: hit[0], item: "425", sev: 2 });
  }
  return out;
}

export function ntTitle(sym, zh, form, flags) {
  const said = flags && flags.length ? "；文件寫到：" + flags.join("、") : "";
  return `SEC 申報：${zh}（${sym}）來不及在期限內交${NT_WHAT[form]}，申請延期（${form}）${said}`;
}

export function ntFlags(text) {
  const low = (text || "").toLowerCase();
  const i = low.indexOf("part iii");
  const seg = i >= 0 ? low.slice(i, i + 8000) : low.slice(0, 8000);
  return NT_FLAGS.filter(([en]) => seg.includes(en)).map(([, zh]) => zh);
}

// NT 10-Q / NT 10-K / NT 20-F of a tracked company (amendments and fund forms such as NT-NCEN are left out): pinned, severity 3,
// raised to 4 when the notice itself admits a weakness, a probe, non-reliance or a restatement (read in secItems)
export function parseNt(xml, watch) {
  const out = [];
  for (const e of xml.match(/<entry>[\s\S]*?<\/entry>/g) || []) {
    const title = unesc((e.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || "");
    const m = title.match(/^(NT 10-Q|NT 10-K|NT 20-F)(\/A)?\s*-\s*.*?\((\d{10})\)/);
    const u = ((e.match(/<link[^>]*href="([^"]+)"/) || [])[1] || "").replace(/^http:\/\//, "https://");
    const d = Date.parse((e.match(/<updated>([^<]+)<\/updated>/) || [])[1] || "");
    if (!m || m[2] || !d || !/^https:\/\/www\.sec\.gov\//.test(u)) continue;
    const hit = watch[String(parseInt(m[3], 10))];
    if (!hit) continue;
    out.push({ t: ntTitle(hit[0], hit[1], m[1], []), u, s: "SEC 申報", ts: Math.floor(d / 1000), lang: "zh", off: true,
               tags: ["美股", "延遲申報"], alert: true, sym: hit[0], item: m[1], sev: 3, zh: hit[1] });
  }
  return out;
}

// the notice is the first document listed on its filing index page
export function firstDoc(html) {
  const m = (html || "").match(/href="(?:\/ix\?doc=)?(\/Archives\/edgar\/data\/[^"]+?\.htm)"/);
  return m ? m[1] : "";
}

// what the filing says (same rules as wsb/data/sec_officers.kind — change both together; tests/test_sec_officers.py runs the
// same cases through both).  2026-12-10: NVIDIA 「執行長離職」 was a pay filing recounting November's resignation, Constellation's
// CEO only handed over the President title, Accenture's was the head of the Americas, Lowe's was an option grant.
const MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December";
const LEAVE = /\bresign(?:s|ed|ing|ation)?\b|\bstep(?:s|ped|ping)? down\b|\bdepart(?:s|ed|ing|ure)?\b|\bwill not stand\b|not (?:to )?stand for re-?election|\bleav(?:e|es|ing) the company\b|\bcease[sd]? to (?:serve|be)\b/i;
const LEAVE_SOFT = /\bretir(?:e|es|ed|ing|ement)\b|\bterminat(?:e|es|ed|ing|ion)\b/i;
const IF_RX = /\bif\b|\bin the event\b|\bwithout cause\b|\bgood reason\b|\bseverance\b|\bdisability\b|\beligib|\bqualifying\b|\bvest/i;
const JOIN = /\b(?:appoint(?:s|ed|ing|ment|ments)?|named(?! executive)|elect(?:s|ed|ion)?|promot(?:e|es|ed|ion)|succeed(?:s|ed)?)\b/i;
const BACK = /\breinstat(?:e|es|ed|ing|ement)\b/i;
const BIO = /\b(?:until|before|prior to|following|after|since)\b[^.;]{0,30}\b(?:his|her|their|he|she)\b[^.;]{0,25}\b(?:retire|resign|depart|step)|\bhas served\b|\bserved as\b|\bformer(?:ly)?\b/i;
const TOLD = /\b(?:notified|announced|informed|gave notice|decision|intent(?:ion)?)\b/i;
const PAY = /compensat|bonus|award|salary|incentive|equity grant|option/i;
const KEEPS = /\b(?:remain|continu\w+)(?:\s+(?:in|to|his|her|their|serve|serving|role|roles|position|service|employment|with|the|company|until))*\s+as\s+[^.;,]*/gi;
const CEO = /Chief Executive Officer|\bCEO\b/;
const UNIT = [/(?:Chief Executive Officer|\bCEO\b)\s*[—–-]\s*[A-Z]\w+/,
  /(?:Chief Executive Officer|\bCEO\b),?\s+(?:of|for)\s+(?:the |its |our )?(?:[A-Z][\w&]*\s+){1,5}(?:[Dd]ivision|[Ss]egment|[Bb]usiness|[Uu]nit|[Rr]egion|[Gg]roup|[Oo]perations)\b/,
  /\bPresident,\s+(?!Chief|CEO|and\b)[A-Z]\w+/];
const VP = /(?:(?:Senior|Executive|Corporate|Group)\s+)*Vice[\s-]+(?:President|Chair(?:man|woman|person)?)/gi;

const datesIn = (x) => [...x.matchAll(new RegExp(`\\b(${MONTHS})\\s+(\\d{1,2}),\\s+(20\\d\\d)\\b`, "g"))]
  .map((m) => Date.UTC(+m[3], MONTHS.split("|").indexOf(m[1]), +m[2]));

function seatOf(sent) {
  const x = sent.replace(VP, " ");
  if (/\b(?:resign\w*|retire\w*|step(?:ping)? down|depart\w*)\s+from\s+(?:its|the|our)\s+Board\b/i.test(x)) return "董事";
  if (/(?:from|on|to|of) (?:its|the|our) Board\b(?! of Directors of (?!the Company))|re-?election|as (?:a |an )?(?:independent )?director\b/i.test(x)
      && !/\bas\s+(?:the |its |our |interim )?(?:[\w’'&]+\s+){0,4}?(?:President|Chief \w+ Officer|CEO|CFO|COO|Chair)/.test(x)) return "董事";
  if (UNIT.some((r) => r.test(x))) return "部門主管";
  return CEO.test(x) ? "執行長" : /Chief Financial Officer|\bCFO\b/.test(x) ? "財務長"
    : /Chief Operating Officer|\bCOO\b/.test(x) ? "營運長" : /Chair(?:man|woman|person)? of the Board|\bChair\b/.test(x) ? "董事長"
    : /independent director|to (?:its|the|our) Board|as (?:a )?director/i.test(x) ? "董事"
    : /\bPresident\b/.test(x) ? "總裁" : /directors?\b|\bBoard\b/i.test(x) ? "董事" : "";
}

export function kind(text) {
  const i = text.search(/Item\s*5\.02/i);
  const w = (i >= 0 ? text.slice(i, i + 6000) : text.slice(0, 6000))
    .replace(/Item\s*5\.02[.:]?\s*Departure of Directors[\s\S]*?Compensatory Arrangements? of Certain Officers\.?/i, " ")
    .split(/Item\s*(?!5\.02)\d\.\d\d|\bSIGNATURES?\b/)[0].trim();
  const em = text.match(/earliest\s+event\s+reported\)?/i);
  const ev = em && em.index >= 60 ? datesIn(text.slice(em.index - 60, em.index + em[0].length + 65))[0] : 0;
  const head = w.match(/^[\s.]*((?:\([a-f]\)[\s,&]*(?:and\s+)?)+)/);
  const let_ = new Set(head ? [...head[1].matchAll(/\(([a-f])\)/g), ...w.matchAll(/(?<=[.:])\s+\(([a-f])\)\s+(?=[A-Z])/g)].map((m) => m[1]) : []);
  if (let_.size === 1 && let_.has("e")) return { what: "薪酬安排", seat: "" };
  const sents = w.split(/(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!Mrs\.)(?<!Inc\.)(?<!\bJr\.)(?<!\bSr\.)(?<!\bNo\.)(?<!\bSt\.)(?<![\s.][A-Z]\.)(?<=[.;])\s+/);
  const fresh = sents.filter((x) => { const d = ev ? datesIn(x) : []; return !(d.length && Math.max(...d) < ev - 10 * 864e5); });
  const back = fresh.find((x) => BACK.test(x)) || "";
  if (back && seatOf(back)) return { what: "復職", seat: seatOf(back) };
  const sent = let_.size && !let_.has("a") && !let_.has("b") ? "" : fresh.find((x) => (!BIO.test(x) || TOLD.test(x))
    && ((LEAVE.test(x) && !/\bif\b/.test(x)) || (LEAVE_SOFT.test(x) && !IF_RX.test(x)))) || "";
  // 12-26: a pay plan's 「may elect to defer」 is a choice: elect* alone counts only next to a seat (same in sec_officers.py)
  const joins = fresh.filter((x) => JOIN.test(x) && (seatOf(x) || [...x.matchAll(new RegExp(JOIN.source, "gi"))].some((m) => !/^elect/i.test(m[0]))));
  const join = joins.find((x) => x.length > 60) || joins[0] || "";
  if (!sent || (!seatOf(sent) && ["執行長", "財務長"].includes(seatOf(join)))) {
    return { what: join ? "任命" : fresh.some((x) => PAY.test(x)) ? "薪酬安排" : "", seat: join ? seatOf(join) : "" };
  }
  const seat = seatOf(sent.replace(KEEPS, " "));
  if (seat !== "執行長" && CEO.test((sent.match(KEEPS) || []).join(" "))) return { what: "職務調整", seat, keeps: "執行長" };
  return { what: "離職", seat };
}

// the 8-K document itself from a filing index page (the row typed 8-K), not an exhibit such as the press release
export function mainDoc(html) {
  for (const row of html.match(/<tr[\s\S]*?<\/tr>/gi) || []) {
    const m = row.match(/href="(?:\/ix\?doc=)?(\/Archives\/edgar\/data\/[^"]+?\.htm)"/);
    if (m && />\s*8-K\s*</.test(row)) return m[1];
  }
  return "";
}

// 2026-11-17: every outside fetch has its own time limit — one slow source (the SEC current-8-K list can take 20+ s) used to
// hold the whole answer, and the alert job (20 s limit) then got nothing at all.  A source past its limit is left out this time.
const tfetch = (u, opt, ms) => fetch(u, { ...opt, signal: AbortSignal.timeout(ms) });

async function secItems(ctx, watch) {
  const t0 = Date.now();
  try {
    const get = (u) => tfetch(u, { headers: { "user-agent": SEC_UA }, cf: { cacheTtl: 60 } }, 7000).then((r) => (r.ok ? r.text() : "")).catch(() => "");
    const [fx, dx, mx, nx] = await Promise.all([get(SEC_FEED), get(SEC_13D), get(SEC_425), get(SEC_NT)]);
    const ixPage = (u) => tfetch(u, { headers: { "user-agent": SEC_UA }, cf: { cacheTtl: 86400 } }, 2500).then((r) => (r.ok ? r.text() : ""));
    const items = parseSec(Date.now() - t0 < 5000 ? await fillItems(fx, watch, ixPage) : fx, watch);
    for (const x of items.filter((y) => y.item === "5.02").slice(0, 5)) {   // personnel: read the filing itself (rare)
      if (Date.now() - t0 > 5000) break;             // past the budget: keep the generic title
      try {
        const ix = await tfetch(x.u, { headers: { "user-agent": SEC_UA }, cf: { cacheTtl: 86400 } }, 3000);
        const doc = mainDoc(await ix.text());
        if (!doc) continue;
        const r = await tfetch("https://www.sec.gov" + doc, { headers: { "user-agent": SEC_UA }, cf: { cacheTtl: 86400 } }, 3000);
        const k = kind(unesc((await r.text()).replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/&mdash;/g, "—").replace(/&ndash;/g, "–").replace(/&rsquo;/g, "’")));
        if (k.what) x.t = x.t.replace("高層人事異動", (k.seat ? k.seat : "高層") + k.what + (k.keeps ? `（${k.keeps}沒有換人）` : ""));
        x.kind = k.what;
        x.sev = sev502(x.t);
      } catch (e) { /* keep the generic title */ }
    }
    for (const x of parseNt(nx, watch).slice(0, 3)) {     // late filing: read the notice's own words (one short page)
      if (Date.now() - t0 < 6000) {
        try {
          const ix = await tfetch(x.u, { headers: { "user-agent": SEC_UA }, cf: { cacheTtl: 86400 } }, 3000);
          const doc = firstDoc(await ix.text());
          if (doc) {
            const r = await tfetch("https://www.sec.gov" + doc, { headers: { "user-agent": SEC_UA }, cf: { cacheTtl: 86400 } }, 3000);
            const fl = ntFlags(unesc((await r.text()).replace(/<[^>]+>/g, " ")).replace(/\s+/g, " "));
            x.t = ntTitle(x.sym, x.zh, x.item, fl);
            if (fl.some((f) => NT_SERIOUS.has(f))) x.sev = 4;
          }
        } catch (e) { /* keep the generic title */ }
      }
      delete x.zh;
      items.push(x);
    }
    for (const x of parse13d(dx, watch)) items.push(x);
    for (const x of parse425(mx, watch)) items.push(x);
    try {                                            // the build's record (3 days): alerts stay after the live list scrolls on
      const ar = await tfetch(new URL("/sec_alerts.json", ctx.request.url).toString(), { cf: { cacheTtl: 300 } }, 3000);
      if (ar.ok) {
        const have = new Map(items.map((x) => [x.u, x]));
        for (const x of ((await ar.json()) || {}).items || []) {
          const live = have.get(x.u);
          // 13D/13D-A (11-29): the build read the cover page (percent of class, previous filing) — its title and pin win
          if (live && x.item && x.item.startsWith("13D") && x.pct != null) {
            Object.assign(live, { t: x.t, alert: !!x.alert, sev: x.sev, pct: x.pct });
            continue;
          }
          if (live) continue;
          if (x.item === "13D/A" && x.pct == null) x.alert = false;
          items.push(x);
        }
      }
    } catch (e) { /* live list only */ }
    return items;
  } catch (e) {
    return [];
  }
}

export async function onRequest(ctx) {
  const cache = caches.default;
  const key = new Request(new URL("/api/news", ctx.request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  let watch = {}, mopsOk = false;
  try {
    const wr = await tfetch(new URL("/sec_watch.json", ctx.request.url).toString(), { cf: { cacheTtl: 600 } }, 3000);
    if (wr.ok) watch = (await wr.json()) || {};
  } catch (e) { /* no list: headlines only */ }
  const secP = watch.ciks ? secItems(ctx, watch.ciks) : Promise.resolve([]);
  const res = await Promise.all(FEEDS.map(async (f) => {
    try {
      const r = await tfetch(f.u, { headers: { "user-agent": "Mozilla/5.0 (WallStreet Sentinel news)" }, cf: { cacheTtl: 60 } }, 6000);
      return r.ok ? parse(await r.text(), f) : [];
    } catch (e) {
      return [];
    }
  }));
  for (const l of res) for (const x of l) {
    if (cbSurprise(x, watch.fomc)) { x.alert = true; x.kind = "cb"; x.sev = 4; x.tags = [...new Set([...(x.tags || []), "利率", "央行"])]; }
  }
  const sec = await secP;
  res.push(sec);
  let mops = [];
  try {                                             // 公開資訊觀測站：Big5, so read bytes; tracked names only (watch.tw)
    if (watch.tw) {
      const r = await tfetch(MOPS, { headers: { "user-agent": "Mozilla/5.0 (WallStreet Sentinel news)" }, cf: { cacheTtl: 60 } }, 6000);
      const txt = r.ok ? big5(await r.arrayBuffer()) : null;
      mops = txt ? parseMops(txt, watch.tw) : [];
      mopsOk = txt != null && /<rss/.test(txt);
    }
  } catch (e) { /* source down: the rest still goes out */ }
  res.push(mops);
  const now = Math.floor(Date.now() / 1000);
  const ok = FEEDS.filter((f, i) => res[i].length).map((f) => f.s).concat(sec.length ? ["SEC 申報"] : [], mopsOk ? ["公開資訊觀測站"] : []);
  let bs = [];
  try {
    const labels = {};
    for (const v of Object.values(watch.ciks || {})) labels[v[0]] = v[1];
    bs = bursts(dedupe(res, now), now, watch.names || {}, labels);
  } catch (e) { /* headlines still go out */ }
  const body = JSON.stringify({ ts: now, sources: ok, bursts: bs, items: merge(res, now) });
  const resp = new Response(body, { headers: { "content-type": "application/json; charset=utf-8", "cache-control": "public, max-age=" + TTL } });
  ctx.waitUntil(cache.put(key, resp.clone()));
  return resp;
}
