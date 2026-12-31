// node tests_js/news.test.mjs — SEC officer-filing alerts in /api/news
import assert from "node:assert/strict";
import { parseSec, fillItems, kind, mainDoc, merge } from "../functions/api/news.js";
const entry = (name, cik, item, upd) => `<entry>
<title>8-K - ${name} (${String(cik).padStart(10, "0")}) (Filer)</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/${cik}/x/x-index.htm"/>
<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; 2026-11-12
&lt;br&gt;Item ${item}: Departure of Directors or Certain Officers
&lt;br&gt;Item 9.01: Financial Statements and Exhibits</summary>
<updated>${upd}</updated></entry>`;
const xml = "<feed>" + entry("NVIDIA CORP", 1045810, "5.02", "2026-11-12T08:52:41-05:00") + entry("SMALL CO", 99, "5.02", "2026-11-12T08:50:00-05:00")
  + entry("NVIDIA CORP", 1045810, "7.01", "2026-11-12T08:40:00-05:00") + "</feed>";
const items = parseSec(xml, { "1045810": ["NVDA", "輝達"] });
assert.equal(items.length, 1);                                    // untracked company and other items are skipped
assert.equal(items[0].t, "SEC 申報：輝達（NVDA）高層人事異動（8-K 第 5.02 項）");
assert.equal(items[0].ts, 1794491561); assert.ok(items[0].alert && items[0].off);
const H = "Item 5.02. Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; Compensatory Arrangements of Certain Officers. ";
assert.deepEqual(kind(H + "On November 11, 2026, the Board accepted the resignation of Jen-Hsun Huang, as President, Chief Executive Officer and member of the Board."),
  { what: "離職", seat: "執行長" });
// three new directors whose biographies mention past CEO jobs: still a board appointment, and the heading's "Departure" is ignored
assert.deepEqual(kind(H + "On November 11, 2026 the Board approved the appointments of A, B and C to the Board. Ms. A was Chief Executive Officer of X."),
  { what: "任命", seat: "董事" });
assert.equal(mainDoc('<tr><td>1</td><td>8-K</td><td><a href="/ix?doc=/Archives/edgar/data/1/2/a-8k.htm">a</a></td></tr>'
  + '<tr><td>2</td><td>EX-99.1</td><td><a href="/Archives/edgar/data/1/2/pr.htm">pr</a></td></tr>'), "/Archives/edgar/data/1/2/a-8k.htm");
assert.deepEqual(kind("Item 5.02 The Board appointed Jane Roe as Chief Financial Officer."), { what: "任命", seat: "財務長" });
// 2026-12-10: five of ten titles were wrong (shortened primary text; the same cases are in tests/test_sec_officers.py)
assert.deepEqual(kind(H + "(e) On December 7, 2026, the Compensation Committee approved certain compensation changes. Jen-Hsun Huang, the Company’s President and Chief Executive Officer, resigned on November 11, 2026."),
  { what: "薪酬安排", seat: "" });
assert.deepEqual(kind(H + "On December 9, 2026, Constellation announced that Daniel Eggers will be promoted to President and Chief Operating Officer. In connection with this appointment, Joseph Dominguez will resign as Constellation’s President, effective January 1, 2027, and will remain as Chief Executive Officer and Chair of the Board of Directors."),
  { what: "職務調整", seat: "總裁", keeps: "執行長" });
assert.deepEqual(kind(H + "On December 6, 2026, Accenture plc terminated John Walsh from his role as Chief Executive Officer—Americas, effective immediately."),
  { what: "離職", seat: "部門主管" });
assert.deepEqual(kind(H + "On November 22, 2026, the Board of Directors of NVIDIA Corporation reinstated Jen-Hsun Huang as NVIDIA’s President, Chief Executive Officer and member of the Board of Directors, effective immediately."),
  { what: "復職", seat: "執行長" });
assert.deepEqual(kind("x ".repeat(9000) + H + "Pascal Desroches, Senior Executive Vice President and Chief Financial Officer of the Company, announced he was retiring from the Company effective December 31, 2026."),
  { what: "離職", seat: "財務長" });                               // a long cover page (AT&T)
// 2026-12-26: 「may elect to defer」 is a choice, not an election (CrowdStrike's deferred-pay plan)
assert.deepEqual(kind(H + "On December 21, 2026, the Compensation Committee approved an amendment to the Deferred Compensation Plan. Participants in the Amended DCP may elect to defer up to 100% of Equity Awards. Participants will have the opportunity to elect during specified open window periods."),
  { what: "薪酬安排", seat: "" });
assert.deepEqual(kind(H + "On December 21, 2026, the Board elected Jane Roe to serve as a director of the Company, effective immediately."),
  { what: "任命", seat: "董事" });
// a busy news day never pushes an alert out, and alerts live 72 h
const now = 1794491561 + 3600;
const news = Array.from({ length: 80 }, (_, i) => ({ t: "headline " + i, u: "https://x/" + i, s: "CNBC", ts: now - i * 60, tags: [] }));
const old = { ...items[0], ts: now - 50 * 3600, u: "https://www.sec.gov/old" };
const m = merge([news, items, [old]], now);
assert.equal(m.length, 60);
assert.ok(m.some((x) => x.alert && x.u === items[0].u) && m.some((x) => x.u === "https://www.sec.gov/old"));
assert.ok(m.every((x, i) => i === 0 || m[i - 1].ts >= x.ts));
console.log("news tests ok");

// ---- 2026-11-14: more 8-K items, Schedule 13D, and "several newsrooms at once"
import { parse13d, bursts, sigs, matcher, parse, tag, SEV } from "../functions/api/news.js";
const e2 = (items, upd) => `<entry><title>8-K - NVIDIA CORP (0001045810) (Filer)</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/1045810/y/y-index.htm"/>
<summary type="html">${items.map((i) => "&lt;br&gt;Item " + i + ": x").join("")}</summary><updated>${upd}</updated></entry>`;
const more = parseSec("<feed>" + e2(["2.01", "2.05", "9.01"], "2026-11-12T09:00:00-05:00") + e2(["5.02", "2.01"], "2026-11-12T09:01:00-05:00")
  + e2(["1.01", "9.01"], "2026-11-12T09:02:00-05:00") + "</feed>", { "1045810": ["NVDA", "輝達"] });
assert.equal(more.length, 2);                                     // 1.01 alone is not an alert
assert.ok(more[0].t.includes("裁員或關廠重整") && more[0].item === "2.05" && more[0].sev === 3);   // the louder of two items
assert.ok(more[1].item === "2.01" && more[1].sev === SEV["2.01"]);                              // a rare item beats 5.02
const d13 = (form, name, cik, role, acc) => `<entry><title>SCHEDULE ${form} - ${name} (${String(cik).padStart(10, "0")}) (${role})</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/${cik}/${acc}-index.htm"/>
<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; 2026-11-13</summary><updated>2026-11-13T21:30:46-05:00</updated>
<id>urn:tag:sec.gov,2008:accession-number=${acc}</id></entry>`;
const x13 = parse13d("<feed>" + d13("13D", "ICAHN CARL C", 921669, "Filed by", "0001-26-1") + d13("13D", "NVIDIA CORP", 1045810, "Subject", "0001-26-1")
  + d13("13D/A", "NVIDIA CORP", 1045810, "Subject", "0002-26-2") + d13("13D/A", "SOMEONE LP", 5, "Filed by", "0002-26-2")
  + d13("13D", "SMALL CO", 99, "Subject", "0003-26-3") + "</feed>", { "1045810": ["NVDA", "輝達"] });
assert.equal(x13.length, 2);
assert.equal(x13[0].t, "SEC 申報：ICAHN CARL C 申報持有 輝達（NVDA）逾 5% 股權，不排除介入經營（Schedule 13D）");
assert.ok(x13[0].alert && x13[0].sev === 3 && x13[0].u.includes("/1045810/"));
assert.ok(!x13[1].alert && x13[1].item === "13D/A" && x13[1].t.includes("SOMEONE LP 更新"));   // an update is listed, not pinned

// tags: one regex per tag behaves like the old keyword list
assert.deepEqual(tag("Fed said AI chips"), ["利率", "科技"]);
assert.deepEqual(tag("He said paid"), []);
// 11-28: the State Council's market-support headline (SCMP, 11/27) must carry the China / Hong Kong equities tag
assert.ok(tag("China’s State Council says it is considering more measures to bolster flagging stocks").includes("陸港股"));
assert.ok(tag("國務院穩股市 國家隊進場").includes("陸港股"));
assert.ok(!tag("Council says it will meet").includes("陸港股"));
// 12-22: the 網通 / post-quantum headlines behind the 12/21–22 Taiwan limit-up run had no tag and were dropped
assert.ok(tag("後量子密碼學興起 啓碁、中磊、智易迎換機潮").includes("資安"));
assert.ok(tag("NIST Report Provides Guidelines for Transition to Post-Quantum Cryptography Standards").includes("資安"));
assert.ok(tag("NSA urges operators to accelerate PQC migration under CNSA 2.0").includes("資安"));
assert.ok(!tag("Coach says the team had a breach of discipline").includes("資安"));
// a business desk keeps untagged headlines for counting only; a general feed drops them
const rss = (t) => `<rss><item><title>${t}</title><link>https://x.test/a</link><pubDate>Thu, 12 Nov 2026 14:00:00 GMT</pubDate></item></rss>`;
assert.equal(parse(rss("Boeing names new finance chief"), { s: "A", o: "a", lang: "en" }).length, 0);
const q = parse(rss("Boeing names new finance chief"), { s: "A", o: "a", lang: "en", biz: true });
assert.ok(q.length === 1 && q[0].q === true && q[0].o === "a");
assert.equal(merge([q], q[0].ts + 60).length, 0);
// 11-18: the two stories missed at the open — a Taiwan supply-chain report and an analyst note — now carry a tag; a topic-limited
// feed (24/7 Wall St.) keeps them but drops its personal-finance pieces
const only = { s: "B", o: "b", lang: "en", only: ["科技", "台股", "分析師"] };
assert.equal(parse(rss("TSMC Is Reportedly Setting Credit Limits for AI Customers"), only).length, 1);
assert.deepEqual(parse(rss("Nvidia price target lowered to $220 from $240 at UBS"), only)[0].tags, ["科技", "分析師"]);
assert.equal(parse(rss("Invest $100,000 in These 4 Dividend Stocks"), only).length, 0);
// 12-03: CISA's RSS dates carry a 2-digit year ("Wed, 02 Dec 26 12:00:00 +0000"); it must read as 2026, not 1926 or be dropped
const cisa = parse(`<rss><item><title>Joint Statement on Recent Advances in Cryptographic and Cybersecurity Capabilities</title><link>https://www.cisa.gov/news-events/news/x</link><pubDate>Wed, 02 Dec 26 12:00:00 +0000</pubDate></item></rss>`,
  { s: "美國資安署 CISA", o: "cisa", lang: "en", off: true, all: true });
assert.ok(cisa.length === 1 && cisa[0].off && cisa[0].ts === Date.parse("2026-12-02T12:00:00Z") / 1000);

const NAMES = { NVDA: ["輝達", "Nvidia"], META: ["", "Meta|Facebook"], TSM: ["台積電", "TSMC"] };
const mm = matcher(NAMES);
assert.deepEqual(sigs("輝達執行長黃仁勳辭職", mm).sort(), ["co:NVDA"]);          // one topic alone is not a pair
assert.deepEqual(sigs("Nvidia CEO Huang resigns; Metals rally", mm), ["co:NVDA"]);  // "Metals" is not Meta
assert.ok(sigs("Iran fires missiles at Israel, oil jumps", mm).includes("攻擊+伊朗") && sigs("Iran fires missiles at Israel", mm).includes("攻擊+以色列"));
assert.deepEqual(sigs("Fed officials see Treasury yields rising", mm), []);         // who + which market, nothing happened
const T0 = 1794500000;
const it = (t, o, min, lang) => ({ t, u: "https://x.test/" + o + min, s: o.toUpperCase(), o, ts: T0 + min * 60, lang: lang || "en", tags: tag(t) });
const LAB = { NVDA: "輝達" };
// two newsrooms within 45 minutes on a quiet name → a company burst; one newsroom twice is not
let bs = bursts([it("Nvidia CEO Huang resigns", "cnbc", 0), it("輝達執行長黃仁勳辭職", "cna", 20, "zh")], T0 + 30 * 60, NAMES, LAB);
assert.equal(bs.length, 1);
assert.ok(bs[0].key === "co:NVDA" && bs[0].label === "輝達（NVDA）" && bs[0].n === 2 && bs[0].first === T0 && bs[0].items[0].lang === "zh");
assert.equal(bursts([it("Nvidia CEO Huang resigns", "cnbc", 0), it("Nvidia shares fall", "cnbc", 20)], T0 + 30 * 60, NAMES, LAB).length, 0);
assert.equal(bursts([it("Nvidia CEO Huang resigns", "cnbc", 0), it("Nvidia board meets", "wsj", 60)], T0 + 70 * 60, NAMES, LAB).length, 0);   // 60 minutes apart
// a name already carried by two newsrooms in the hours before needs twice that
const busy = [it("Nvidia unveils chip", "cnbc", -200), it("Nvidia unveils new chip", "mw", -190)];
assert.equal(bursts(busy.concat([it("Nvidia CEO Huang resigns", "cnbc", 0), it("輝達執行長辭職", "cna", 10, "zh"), it("Nvidia chief quits", "wsj", 15)]), T0 + 20 * 60, NAMES, LAB).length, 0);
bs = bursts(busy.concat([it("Nvidia CEO Huang resigns", "cnbc", 0), it("輝達執行長辭職", "cna", 10, "zh"), it("Nvidia chief quits", "wsj", 15), it("Nvidia's Huang out", "bbg", 18)]),
  T0 + 20 * 60, NAMES, LAB);
assert.ok(bs.length === 1 && bs[0].n === 4 && bs[0].base === 2);
// it stays listed (anchored at the first 45 minutes) while more newsrooms follow, and drops out after 3 hours
bs = bursts([it("Nvidia CEO Huang resigns", "cnbc", 0), it("輝達執行長辭職", "cna", 10, "zh"), it("Nvidia after Huang", "ft", 100)], T0 + 110 * 60, NAMES, LAB);
assert.ok(bs.length === 1 && bs[0].first === T0 && bs[0].n === 3 && bs[0].mins === 100);
assert.equal(bursts([it("Nvidia CEO Huang resigns", "cnbc", 0), it("輝達執行長辭職", "cna", 10, "zh")], T0 + 200 * 60, NAMES, LAB).length, 0);
// an event needs three newsrooms; the same three headlines light several pairs but give one burst
const war = [it("Iran fires missiles at Israel", "cnbc", 0), it("伊朗向以色列發射飛彈", "cna", 5, "zh"), it("Israel says Iran missile attack under way", "bbc", 12)];
assert.equal(bursts(war.slice(0, 2), T0 + 15 * 60, NAMES, LAB).length, 0);
bs = bursts(war, T0 + 15 * 60, NAMES, LAB);
assert.ok(bs.length === 1 && bs[0].kind === "topic" && bs[0].n === 3 && bs[0].tags.includes("地緣"), JSON.stringify(bs));
// 12-28: the US strike on Cuba, real headlines of that afternoon, must give one burst; Mark Cuban and a labour strike must not
const cuba = [it("Trump says US has launched ‘precision strike’ on Cuba", "ft", 0), it("US strikes Cuba: The Caribbean island explained in maps and charts", "aj", 8),
  it("美攻古巴首都哈瓦那 中俄與伊朗齊聲譴責", "cna", 20, "zh"), it("Oil Rises After U.S. Strike on Cuba", "wsj", 25)];
bs = bursts(cuba, T0 + 30 * 60, NAMES, LAB);
assert.ok(bs.length === 1 && bs[0].key === "攻擊+古巴" && bs[0].n === 4 && bs[0].tags.includes("地緣"), JSON.stringify(bs));
assert.deepEqual(sigs("Mark Cuban warns on AI stocks after dock workers strike", mm), []);
// 12-31: the copper proclamation, real titles. The White House wording has no "tariff"; nominations carry no tag; copper + tariff is one burst
assert.ok(tag("Further Strengthening Actions Taken to Adjust Imports of Copper into the United States").includes("地緣"));
assert.ok(tag("ADJUSTING IMPORTS OF ANTHRACITE COAL INTO THE UNITED STATES").includes("地緣"));
assert.deepEqual(tag("Nominations Sent to the Senate"), []);
assert.deepEqual(sigs("Copper Jumps After U.S. Imposes New Tariff", mm), ["關稅+銅"]);
bs = bursts([it("Copper Jumps After U.S. Imposes New Tariff", "wsj", 0), it("Copper prices surge as Trump puts 15% tariff on refined product", "cnbc", 9),
  it("美對精煉銅課關稅 銅價飆漲", "cna", 20, "zh")], T0 + 30 * 60, NAMES, LAB);
assert.ok(bs.length === 1 && bs[0].key === "關稅+銅" && bs[0].n === 3 && bs[0].tags.includes("礦產"), JSON.stringify(bs));
// central banks: an unscheduled or emergency release is flagged; routine ones and a statement on a meeting day are not
import { cbSurprise } from "../functions/api/news.js";
const cb = (t, o, ts) => ({ t, o, off: true, ts: ts || Date.parse("2026-11-16T15:00:00Z") / 1000 });
const FOMC = ["2026-10-28", "2026-12-09"];
assert.ok(cbSurprise(cb("Federal Reserve issues FOMC statement", "fed"), FOMC));                                   // 11/16 is not a meeting day
assert.ok(!cbSurprise(cb("Federal Reserve issues FOMC statement", "fed", Date.parse("2026-12-09T19:00:00Z") / 1000), FOMC));
assert.ok(!cbSurprise(cb("Federal Reserve issues FOMC statement", "fed"), []));                                     // no schedule known → not judged
assert.ok(cbSurprise(cb("Coordinated central bank action to enhance the provision of U.S. dollar liquidity", "fed"), FOMC));
assert.ok(cbSurprise(cb("ECB announces emergency measures", "ecb"), FOMC) && cbSurprise(cb("Statement on unscheduled Monetary Policy Meeting", "boj"), FOMC));
for (const t of ["Federal Reserve Board announces pricing, effective January 1, 2027", "Christine Lagarde: Interview with Yomiuri Shimbun",
  "Basic Figures on Fails (Oct.)", "ECB publishes consolidated banking data for end-June 2026", "Agencies extend comment period"]) {
  assert.ok(!cbSurprise(cb(t, "fed"), FOMC) && !cbSurprise(cb(t, "ecb"), FOMC) && !cbSurprise(cb(t, "boj"), FOMC), t);
}
assert.ok(!cbSurprise({ t: "Emergency meeting at the Fed", o: "cnbc", off: false, ts: 1 }, FOMC));                  // only the banks' own releases
console.log("news tests 2 ok");
// 11-17: a source that never answers is cut at its own limit; the answer still comes back with the other sources
{
  const { onRequest } = await import("../functions/api/news.js");
  const realFetch = globalThis.fetch, realCaches = globalThis.caches;
  globalThis.caches = { default: { match: async () => null, put: async () => {} } };
  globalThis.fetch = (u, opt = {}) => new Promise((res, rej) => {
    const url = String(u);
    if (url.includes("sec_watch.json")) return res(new Response("{}", { status: 404 }));
    if (url.includes("cnbc")) {                                   // hangs until aborted
      opt.signal?.addEventListener("abort", () => rej(new Error("aborted")));
      return;
    }
    res(new Response("<rss></rss>", { status: 200 }));
  });
  const keep = setInterval(() => {}, 500);          // node: AbortSignal.timeout timers do not keep the process alive
  const t = Date.now();
  const r = await onRequest({ request: new Request("https://x.dev/api/news"), waitUntil: () => {} });
  const ms = Date.now() - t;
  clearInterval(keep);
  globalThis.fetch = realFetch; globalThis.caches = realCaches;
  assert.ok(r.status === 200 && ms < 6500 + 1500, "answered in " + ms + " ms");
  console.log("news tests 3 ok (" + ms + " ms with one hung source)");
}

{ // 2026-11-29 Form 425 (merger communications): one line per company per day, listed not pinned; acquirer or target on the watch list
  const { parse425 } = await import("../functions/api/news.js");
  const d4 = (name, cik, role, acc, ts) => `<entry><title>425 - ${name} (${String(cik).padStart(10, "0")}) (${role})</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/${cik}/${acc}-index.htm"/>
<updated>${ts}</updated><id>urn:tag:sec.gov,2008:accession-number=${acc}</id></entry>`;
  const x = parse425("<feed>" + d4("CrowdStrike Holdings, Inc.", 1535527, "Filed by", "0001-26-1", "2026-11-23T08:01:00-05:00")
    + d4("Zscaler, Inc.", 1713683, "Subject", "0001-26-1", "2026-11-23T08:01:00-05:00")
    + d4("CrowdStrike Holdings, Inc.", 1535527, "Filed by", "0001-26-2", "2026-11-23T16:30:00-05:00")
    + d4("Zscaler, Inc.", 1713683, "Subject", "0001-26-2", "2026-11-23T16:30:00-05:00")
    + d4("Small Co", 77, "Subject", "0009-26-9", "2026-11-23T09:00:00-05:00") + "</feed>", { "1535527": ["CRWD", "CrowdStrike"] });
  assert.equal(x.length, 1);                                       // same company, same day → one line; untracked deal skipped
  assert.equal(x[0].t, "SEC 申報：CrowdStrike（CRWD）併購案的公開說明文件（Form 425，另一方：Zscaler, Inc.）");
  assert.ok(!x[0].alert && x[0].tags.includes("併購") && x[0].u.includes("/1713683/") && x[0].sev === 2);
  const y = parse425("<feed>" + d4("CrowdStrike Holdings, Inc.", 1535527, "Filed by", "0001-26-1", "2026-11-23T08:01:00-05:00")
    + d4("Zscaler, Inc.", 1713683, "Subject", "0001-26-1", "2026-11-23T08:01:00-05:00") + "</feed>", { "1713683": ["ZS", "Zscaler"] });
  assert.equal(y[0].t, "SEC 申報：Zscaler（ZS）併購案的公開說明文件（Form 425，另一方：CrowdStrike Holdings, Inc.）");
  console.log("news tests 425 ok");
}
{ // 12-04: 公開資訊觀測站即時重大訊息 (real Big5 sample of 12-04 00:00) — tracked names only, routine notices dropped
  const { readFileSync } = await import("node:fs");
  const { parseMops, big5, MOPS } = await import("../functions/api/news.js");
  const txt = big5(readFileSync(new URL("./mops_sample.xml", import.meta.url)));
  assert.ok(txt && txt.includes("公開資訊觀測站重大訊息") && MOPS.startsWith("https://mopsov.twse.com.tw/"));
  const tw = { "2308": "台達電", "2886": "兆豐金", "2880": "華南金", "2887": "台新新光金", "2408": "南亞科" };
  const xs = parseMops(txt, tw);
  assert.ok(xs.length >= 3 && xs.every((x) => tw[x.sym.split(".")[0]] && x.off && x.o === "mops" && x.tags[0] === "台股"));
  assert.ok(!xs.some((x) => /受邀參加法人說明會/.test(x.t)));            // 台達電's 法說會 invitation is routine
  assert.ok(xs.every((x) => /^https:\/\/mopsov\.twse\.com\.tw\//.test(x.u) && x.ts > 1796000000));
  assert.equal(parseMops(txt, {}).length, 0);
  assert.ok(!xs.some((x) => /代本公司之子公司.*取得.*公司債/.test(x.t)));    // 兆豐金's subsidiary bond purchase is treasury routine
  const red = parseMops("<rss><item><title>(2330)台積電-重大訊息</title><link><![CDATA[https://mopsov.twse.com.tw/x]]></link>"
    + "<description><![CDATA[本公司南科廠區火災說明]]></description><pubDate>Thu, 3 Dec 2026 21:13:23 +0800</pubDate></item></rss>", { "2330": "台積電" });
  assert.equal(red[0].t, "台積電（2330）〔營運事故〕：本公司南科廠區火災說明"); assert.equal(red[0].lv, 2);
  // at most 4 MOPS items in the official lane; red first; central banks keep their slots
  const now = 1796400000;
  const many = Array.from({ length: 9 }, (_, i) => ({ t: "公司" + i + "：營收", u: "https://m/" + i, s: "公開資訊觀測站", o: "mops", off: true, ts: now - i * 60, tags: ["台股"], lv: 1 }));
  const fed = [{ t: "Fed statement", u: "https://fed/1", s: "聯準會", o: "fed", off: true, ts: now - 7200, tags: ["利率"] }];
  const mm = merge([many, [{ ...red[0], ts: now - 5000 }], fed], now);
  assert.equal(mm.filter((x) => x.o === "mops").length, 4); assert.ok(mm.some((x) => x.lv === 2) && mm.some((x) => x.o === "fed"));
  console.log("news tests mops ok");
}
{ // 12-24: Japan newsroom + the words its chip / computing headlines use
  const { tag, parse } = await import("../functions/api/news.js");
  assert.ok(tag("Japan to restrict overseas access to data center computing power").includes("科技"));
  assert.ok(tag("China weighs broader rare earth export curbs in showdown over U.S. chip bill, sources say").includes("美中科技"));
  assert.ok(tag("China imposes record fines on Japan firms over mineral exports").includes("礦產"));
  const f = { s: "日本時報", o: "jt", lang: "en" };
  const it = (t) => "<item><title>" + t + "</title><link>https://www.japantimes.co.jp/x</link><pubDate>Thu, 24 Dec 2026 07:19:00 +0900</pubDate></item>";
  assert.equal(parse(it("Hong Kong democracy activist hospitalized"), f).length, 0);      // general feed: untagged headlines are dropped
  assert.equal(parse(it("China imposes record fines on Japan firms over mineral exports"), f)[0].ts, 1798064340);
  console.log("news tests japan ok");
}
{ // 12-29: results of the licences and pauses in policy_dates.json must reach /api/news (policy_watch reads only these headlines)
  const { tag } = await import("../functions/api/news.js");
  for (const t of ["美批准三星、SK海力士中國廠設備許可 效期一年", "US approves annual licence for Samsung, SK Hynix chipmaking tools in China",
                   "中國延長暫停稀土等出口管制2個月", "China extends suspension of gallium, germanium export ban to US"]) assert.ok(tag(t).length, t);
  assert.equal(tag("三星新手機今天開賣").length, 0);
  console.log("news tests policy results ok");
}
{ // 12-05: SEC late-filing notices (real EDGAR "type=NT" feed with NVIDIA's NT 10-Q of 12-04) — tracked names only, pinned
  const { readFileSync } = await import("node:fs");
  const { parseNt, ntFlags, ntTitle, firstDoc } = await import("../functions/api/news.js");
  const xml = readFileSync(new URL("./nt_sample.xml", import.meta.url), "utf8");
  const xs = parseNt(xml, { "1045810": ["NVDA", "輝達"] });
  assert.equal(xs.length, 1);
  assert.ok(xs[0].alert && xs[0].item === "NT 10-Q" && xs[0].sev === 3 && xs[0].u.startsWith("https://www.sec.gov/") && xs[0].tags.includes("延遲申報"));
  assert.equal(xs[0].t, "SEC 申報：輝達（NVDA）來不及在期限內交季報，申請延期（NT 10-Q）");
  assert.equal(parseNt(xml, {}).length, 0);
  const fl = ntFlags("Part I ... PART III — NARRATIVE: management identified material weaknesses; the prior conclusions should no longer be relied upon.");
  assert.deepEqual(fl, ["重大內控缺失", "先前結論不可再信賴"]);
  assert.ok(ntTitle("NVDA", "輝達", "NT 10-K", fl).endsWith("申請延期（NT 10-K）；文件寫到：重大內控缺失、先前結論不可再信賴"));
  assert.equal(firstDoc('<a href="/ix?doc=/Archives/edgar/data/1045810/000104581026000090/nt10q.htm">'), "/Archives/edgar/data/1045810/000104581026000090/nt10q.htm");
  console.log("news tests NT ok");
}

// 12-30: the SEC list has no line for item 1.05 (real Alphabet entry); the index page supplies it, other companies are not read
{
  const mk = (n, c) => `<entry><title>8-K - ${n} (${String(c).padStart(10, "0")}) (Filer)</title><link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/${c}/x-index.htm"/>`
    + `<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; 2026-12-29 </summary><updated>2026-12-29T09:24:27-05:00</updated></entry>`;
  const w = { "1652044": ["GOOGL", "Alphabet"] }, f = "<feed>" + mk("Alphabet Inc.", 1652044) + mk("OTHER CO", 99) + "</feed>", asked = [];
  const page = async (u) => { asked.push(u); return "<p>Items</p><p>Item 1.05:</p><p>Document Format Files</p><p>Item 9.99</p>"; };
  assert.equal(parseSec(f, w).length, 0);
  const got = parseSec(await fillItems(f, w, page), w);
  assert.equal(asked.length, 1);
  assert.equal(got[0].t, "SEC 申報：Alphabet（GOOGL）重大資安事件（8-K 第 1.05 項）");
  assert.equal(got[0].sev, 4);
  assert.equal(await fillItems(f, w, async () => { throw new Error("timeout"); }), f);
}
console.log("news 12-30 ok");

// 12-31: Taiwan's MyData leak had no tag; bare 個資 would match 「18 個資料中心」
assert.ok(tag("MyData逾45萬戶戶籍資料疑外洩 數發部致歉、明起開放查詢").includes("資安"));
assert.ok(!tag("德州電網取消 18 個資料中心專案的接電資格").includes("資安"));
console.log("news 12-31 ok");
