// /api/gemini_ask (11-30, Gemini SITE-2): both the regular-session close and the after-hours move are printed.
import assert from "node:assert/strict";
import { pick, moveText, sheet, TASKS_NOTE } from "../functions/api/gemini_ask.js";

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
console.log("gemini_ask ok");
