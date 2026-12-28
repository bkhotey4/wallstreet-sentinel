import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {advance,read,save,historySymbols} from "./stock_daily.mjs";
import {tradingWindow,stockFile} from "./stocks/market.mjs";
import {json} from "./stock_engine.mjs";
import {hkBulletin,assigned,jobs,cached,mergeBook,compact,universe,reducePlan,plan} from "./universe.mjs";
import {addReplay,compare,isCurrent,previous,loadBook} from "./stocks/tracking.mjs";
import {parseDaily,supplement} from "./tw_quotes.mjs";
import {dueMarkets,missingMarket} from "./catchup.mjs";
import {prepare,readChart,matchHK,restoreHK,getQuotes,candidates,board,resolveInput,beforeOpen,qualityNote} from "./stocks/market.mjs";
import {decode} from "./stocks/screen.mjs";

const cal=json("sessions");
const time=Date.parse("2026-12-27T22:00:00Z"),next=Date.parse("2026-12-28T07:00:00Z");
const days=tradingWindow(cal,"tw",time),sym="2330.TW";
const raw={symbol:sym,market:"tw",rows:days.map(d=>[d,98,103,97,100])};
const fake=async d=>({asof:d.asof,ref:100,points:d.days.slice(40).map(day=>({day,bar:[100,103,98,101],med:101,hi:105,lo:93,risk:.25}))});
const fresh=async (at=time,r=raw)=>advance(null,r,cal,fake,()=>at,false);
function tmp(t){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),"kronos-check-"));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  return dir;
}

test("HKEX two-line bulletin and secondary half-session candles never substitute bids or zero-volume days",()=>{
  const proof=hkBulletin('DATE: 24 DEC 2026\n<a name = "quotations">\n*  700 TENCENT HKD 100 103 106 12,000\n      104 99 97 1,256,733\n',"2026-12-24");
  assert.deepEqual(proof["0700.HK"],[100,106,97,104,12000]);
  const days=["2026-12-21","2026-12-22","2026-12-23","2026-12-24"];
  const raw={market:"hk",symbol:"0700.HK",rows:days.map(d=>[d,99,101,98,100])};
  raw.rows[3]=[days[3],null,102,102,102];
  const quote=days.map(d=>[d,99,100,101,98,150]);
  quote[3]=[days[3],101,104,106,97,12000];
  const ref={[days[3]]:proof};
  assert.deepEqual(matchHK(raw,quote,ref).rows[3],[days[3],101,106,97,104]);
  assert.equal(matchHK(raw,quote,{[days[3]]:{}}),raw);
  quote[3][5]=0;assert.equal(matchHK(raw,quote,ref),raw);
  quote[3][5]=10;assert.equal(matchHK(raw,quote,ref),raw);
  quote[3][5]=12000;quote[1][2]=99;assert.equal(matchHK(raw,quote,ref),raw);
  quote[1][2]=100;raw.rows[3][1]=102;assert.equal(matchHK(raw,quote,ref),raw);
});

test("a verified half-day observation survives a missing secondary feed without revising actual quotes",async()=>{
  const symbol="0700.HK",market="hk";
  const days=["2026-12-21","2026-12-22","2026-12-23","2026-12-24","2026-12-28"];
  const raw={symbol,market,rows:days.map(d=>[d,99,101,98,100])};
  raw.rows[3]=[days[3],null,97,97,97];
  const actual=Object.fromEntries(raw.rows.map(([d,...v])=>[d,v]));
  actual[days[3]]=[101,106,97,104];
  const book={symbol,actual},proof={[days[3]]:{[symbol]:[100,106,97,104,12000]}};
  const repaired=restoreHK(raw,book,proof);
  assert.deepEqual(repaired.rows[3],[days[3],101,106,97,104]);
  assert.equal(raw.rows[3][1],null);
  assert.equal(restoreHK(raw,{...book,symbol:"0005.HK"}),raw);
  assert.equal(restoreHK(raw,book,{[days[3]]:{}}),raw);
  const meta={symbol,instrumentType:"EQUITY",currency:"HKD",exchangeTimezoneName:"Asia/Hong_Kong"};
  const quote={open:[99,99,99,97,99],high:[101,101,101,97,101],low:[98,98,98,97,98],
    close:[100,100,100,97,100],volume:[1,2,3,0,4]};
  const data={meta,timestamp:days.map(d=>Date.parse(d)/1000),indicators:{quote:[quote]}};
  let calls=0;
  const mock=async()=>{calls++;return {ok:true,json:async()=>({chart:{result:[data]}})};};
  assert.deepEqual(await getQuotes(symbol,mock,proof,book),repaired);
  assert.equal(calls,1);
  actual[days[0]][3]=101;assert.equal(restoreHK(raw,book),raw);
  actual[days[0]][3]=100;actual[days[4]][0]=100;assert.equal(restoreHK(raw,book),raw);
  actual[days[4]][0]=99;raw.rows[3][1]=97;assert.equal(restoreHK(raw,book),raw);
});

test("HK workers receive only adjacent actual candles, never past predictions",async t=>{
  const dir=tmp(t),symbol="0700.HK",at=Date.parse("2026-12-28T09:00:00Z");
  const hk=tradingWindow(cal,"hk",time);
  const first={market:"hk",symbol,rows:hk.slice(0,40).map(d=>[d,98,103,97,100])};
  const book=await fresh(time,first);
  save(path.join(dir,symbol+".json"),book);
  const rows=Array.from({length:1000},(_,i)=>[String(i+1).padStart(4,"0")+".HK","x","industry"]);
  const source=async p=>p.startsWith("market/")?{available:true,cols:["sym","name","ind"],rows,asof:hk[39]}:cal;
  const task=await plan(dir,"hk","",at,source,async()=>"above");
  assert.deepEqual(Object.keys(task.hkSaved),[symbol]);
  const slice=task.hkSaved[symbol];
  assert.deepEqual(Object.keys(slice).sort(),["actual","symbol"]);
  assert.deepEqual(Object.keys(slice.actual),hk.slice(34,40));
  assert.deepEqual(slice.actual["2026-12-24"],[98,103,97,100]);
  const current=structuredClone(first);
  current.rows[39]=["2026-12-24",null,102,102,102];
  current.rows.push(["2026-12-28",105,107,101,106]);
  const repaired=restoreHK(current,slice);
  assert.equal(prepare(repaired,symbol,cal,at).asof,"2026-12-28");
  assert.throws(()=>prepare(current,symbol,cal,at),/GAP/);
});

test("HK and JP require unambiguous inputs and the exchange's own timezone and currency",()=>{
  assert.deepEqual(candidates(" ００７００.hk "),["0700.HK"]);
  assert.deepEqual(candidates("700.hk"),["0700.HK"]);
  assert.deepEqual(candidates("285a.jp"),["285A.T"]);
  assert.deepEqual(candidates("7203"),["7203.TW","7203.TWO"]);
  assert.equal(resolveInput("7203","jp"),"7203.T");
  assert.equal(resolveInput("700","hk"),"0700.HK");
  assert.equal(resolveInput("BRK.B","us"),"BRK-B");
  assert.equal(board("T"),"us");
  assert.throws(()=>resolveInput("0700.HK","tw"),/MARKET/);
  for(const bad of ["0000.HK","../0700.HK","ABC.HK","7.T","ABCD.JP","7203.T.HK"])assert.throws(()=>candidates(bad));
  const q={open:[55],high:[57],low:[54],close:[56],volume:[500]};
  for(const [symbol,market,currency,zone] of [["0700.HK","hk","HKD","Asia/Hong_Kong"],["285A.T","jp","JPY","Asia/Tokyo"]]){
    const info={symbol,currency,exchangeTimezoneName:zone,instrumentType:"EQUITY"};
    const chart=meta=>readChart({chart:{result:[{meta,timestamp:[1798074000],indicators:{quote:[q]}}]}},symbol);
    assert.equal(chart(info).market,market);
    assert.equal(chart({...info,currency:"USD"}),null);
    assert.equal(chart({...info,exchangeTimezoneName:"Asia/Taipei"}),null);
  }
});

test("local close and next opening gate, Christmas, half days and New Year differ by exchange",async()=>{
  const d=(mk,t)=>tradingWindow(cal,mk,Date.parse(t))[39];
  assert.equal(d("hk","2026-12-28T08:29:59Z"),"2026-12-24");
  assert.equal(d("jp","2026-12-28T06:59:59Z"),"2026-12-25");
  assert.equal(d("hk","2026-12-28T08:30Z"),"2026-12-28");
  assert.equal(d("jp","2026-12-28T07:00Z"),"2026-12-28");
  assert.equal(d("hk","2027-01-03T14:00Z"),"2026-12-31");
  assert.equal(d("jp","2027-01-03T14:00Z"),"2026-12-30");
  for(const [market,symbol,opens] of [["jp","7203.T","2026-12-29T00:00Z"],["hk","0700.HK","2026-12-29T01:00Z"]]){
    const open=Date.parse(opens),days=tradingWindow(cal,market,open-1);
    assert.equal(beforeOpen(market,days[40],open-1),true);
    assert.equal(beforeOpen(market,days[40],open),false);
    const q={market,symbol,rows:days.map(d=>[d,98,103,97,100])};
    const b=await fresh(open-1,q);
    assert.equal(b.records[0].asof,"2026-12-28");
    assert.equal((await fresh(open,q)).records.length,0);
    q.rows[33][1]=null;
    assert.ok(qualityNote(q,cal,"GAP",open).includes("39/40"));
    assert.ok(qualityNote(q,cal,"GAP",open).includes(days[33]));
  }
});

test("missed schedules only catch up after the local close on real sessions and never overlap",async()=>{
  const now=Date.parse("2026-12-28T10:02:00Z");
  assert.deepEqual(dueMarkets(cal,now).map(x=>x.mk),["tw","jp","hk"]);
  assert.deepEqual(dueMarkets(cal,Date.parse("2026-12-26T10:02Z")),[]);
  const state=async market=>({market,asof:market==="tw"?"2026-12-28":"2026-12-24",items:[]});
  assert.equal(await missingMarket(cal,[],state,now),"jp");
  assert.equal(await missingMarket(cal,[{status:"queued"}],state,now),null);
  const r={display_title:"Kronos · jp",status:"completed",created_at:"2026-12-28T09:22Z"};
  assert.equal(await missingMarket(cal,[r],state,now),"hk");
  assert.equal(await missingMarket(cal,[],async market=>({market,asof:"2026-12-28",items:[]}),now),null);
  assert.deepEqual(dueMarkets(cal,Date.parse("2026-12-28T23:15Z")).map(x=>x.mk),["us"]);
});

test("reserved Windows stems round-trip without changing the exchange symbol",async t=>{
  const dir=tmp(t);
  assert.equal(stockFile("CON"),"_CON.json");
  assert.equal(stockFile("CONE"),"CONE.json");
  const q={symbol:"CON",market:"us",rows:tradingWindow(cal,"us",time).map(d=>[d,98,103,97,100])};
  const book=await fresh(time,q),safe=path.join(dir,"_CON.json");
  save(process.platform==="win32"?safe:path.join(dir,"CON.json"),book);
  assert.deepEqual(historySymbols(dir),["CON"]);
  assert.deepEqual(read(safe),book);
  assert.deepEqual(historySymbols(dir),["CON"]);
  const calls=[];
  const result=await loadBook("CON",async url=>{
    calls.push(url.split("/").at(-1));
    return calls.length===1?{status:404}:{ok:true,json:async()=>book};
  });
  assert.deepEqual(result,book);
  assert.deepEqual(calls,["_CON.json","CON.json"]);
  assert.deepEqual(await loadBook("CON",async url=>{
    assert.ok(url.endsWith("/_CON.json"));
    return {ok:true,json:async()=>book};
  }),book);
});

test("official daily candles require board, day, positive volume and valid high and low",()=>{
  const data={date:"20261221",stat:"OK",tables:[{},{
    fields:["證券代號","開盤價","最高價","最低價","收盤價","成交股數"],
    data:[["00633L","39.00","39.52","38.68","38.68","794,367"],["1234",10,10,10,10,"0"],
      ["1456",10,9,8,9,185],["3300",10,"--",9,10,500]]
  }]};
  assert.deepEqual(parseDaily(data,"TW","2026-12-21").bars,{"00633L.TW":[39,39.52,38.68,38.68]});
  assert.throws(()=>parseDaily(data,"TWO","2026-12-21"),/SCHEMA/);
  assert.throws(()=>parseDaily(data,"TW","2026-12-22"),/DATE/);
  const otc={stat:"ok",date:"20261221",tables:[{fields:["代號","收盤","開盤","最高","最低","成交股數"],
    data:[["1234","33","32","33","31","10,000"]]}]};
  assert.deepEqual(parseDaily(otc,"TWO","2026-12-21").bars,{"1234.TWO":[32,33,31,33]});
});

test("zero-volume flat TW placeholders contain no observed trade, but positive-volume flat days do",()=>{
  const meta={symbol:sym,instrumentType:"ETF",exchangeTimezoneName:"Asia/Taipei",currency:"TWD"};
  const timestamp=[1798074000,1798160400];
  const q={open:[32,32],high:[32,32],low:[32,32],close:[32,32],volume:[0,9]};
  const raw=readChart({chart:{result:[{meta,timestamp,indicators:{quote:[q]}}]}},sym);
  assert.deepEqual(raw.rows[0].slice(1),[null,null,null,null]);
  assert.deepEqual(raw.rows[1].slice(1),[32,32,32,32]);
});

test("only replace isolated, uncontested gaps with verified adjacent sessions",()=>{
  const dates=days.slice(0,40),bars=Object.fromEntries(dates.map(d=>[d,[98,103,97,100]]));
  const q=structuredClone(raw);
  q.rows[37]=[dates[37],null,null,null,null];
  const before=structuredClone(q);
  assert.throws(()=>prepare(q,sym,cal,time),/GAP/);
  const a=supplement(q,dates,bars);
  assert.deepEqual(prepare(a,sym,cal,time),prepare(raw,sym,cal,time));
  assert.deepEqual(q,before);
  const gone=structuredClone(q);
  gone.rows.splice(37,1);
  assert.deepEqual(supplement(gone,dates,bars),raw);
  assert.equal(supplement(raw,dates,bars),raw);
  assert.equal(supplement(q,dates,{...bars,[dates[36]]:[98,103,97,99]}),q);
  assert.equal(supplement(q,dates,{...bars,[dates[38]]:null}),q);
  assert.equal(supplement(q,dates,{...bars,[dates[37]]:null}),q);
  q.rows[37][4]=88;
  assert.equal(supplement(q,dates,bars),q);
  for(const idx of [[0],[39],[36,37]]){
    const missing=structuredClone(raw);
    for(const i of idx)missing.rows[i]=[dates[i],null,null,null,null];
    assert.equal(supplement(missing,dates,bars),missing);
  }
});

test("use a verified archive after a feed failure only for the matching session",async()=>{
  const book=await fresh();
  const {result}=await previous(sym,async()=>({ok:true,json:async()=>book}));
  assert.equal(isCurrent(result,cal,time),true);
  assert.equal(isCurrent(result,cal,next),false);
  assert.equal(isCurrent(result,null,time),false);
  result.history[0].day=days[0];
  assert.equal(isCurrent(result,cal,time),false);
});

test("CLI plan uses distinct history and exchange paths and the merger can consume it offline",t=>{
  const dir=tmp(t),history=path.join(dir,"history"),exchange=path.join(dir,"tw-quotes");
  fs.mkdirSync(history);
  const rows=Array.from({length:1001},(_,i)=>[(2000+i)+".TW","stock","example"]);
  const data={cols:["sym","name","ind"],available:true,asof:days[39],rows};
  save(path.join(dir,"fixture.json"),{calendar:cal,data,time});
  fs.mkdirSync(exchange);
  const bars=Object.fromEntries(rows.map(([s])=>[s,[98,103,97,100]]));
  for(const day of days.slice(0,40))for(const board of ["TW","TWO"]){
    const values=board==="TW"?bars:Object.fromEntries(rows.map(([s])=>[s+"O",[98,103,97,100]]));
    save(path.join(exchange,day+"."+board+".json"),{day,board,bars:values});
  }
  fs.writeFileSync(path.join(dir,"offline.cjs"),[
    'const {calendar,data,time}=require("./fixture.json");',
    'Date.now=()=>time;',
    'globalThis.fetch=async url=>({ok:true,json:async()=>url.endsWith("sessions.json")?calendar:data});'
  ].join("\n"));
  const run=(action)=>{
    const result=spawnSync(process.execPath,["--require","./offline.cjs",
      fileURLToPath(new URL("./universe.mjs",import.meta.url)),action,history,"tw"],{cwd:dir,
      encoding:"utf8",env:{...process.env,GITHUB_OUTPUT:"",KRONOS_OHLC_DIR:"",KRONOS_TW_DIR:exchange}});
    assert.equal(result.status,0,result.stderr);
  };
  run("plan");
  const job=read(path.join(dir,"plan.json"));
  assert.ok(job.queue.includes(sym));
  assert.deepEqual(job.exchange[sym][days[39]],[98,103,97,100]);
  assert.equal(job.exchange["2330.TWO"],undefined);
  fs.mkdirSync(path.join(dir,"parts"));
  fs.writeFileSync(path.join(dir,"parts","0-0.jsonl"),job.queue.map(s=>JSON.stringify([s,"GAP"])).join("\n"));
  run("merge");
  assert.equal(read(path.join(history,"screen","tw.json")).items.length,job.queue.length);
  assert.deepEqual(read(path.join(history,"_watch.json")),[]);
});

test("all entries assigned once, even on a one-symbol retry",()=>{
  for(const count of [0,1,2,14,293,4984,6201]){
    const queue=Array.from({length:count},(_,i)=>i);
    const got=jobs(queue).flatMap(i=>[0,1,2].flatMap(lane=>assigned(queue,i,lane,3)));
    assert.deepEqual(got.sort((a,b)=>a-b),queue);
  }
});

test("full lists, split boards, class shares and invalid input",async t=>{
  const data={available:true,cols:["name","ind","sym"],rows:[["A","B","BRK.B"]]};
  assert.ok(universe(data,"us").has("BRK-B"));
  assert.throws(()=>universe(data,"tw"));
  assert.throws(()=>universe({...data,rows:[["a","b","../X"]]},"us"));
  const dir=tmp(t);
  const rows=Array.from({length:1300},(_,i)=>["x","z",(2000+i)+".TW"]);
  save(path.join(dir,sym+".json"),await fresh());
  const source=async p=>p.startsWith("market/")?{...data,rows,asof:days[39]}:cal;
  const p=await plan(dir,"tw","",time,source,async()=>"above");
  assert.ok(!p.queue.includes(sym));
  assert.ok(p.queue.includes("6488.TWO"));
  assert.ok(p.queue.length>=1299);
  assert.equal(p.markets.tw.tags[days[39]],"above");
  const late=await plan(dir,"tw","",Date.parse("2026-12-28T03:00:00Z"),source);
  assert.equal(late.queue.length,0);
});

test("merge preserves old forecasts, excludes replay, rejects wrong session and price changes",async()=>{
  const old=await advance(null,raw,cal,fake,()=>time);
  const latest=await fresh(next);
  const b=mergeBook(old,latest,sym,cal,days[40],next);
  assert.equal(b.records.length,2);
  assert.deepEqual(b.replay,old.replay);
  assert.deepEqual(b.records[0],old.records[0]);
  assert.deepEqual(mergeBook(b,latest,sym,cal,days[40],next),b);
  const bad=structuredClone(latest);bad.actual[days[39]][3]=99;
  assert.throws(()=>mergeBook(old,bad,sym,cal,days[40],next),/BASIS/);
  assert.throws(()=>mergeBook(old,latest,sym,cal,days[39],next),/ARCHIVE/);
  assert.throws(()=>mergeBook(old,latest,sym,cal,days[40],time),/ARCHIVE/);
  const c=compact(b,{[days[39]]:"above"}),row=decode({s:sym,...c},1);
  assert.equal(row.s.n,1);assert.equal(row.s.hits,0);assert.equal(row.s.pending,1);
  assert.equal(row.s.upTotal,1);assert.equal(row.s.downTotal,0);
  assert.equal(row.s.mape,.01);assert.equal(row.s.covered,1);
  assert.equal(decode({s:sym,...c},12).s.n,0);
});

test("interrupted workers preserve successful shards and mark missing, stale and late cases",async t=>{
  const dir=tmp(t);
  const q=[sym,"2454.TW","2317.TW","2603.TW"];
  const list=q.map(s=>({s,name:s,ind:"other"}));
  const task={queue:q,manual:[],calendar:cal,markets:{tw:{asof:days[39],list,tags:{},roster:days[39]}}};
  const parts=[[sym,await fresh()],["2317.TW","GAP"]];
  assert.throws(()=>reducePlan(task,dir,[[sym,"GAP"],...parts],time),/UNPLANNED/);
  assert.throws(()=>reducePlan(task,dir,[["BAD","GAP"]],time),/UNPLANNED/);
  const a=reducePlan(task,dir,parts,time);
  assert.deepEqual(a,{updated:1,errors:{MISSING:2,GAP:1}});
  assert.deepEqual(read(path.join(dir,"_watch.json")),[sym]);
  assert.equal(read(path.join(dir,"screen/tw.json")).items.length,4);
  const res=reducePlan(task,dir,parts,time);
  assert.equal(res.updated,0);
  const late=Date.parse("2026-12-28T02:00:00Z");
  assert.equal(mergeBook(null,await fresh(late),sym,cal,days[39],late),null);
});

test("on-demand replay does not mutate the archive or its scores",async()=>{
  const book=await fresh(),snap=structuredClone(book),idx=cal.tw.indexOf(days[39]);
  const sample={...raw,rows:cal.tw.slice(idx-51,idx+1).map(d=>[d,98,103,97,100])};
  const data=prepare(sample,sym,cal,time);
  const forecast=await fake(prepare(sample,sym,cal,time,true));
  const replay=addReplay(book,forecast,data);
  assert.equal(compare(replay,"replay").summary.n,12);
  assert.deepEqual(compare(book).scores,compare(replay).scores);
  assert.deepEqual(book,snap);
  data.history[0][3]=101;
  assert.throws(()=>addReplay(book,forecast,data),/BASIS/);
});

test("raw cache requires same ticker, completed session and sound basis across overlaps",async t=>{
  const dir=tmp(t),records=tmp(t),p=path.join(dir,sym+".json");
  save(path.join(records,sym+".json"),await fresh());
  const q={...raw,at:next,rows:raw.rows.slice(22,41)};
  save(p,q);assert.equal(cached(sym,cal,dir,next,records).rows.length,41);
  save(p,{...q,at:time});assert.equal(cached(sym,cal,dir,next,records),null);
  save(p,{...q,symbol:"2454.TW"});assert.equal(cached(sym,cal,dir,next,records),null);
  q.rows[1][4]=99;save(p,q);assert.equal(cached(sym,cal,dir,next,records),null);
});
