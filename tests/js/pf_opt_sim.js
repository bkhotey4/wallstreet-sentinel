// Run the real portfolio-page JS against a fake DOM and check the option-priced stress test (12-19): each holding × its beta to
// its home index × that market's option-implied one-month quantile; a holding without a measured beta is left out, never guessed.
const fs = require('fs');
let src = fs.readFileSync(process.argv[2], 'utf8').trim();
src = src.slice('(function(){'.length, src.length - '})();'.length);
function fakeEl() {
  const t = function () { return P; };
  const P = new Proxy(t, {
    get(_, k) {
      if (k === 'textContent' || k === 'innerHTML' || k === 'value') return '';
      if (k === 'style' || k === 'dataset' || k === 'classList') return new Proxy({}, { get: () => () => {}, set: () => true });
      if (k === 'files') return [];
      if (k === Symbol.toPrimitive) return () => '';
      if (k === 'getBoundingClientRect') return () => ({ width: 300, height: 100, left: 0, top: 0 });
      if (k === 'querySelectorAll' || k === 'getElementsByTagName') return () => [];
      if (k === 'getContext') return () => null;
      return P;
    },
    set: () => true, apply: () => P,
  });
  return P;
}
const store = {};
const LS = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } };
const pub = JSON.stringify({ fx: { USD: 32 }, q: {}, gcid: '', hist: {},
  imp: { us: { q05: -0.08, q10: -0.05, day: '2027-01-15', dte: 30, asof: '2026-12-18' }, tw: { q05: -0.12, q10: -0.08, day: '2027-01-20', dte: 34, asof: '2026-12-17' } },
  sym: { beta: { NVDA: 2.0, AAPL: 1.0 }, vol: {}, twbeta: { '2330.TW': 1.2 } } });
const doc = { getElementById: id => (id === 'pf-data' ? { textContent: pub } : fakeEl()), createElement: () => fakeEl(),
  createElementNS: () => fakeEl(), head: fakeEl(), body: fakeEl(), documentElement: { lang: 'zh' }, querySelectorAll: () => [], addEventListener: () => {} };
const ctx = { document: doc, localStorage: LS, window: {}, navigator: { language: 'zh' }, fetch: async () => ({ ok: false, status: 404, json: async () => ({}) }), console,
  confirm: () => true, setTimeout: () => 0, Node: function () {}, Element: function () {}, requestAnimationFrame: () => 0, MutationObserver: function () { this.observe = () => {}; },
  clearTimeout: () => {}, setInterval: () => 0, location: { hash: '' }, google: undefined, Blob: function () {}, URL: { createObjectURL: () => '' }, FileReader: function () {},
  Intl, Date, Math, JSON, Promise, Object, Array, Number, String, isFinite, parseFloat, parseInt, Proxy, Symbol, encodeURIComponent };
ctx.window = ctx;
const f = new Function(...Object.keys(ctx), src + '\n;return {optLoss, renderOpt};');
let api;
try { api = f(...Object.values(ctx)); } catch (e) { console.log('RUNTIME ERROR', e.message); process.exit(1); }
let ok = true;
const check = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); ok = ok && c; };
const near = (a, b) => Math.abs(a - b) < 1e-6;
const rows = [{ h: { s: 'NVDA' }, p: { sym: 'NVDA' }, vt: 100000 }, { h: { s: '2330' }, p: { sym: '2330.TW' }, vt: 200000 },
              { h: { s: 'ZZZZ' }, p: { sym: 'ZZZZ' }, vt: 50000 }, { h: { s: '9999' }, p: { sym: '9999.TW' }, vt: 30000 }];
const o = api.optLoss(rows, 'q05');
check(near(o.part.us, 100000 * 2.0 * 0.08), 'US holding: value × beta to the S&P 500 × S&P worst 5%');
check(near(o.part.tw, 200000 * 1.2 * 0.12), 'Taiwan holding: value × beta to the TAIEX × TAIEX worst 5%');
check(near(o.unm, 80000), 'no measured beta → left out and counted, not guessed');
check(o.items.length === 2 && o.items[0].sym === '2330.TW', 'largest impact first');
const o10 = api.optLoss(rows, 'q10');
check(o10.tl < o.tl, 'worst-10% case is milder than worst-5%');
try { api.renderOpt(rows, 400000, 20000); check(true, 'renderOpt runs'); } catch (e) { check(false, 'renderOpt threw ' + e.message); }
console.log(ok ? 'ALL OPT SIM PASS' : 'OPT SIM FAILED');
process.exit(ok ? 0 : 1);
