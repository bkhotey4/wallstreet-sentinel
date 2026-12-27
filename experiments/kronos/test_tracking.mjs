import test from "node:test";
import assert from "node:assert/strict";
import {prepare,tradingWindow,beforeOpen} from "./stocks/market.mjs";
import {compare,validate,evaluate,stats,replayBook,frozenForecast,loadBook,previous} from "./stocks/tracking.mjs";
import {advance} from "./stock_daily.mjs";
import {json} from "./stock_engine.mjs";

const calendar=json("sessions");
const time=Date.parse("2026-12-27T22:00:00Z");
const days=tradingWindow(calendar,"tw",time);
const rows=calendar.tw.slice(calendar.tw.indexOf(days[39])-59,calendar.tw.indexOf(days[39])+13)
  .map(d=>[d,100,107,98,101]);
const raw={symbol:"2330.TW",market:"tw",rows};
const input=prepare(raw,"2330",calendar,time);
const fake=async d=>({
  asof:d.asof, ref:d.history.at(-1)[3],
  points:d.days.slice(40).map(day=>({day,bar:[100,105,99,102],med:102,lo:100,hi:105,risk:.1}))
});
const first=()=>advance(null,raw,calendar,fake,()=>time);

test("40 past sessions only, exchange-closure placeholder ignored, replay excluded",async()=>{
  const extra=structuredClone(raw);
  extra.rows.push(["2026-10-23",null,98,98,98]);
  extra.rows.sort((a,b)=>a[0].localeCompare(b[0]));
  const past=prepare(extra,"2330",calendar,time,true);
  assert.equal(past.days[51],days[39]);
  assert.equal(past.asof,days[27]);
  assert.equal(past.history.length,40);
  const book=await first();
  const view=compare(book);
  assert.equal(view.replay,true);
  assert.equal(view.summary.n,12);
  assert.equal(view.scores[0].n,0);
  assert.equal(view.scores[0].pending,1);
  assert.equal(view.scores[0].mape,null);
  assert.equal(compare(book,book.records[0].asof).summary.pending,12);
  assert.equal(compare(replayBook(await fake(past),input)).count,0);
  assert.equal(Object.keys(book.actual).length,40);
  assert.equal(book.actual[days[40]],undefined);
});

test("repeated runs immutable, only completed outcomes advance across holidays",async()=>{
  const book=await first(), copy=structuredClone(book);
  assert.deepEqual(await advance(book,raw,calendar,()=>assert.fail("reran"),()=>time),copy);
  const next=await advance(book,raw,calendar,fake,()=>Date.parse("2026-12-28T06:30:00Z"));
  assert.deepEqual(book,copy);
  assert.deepEqual(next.records[0],copy.records[0]);
  assert.equal(next.records.length,2);
  assert.equal(compare(next).replay,false);
  assert.deepEqual(compare(next).scores.map(s=>[s.n,s.pending]),[[1,1],[0,2],[0,2]]);
  const full=await advance(next,raw,calendar,fake,()=>Date.parse(days[51]+"T07:00:00Z"));
  const view=compare(full);
  assert.equal(view.f.asof,days[39]);
  assert.equal(view.summary.n,12);
  assert.deepEqual(view.scores.map(s=>s.n),[2,2,1]);
  await assert.rejects(advance(full,raw,calendar,fake,()=>time),/ROLLBACK/);
});

test("late runs never enter a prediction after trading began",async()=>{
  assert.ok(beforeOpen("tw","2026-12-28",Date.parse("2026-12-28T00:59:59Z")));
  assert.ok(!beforeOpen("tw","2026-12-28",Date.parse("2026-12-28T01:00:00Z")));
  assert.ok(!beforeOpen("us","2026-12-28",Date.parse("2026-12-28T14:30:00Z")));
  assert.ok(!beforeOpen("us","2026-07-01",Date.parse("2026-07-01T13:30:00Z")));
  const noon=Date.parse("2026-12-28T04:00:00Z");
  const delayed=await advance(null,raw,calendar,fake,()=>noon);
  assert.equal(delayed.records.length,0);
  assert.equal(delayed.through,days[39]);
  let calls=0;
  assert.equal((await advance(null,raw,calendar,fake,()=>++calls<3?time:noon)).records.length,0);
});

test("fixed horizons, price direction and individual candle direction differ, no fake zeros",async()=>{
  const record=(await first()).records[0],p=record.points;
  p[2].bar=null;
  const observed={[p[0].day]:[106,108,100,105],[p[1].day]:[100,103,99,101],
    [p[2].day]:[107,108,105,106],[p[5].day]:[95,99,94,96]};
  const result=evaluate(record,observed,p[3].day);
  assert.equal(result[0].direction,true);
  assert.equal(result[0].color,false);
  assert.equal(result[1].direction,false);
  const s=stats(result);
  assert.equal(s.hits,2);
  assert.equal(s.covered,2);
  assert.equal(s.colorN,2);
  assert.equal(s.colors,1);
  assert.ok(Math.abs(s.mape-(3/105+1/101+4/106)/3)<1e-12);
  assert.equal(s.pending,8);
  assert.equal(s.missing,1);
  assert.equal(s.n,3);
});

test("foreign ticker, corrupt dates, future actuals and changed basis are rejected",async()=>{
  const book=await first();
  assert.throws(()=>validate(book,"NVDA"),/ARCHIVE/);
  for(const mutate of [
    b=>b.records.push(b.records[0]),
    b=>b.records[0].points[0].day=b.records[0].asof,
    b=>b.records[0].createdAt="2026-12-28T01:00:00.000Z",
    b=>b.records[0].createdAt="2026-12-24T01:00:00.000Z",
    b=>b.actual[days[41]]=[1,2,1,1],
    b=>b.records[0].points[0].bar=[100,99,98,102],
    b=>b.notes="private"
  ]){
    const bad=structuredClone(book);
    mutate(bad);
    assert.throws(()=>validate(bad,raw.symbol),/ARCHIVE/);
  }
  const changed=structuredClone(raw);
  changed.rows.find(r=>r[0]===days[39])[4]=102;
  await assert.rejects(advance(book,changed,calendar,fake,()=>time),/BASIS/);
  const missing=structuredClone(raw);
  missing.rows.find(r=>r[0]===days[39])[1]=null;
  await assert.rejects(advance(book,missing,calendar,fake,()=>time),/GAP/);
  assert.equal(frozenForecast(book,input).points.length,12);
  assert.equal(frozenForecast(book,prepare(changed,"2330",calendar,time)),null);
  assert.equal(await loadBook("NVDA",async()=>new Response(null,{status:404})),null);
  const fallback=await previous("2330",async()=>Response.json(book));
  assert.equal(fallback.result.stale,true);
  assert.equal(fallback.result.history.length,12);
  assert.equal(fallback.result.asof,days[39]);
  await assert.rejects(loadBook("../x",()=>assert.fail()),/SYMBOL/);
  await assert.rejects(loadBook("NVDA",async()=>Response.json(book)),/ARCHIVE/);
});
