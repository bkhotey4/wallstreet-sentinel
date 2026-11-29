// Cloudflare Pages Function: GET /api/txnight → the live 台指期 (TX) front-month quote from the exchange's own quote page JSON
// (mis.taifex.com.tw, the same call wsb/data/taifex_live.py makes for Discord; no key).  Night session 15:00–05:00 Taipei
// (MarketType 1) unless ?day=1.  Front month = the monthly contract with the most volume; change is vs the reference price
// (the previous day session's settlement).  Status "TC" = that session has closed.  Nothing is stored; cached 30 s at the edge.
// 2026-11-29 backlog: the night session was Discord-only; the 台股開盤前 card showed only the official close (relay, every 3 h).
const URL_Q = "https://mis.taifex.com.tw/futures/api/getQuoteList";
const TTL = 30;

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": `public, max-age=${TTL}` },
  });
}

const num = (x) => {
  const v = parseFloat(String(x ?? "").replace(/,/g, ""));
  return Number.isFinite(v) ? v : null;
};

export function near(rows) {
  let best = null;
  for (const r of rows || []) {
    if (!/^TXF[A-L]\d-[FM]$/.test(String(r.SymbolID || ""))) continue;     // monthly contracts only (no spot row, no weeklies)
    const vol = num(r.CTotalVolume), last = num(r.CLastPrice), ref = num(r.CRefPrice);
    if (!vol || !last || !ref) continue;
    if (!best || vol > best.vol) {
      best = { sym: r.SymbolID, name: r.DispCName || "", last, ref, chg: last - ref, pct: (last / ref - 1) * 100,
               time: String(r.CTime || ""), date: String(r.CDate || ""), closed: String(r.Status || "") === "TC", vol };
    }
  }
  return best;
}

export async function onRequest(ctx) {
  const day = new URL(ctx.request.url).searchParams.get("day") === "1";
  const cache = caches.default;
  const key = new Request(new URL(`/api/txnight?day=${day ? 1 : 0}`, ctx.request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  const body = { MarketType: day ? "0" : "1", SymbolType: "F", KindID: "1", CID: "TXF", ExpireMonth: "", RowSize: "全部",
                 PageNo: "", SortColumn: "", AscDesc: "A" };
  let out;
  try {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 6000);
    const r = await fetch(URL_Q, { method: "POST", body: JSON.stringify(body), signal: ctl.signal,
      headers: { "content-type": "application/json;charset=UTF-8", "user-agent": "Mozilla/5.0 (WallStreet Sentinel)" } });
    clearTimeout(t);
    if (!r.ok) return json({ ok: false, why: `TAIFEX ${r.status}` }, 200);
    const js = await r.json();
    const n = near(((js || {}).RtData || {}).QuoteList || []);
    out = n ? { ok: true, session: day ? "day" : "night", ...n, ts: Math.floor(Date.now() / 1000) } : { ok: false, why: "no trade" };
  } catch (e) {
    return json({ ok: false, why: "TAIFEX unreachable" }, 200);
  }
  const res = json(out);
  ctx.waitUntil(cache.put(key, res.clone()));
  return res;
}
