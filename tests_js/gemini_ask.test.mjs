// /api/gemini_ask (11-30, Gemini SITE-2): both the regular-session close and the after-hours move are printed.
import assert from "node:assert/strict";
import { pick, moveText } from "../functions/api/gemini_ask.js";

const q = { CNQ: { chg: -4.63, ext: { chg: 3.2, sess: "post" } }, AAPL: { chg: 0.4 }, NVDA: { chg: 1.0, ext: { chg: -0.2, sess: "post" } } };
const rows = pick(q, { CNQ: ["加拿大自然資源", "Canadian Natural"] }, []);
assert.equal(rows[0].s, "CNQ");
const t = moveText(rows[0]);
assert.ok(t.includes("正常盤收 -4.6%") && t.includes("盤後再 +3.2%") && t.includes("合計 -1.6%"), t);
assert.equal(moveText({ chg: 0.4, reg: 0.4, ext: null }), "今天 +0.4%");
assert.ok(moveText({ reg: -1.0, ext: 2.0, sess: "pre" }).startsWith("盤前 +2.0%"));
console.log("gemini_ask ok");
