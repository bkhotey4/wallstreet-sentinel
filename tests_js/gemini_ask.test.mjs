// /api/gemini_ask (11-30, Gemini SITE-2): both the regular-session close and the after-hours move are printed.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pick, moveText, sheet, qBlock, TASKS_NOTE } from "../functions/api/gemini_ask.js";

const q = { CNQ: { chg: -4.63, ext: { chg: 3.2, sess: "post" } }, AAPL: { chg: 0.4 }, NVDA: { chg: 1.0, ext: { chg: -0.2, sess: "post" } } };
const rows = pick(q, { CNQ: ["加拿大自然資源", "Canadian Natural"] }, []);
assert.equal(rows[0].s, "CNQ");
const t = moveText(rows[0]);
assert.ok(t.includes("正常盤收 -4.6%") && t.includes("盤後再 +3.2%") && t.includes("合計 -1.6%"), t);
assert.equal(moveText({ chg: 0.4, reg: 0.4, ext: null }), "今天 +0.4%");
assert.ok(moveText({ reg: -1.0, ext: 2.0, sess: "pre" }).startsWith("盤前 +2.0%"));
// 12-16 (Gemini): 「low marks」 is not Lowe's; 「Lowe’s」 with either apostrophe is
const news = [{ t: "Trump AI policy gets low marks in CNBC poll" }, { t: "Lowe’s cuts outlook as housing slows" }, { t: "LOW shares fall" }];
const low = pick({ LOW: { chg: -3.7 }, A: { chg: 0 }, B: { chg: 0 } }, { LOW: ["勞氏", "Lowe's Companies"] }, news).find((r) => r.s === "LOW");
assert.deepEqual(low.heads.map((n) => n.t), [news[1].t, news[2].t]);
// 12-17: the sheet points to the task sheet before and after the list (Gemini skipped it for two days)
const sh = sheet(rows, 1797510000);
assert.ok(TASKS_NOTE.includes("research_feed/gemini_tasks.md") && TASKS_NOTE.includes("SITE"), TASKS_NOTE);
assert.equal(sh.split(TASKS_NOTE).length - 1, 2, sh);
assert.ok(sh.trimEnd().endsWith(TASKS_NOTE));
// 12-18: the newest round's questions from claude_notes.md are copied onto the page (the pointer alone was ignored)
const md = "# t\n\n## 第 18 輪（台北）\n文字\n### 想問你的（Q86 仍有效）\n- Q97：日銀？\n\n- Q98：外資？\n\n## 第 17 輪\n### 想問你的\n- Q93：舊題\n";
const qb = qBlock(md);
assert.equal(qb.round, "18");
assert.ok(qb.text.includes("Q97") && qb.text.includes("Q98") && !qb.text.includes("Q93"), qb.text);
const sh2 = sheet(rows, 1797510000, qb);
assert.ok(sh2.includes("第 18 輪") && sh2.includes("Q98") && sh2.includes("### D-1｜回應 Q97"), sh2);  // 12-20: the first listed question, not the Q86 named in the heading
assert.ok(sh2.indexOf("Q97") > sh2.indexOf("個股題目到此結束") && sh2.trimEnd().endsWith(TASKS_NOTE));
assert.equal(qBlock("## 第 18 輪\n沒有問題段\n## 第 17 輪\n### 想問你的\n- Q1"), null);  // never borrow an older round
assert.equal(qBlock(""), null);
assert.equal(sheet(rows, 1797510000, null), sh);
// the real notes file must keep a parseable newest round, or the page silently loses the questions
const real = qBlock(readFileSync(new URL("../research_feed/claude_notes.md", import.meta.url), "utf8"));
assert.ok(real && /^\d+$/.test(real.round) && /Q\d+/.test(real.text), JSON.stringify(real));
console.log("gemini_ask ok");
