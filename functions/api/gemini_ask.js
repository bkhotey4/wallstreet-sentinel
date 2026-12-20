// Cloudflare Pages Function: GET /api/gemini_ask → a plain-text question sheet for a Gemini app scheduled action (2026-11-18).
// The owner asked for Gemini as a second pair of eyes after a night when two stories that moved TSMC/NVIDIA never reached this
// site.  The Gemini API free tier ran out of quota, so the work goes through the Gemini app's own scheduled actions: Gemini reads
// this sheet, searches, and writes the answers into a Google Doc the bot reads back (tools/gemini_reply.py).
// Live on every request (cached 120 s): the tracked companies (/sec_watch.json, the same list as the alerts) that moved most today,
// each with the headlines this site already matched to it, or "no reason found here".  Public data only — never the holdings.
const TTL = 120, MOVE = 3.0, TOP = 12;

export function nameRx(k) {
  const body = k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/['’]/g, "['’]");
  return new RegExp("(^|[^A-Za-z])" + body + "(?![A-Za-z])");
}

export function pick(q, names, news) {
  const rows = [];
  for (const [s, v] of Object.entries(q)) {
    const x = v || {}, e = x.ext || {};
    // 11-30 (Gemini SITE-2, 11-19): the sheet showed only the after-hours move (CNQ +3.2%) and hid the regular-session close
    // (−4.63%).  Now both: reg = the regular session vs the previous close, ext = the extended trade vs the regular close.
    const reg = typeof x.chg === "number" ? x.chg : null, ext = typeof e.chg === "number" ? e.chg : null;
    if (reg === null && ext === null) continue;
    const chg = Math.abs(ext ?? 0) > Math.abs(reg ?? 0) ? ext : reg;           // rank by the bigger of the two moves
    rows.push({ s, zh: (names[s] || [])[0] || s, en: (names[s] || [])[1] || x.name || s, chg, reg, ext, sess: ext !== null ? e.sess : "" });
  }
  rows.sort((a, b) => Math.abs(b.chg) - Math.abs(a.chg));
  const big = rows.filter((r) => Math.abs(r.chg) >= MOVE);
  const out = (big.length >= 3 ? big : rows.slice(0, 3)).slice(0, TOP);
  for (const r of out) {
    // 12-16 (Gemini): matching ignored case, so the ticker LOW took CNBC's 「Trump AI policy gets low marks」 as a Lowe's
    // headline; and stripping the apostrophe turned 「Lowe's」 into 「Lowes」, which never matched the real name.  Tickers and
    // names are now matched as written (case kept, punctuation escaped, both apostrophes accepted).
    const keys = [r.s, r.zh, r.en.split(/[\s,.(]/)[0]].filter((k) => k && k.length >= 2);
    r.heads = news.filter((n) => keys.some((k) => /^[ -~’]+$/.test(k) ? nameRx(k).test(n.t) : n.t.includes(k))).slice(0, 3);
  }
  return out;
}

const pc = (v) => `${v > 0 ? "+" : ""}${v.toFixed(1)}%`;

export function moveText(r) {
  const reg = r.reg ?? (r.ext == null ? r.chg : null), ext = r.ext ?? null;
  if (ext === null) return `今天 ${pc(reg)}`;
  const lab = r.sess === "pre" ? "盤前" : "盤後";
  if (reg === null) return `${lab} ${pc(ext)}`;
  if (r.sess === "pre") return `盤前 ${pc(ext)}（相對上一個收盤；上一個正常盤 ${pc(reg)}）`;
  return `正常盤收 ${pc(reg)}，${lab}再 ${pc(ext)}（相對收盤；合計 ${pc(((1 + reg / 100) * (1 + ext / 100) - 1) * 100)}）`;
}

// 12-17: Gemini answered only this list for two days (12-16 17:04 → 12-17 19:36, about 14 runs) and skipped the task sheet,
// because this page never mentioned it. Point to the task sheet both before and after the list.
export const TASKS_NOTE = "這份清單只是第一段。答完個股後，請接著打開 wallstreet-sentinel 資料夾裡的 research_feed/gemini_tasks.md（任務單）"
  + "與 research_feed/claude_notes.md，照任務單做 D 討論（先回答 Claude 的 Q 題）、SITE、CODE、B 段，寫在同一份回覆裡，個股段落之後。";

// 12-18: the pointer above did not work either — about 23 more runs (12-17 20:40 → 12-18 19:36) answered only the list.
// Gemini follows what is on this page, so the newest round's questions from research_feed/claude_notes.md are copied here.
// claude_notes.md is not served by Pages, so it is read from the public GitHub repo.
export const NOTES_URL = "https://raw.githubusercontent.com/bkhotey4/wallstreet-sentinel/main/research_feed/claude_notes.md";
const Q_MAX = 3000;

export function qBlock(md) {
  const lines = String(md || "").split(/\r?\n/);
  const top = lines.findIndex((l) => /^## 第 ?\d+ ?輪/.test(l));
  if (top < 0) return null;
  const round = (lines[top].match(/第 ?(\d+) ?輪/) || [])[1];
  let i = lines.findIndex((l, k) => k > top && /^### 想問你的/.test(l));
  const end = lines.findIndex((l, k) => k > top && /^## /.test(l));
  if (i < 0 || (end > 0 && i > end)) return null;
  const out = [lines[i].replace(/^###\s*/, "")];
  for (i += 1; i < lines.length && !/^##/.test(lines[i]); i++) if (lines[i].trim()) out.push(lines[i]);
  if (out.length < 2) return null;
  let text = out.join("\n");
  if (text.length > Q_MAX) text = text.slice(0, Q_MAX) + "…（其餘見 claude_notes.md）";
  return { round, text };
}

export function qSection(qb) {
  if (!qb) return [];
  // The heading may name closed questions ("Q110～Q113 已結案"), so take the first "- Q…" line (2026-12-20).
  const q1 = (qb.text.match(/^\s*- Q(\d+)/m) || [])[1] || "…";
  return ["", `---- 第二段：Claude 的問題（claude_notes.md 第 ${qb.round} 輪，必答）----`, qb.text, "",
    `請在個股段落之後逐題回答，標題用「### D-1｜回應 Q${q1}：一句話結論」「### D-2｜…」；每題附單篇網址（不是首頁），找不到就寫「找不到來源」。`,
    "答完再照任務單做 SITE、CODE、B 段。回覆裡沒有 D 段，本站會把這一輪記成「只做了第一段」。"];
}

export function sheet(rows, nowSec, qb = null) {
  const tpe = new Date((nowSec + 8 * 3600) * 1000).toISOString().slice(0, 16).replace("T", " ");
  const L = [`WallStreet Sentinel 題目清單（台北 ${tpe}；每次打開都是即時的）`, "",
    "請針對下面每一家公司，用 Google 搜尋找出「今天股價為什麼這樣動」：",
    "1. 每一條原因都要附來源網址與發布時間（台北時間）；找不到來源就寫「找不到來源」，不要猜。",
    "2. 分清楚「已證實的事實」和「市場推測／傳聞」，傳聞要寫明是誰說的。",
    "3. 特別找：分析師調整評等或看法、供應鏈（台灣、日本、韓國）的報導、公司或主管機關公告、人事變動。",
    "4. 如果本站列的標題已經足以解釋，回「同意本站」並補充本站漏掉的。",
    "5. 最後另列：今天還有哪些會影響美股或台股、但下面沒列到的大事（附來源）。",
    `6. ${TASKS_NOTE}`,
    "回覆格式（每家一段）：", "### 代號｜一句話原因", "- 事實：…（來源網址，時間）", "- 傳聞：…（誰說的，來源網址）", "- 本站漏掉的：…", "",
    "---- 今天的題目 ----"];
  for (const r of rows) {
    L.push("", `### ${r.s}｜${r.zh}（${r.en}）${moveText(r)}`);
    if (r.heads.length) r.heads.forEach((h) => L.push(`- 本站已有：${h.t}（${h.s || ""}）${h.u || ""}`));
    else L.push("- 本站沒有找到對得上的新聞");
  }
  L.push("", "---- 個股題目到此結束 ----", ...qSection(qb), "", TASKS_NOTE);
  return L.join("\n");
}

export async function onRequestGet(ctx) {
  const base = new URL(ctx.request.url);
  const get = (p) => fetch(new URL(p, base).toString(), { signal: AbortSignal.timeout(8000) }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const w = await get("/sec_watch.json");
  const names = (w && w.names) || {};
  const syms = Object.keys(names).filter((s) => /^[A-Z][A-Z.\-]{0,6}$/.test(s));
  const parts = [];
  for (let i = 0; i < syms.length; i += 25) parts.push(syms.slice(i, i + 25));
  const qs = await Promise.all(parts.map((p) => get("/api/quote?s=" + encodeURIComponent(p.join(",")) + "&ext=" + encodeURIComponent(p.join(",")))));
  const q = Object.assign({}, ...qs.map((x) => (x && x.q) || {}));
  const nj = await get("/api/news");
  const md = await fetch(NOTES_URL, { signal: AbortSignal.timeout(6000) }).then((r) => (r.ok ? r.text() : "")).catch(() => "");
  const now = Math.floor(Date.now() / 1000);
  const body = sheet(pick(q, names, (nj && nj.items) || []), now, qBlock(md));
  return new Response(body, { headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "public, max-age=" + TTL } });
}
