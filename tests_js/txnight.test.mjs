// functions/api/txnight.js: front month = the monthly TX contract with the most volume (rows shaped like the real 11-27 night close)
import assert from "node:assert/strict";
import { near } from "../functions/api/txnight.js";

const rows = [
  { SymbolID: "TXF-P", DispCName: "臺指現貨", CLastPrice: "", CRefPrice: "39308.08", CTotalVolume: "", CDate: "20261127" },
  { SymbolID: "TXFL6-M", DispCName: "臺指期126", CLastPrice: "39153.00", CRefPrice: "39350.00", CTotalVolume: "45927", CTime: "045959", CDate: "20261127", Status: "TC" },
  { SymbolID: "TXFA7-M", DispCName: "臺指期017", CLastPrice: "39302.00", CRefPrice: "39466.00", CTotalVolume: "283", CTime: "045951", CDate: "20261127", Status: "TC" },
  { SymbolID: "TXFL6W1-M", DispCName: "週選", CLastPrice: "1", CRefPrice: "1", CTotalVolume: "999999" },
];
const n = near(rows);
assert.equal(n.sym, "TXFL6-M");
assert.equal(n.last, 39153);
assert.equal(n.chg, -197);
assert.equal(Math.round(n.pct * 100) / 100, -0.5);
assert.equal(n.closed, true);
assert.equal(n.date, "20261127");
assert.equal(near([{ SymbolID: "TXFL6-M", CLastPrice: "", CRefPrice: "1", CTotalVolume: "0" }]), null);
console.log("txnight tests ok");
