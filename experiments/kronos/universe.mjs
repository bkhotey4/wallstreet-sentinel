// One plan per run. Workers have no write access to history. Only the reducer publishes.
import fs from "node:fs";
import path from "node:path";
import {pathToFileURL} from "node:url";
import {board,hkHalfDays,markets,venues,candidates,resolveInput,prepare,beforeOpen,tradingWindow,getQuotes,stockFile} from "./stocks/market.mjs";
import {validate,horizons,compare,evaluate} from "./stocks/tracking.mjs";
import {snapshots,supplement} from "./tw_quotes.mjs";
import {engine,json} from "./stock_engine.mjs";
import {advance,read,save,quotes,historySymbols} from "./stock_daily.mjs";

const site="https://wallstreet-sentinel.pages.dev/";
const seed=read(new URL("./stock_watch.json",import.meta.url));
const symbols=s=>typeof s==="string" && candidates(s)[0]===s;
const text=x=>typeof x==="string"?x.trim().slice(0,80):"";
const file=(dir,s)=>path.join(dir,stockFile(s));
const optional=(p,other=null)=>fs.existsSync(p)?read(p):other;
const failures=new Set(["FEED","NOT_FOUND","SHORT","GAP","STALE","BASIS","OUTPUT","CALENDAR","ARCHIVE","ROLLBACK","LATE","MODEL","MISSING"]);
const code=e=>failures.has(e.message)?e.message:"MODEL";
const shards=12;

export function universe(obj,mk){
  if(!markets.includes(mk)||!obj?.available||!Array.isArray(obj.cols)||!Array.isArray(obj.rows))throw Error("LIST");
  const [sym,name,ind]=["sym","name","ind"].map(k=>obj.cols.indexOf(k));
  if(Math.min(sym,name,ind)<0)throw Error("COLS");
  const list=new Map();
  for(const row of obj.rows){
    const s=candidates(row[sym])[0];
    if(board(s)!==mk||list.has(s))throw Error("SYMBOL");
    list.set(s,[text(row[name]),text(row[ind])||"未分類"]);
  }
  if(!list.size)throw Error("EMPTY");
  return list;
}

async function fetchJSON(url){
  const res=await fetch(url,{signal:AbortSignal.timeout(25000)});
  if(!res.ok)throw Error("HTTP "+res.status);
  return res.json();
}
async function published(part){
  try{return await fetchJSON(site+part);}
  catch{return fetchJSON("https://bkhotey4.github.io/wallstreet-sentinel/"+part);}
}

// Label market regimes only with the benchmark available at each origin, never the outcome.
async function regime(mk,window){
  const sym=venues[mk].index;
  for(const host of ["query1","query2"]){
    try{
      const r=await fetch("https://"+host+".finance.yahoo.com/v8/finance/chart/"+encodeURIComponent(sym)+"?range=3mo&interval=1d",
        {headers:{"User-Agent":"Mozilla/5.0"},signal:AbortSignal.timeout(8500)});
      const data=await r.json(),result=data.chart.result[0];
      if(result.meta.symbol!==sym||result.meta.instrumentType!=="INDEX")continue;
      const q=result.indicators.quote[0].close;
      const fmt=new Intl.DateTimeFormat("sv-SE",{timeZone:venues[mk].zone});
      const prices=new Map(result.timestamp.map((t,i)=>[fmt.format(t*1000),q[i]]));
      const values=window.slice(20,40).map(d=>prices.get(d));
      if(values.every(x=>Number.isFinite(x)&&x>0))return values[19]>=values.reduce((a,b)=>a+b,0)/20?"above":"below";
    }catch{ /* regime tags are optional */ }
  }
  return null;
}

export function selectUniverse(data,mk,history,manual=[],prev=null){
  const list=universe(data,mk);
  if(prev && list.size<prev.items.length*.8)throw Error("LIST_SHRANK");
  for(const s of [...seed,...manual]){
    if(!symbols(s))throw Error("SYMBOL");
    if(board(s)===mk&&!list.has(s))list.set(s,["","未分類"]);
  }
  const result=[];
  for(const [s,[name,ind]] of list){
    const p=file(history,s);
    let origin=null,through=null;
    if(fs.existsSync(p)){
      const b=validate(read(p),s);
      origin=b.records.at(-1)?.asof??null;
      through=b.through;
    }
    result.push({s,name,ind,origin,through});
  }
  // Prioritise existing enrollees on a partial run.
  return result.sort((a,b)=>Number(seed.includes(b.s))-Number(seed.includes(a.s))||
    Number(!!b.origin)-Number(!!a.origin)||a.s.localeCompare(b.s));
}

export async function plan(history,market,add="",now=Date.now(),source=published,tag=regime){
  if(![...markets,"all"].includes(market))throw Error("MARKET");
  const bundled=json("sessions");
  const live=await source("kronos/stocks/sessions.json").catch(()=>null);
  const calendar={...bundled,...live};
  const manual=optional(path.join(history,"screen/manual.json"),[]);
  let requested="";
  if(add){
    requested=(await getQuotes(resolveInput(add,market==="all"?"":market))).symbol;
    if(market!=="all"&&board(requested)!==market)throw Error("MARKET");
    if(!manual.includes(requested))manual.push(requested);
  }
  const result={calendar,manual,markets:{},queue:[],quotes:{}};
  for(const mk of markets){
    if(market!=="all" && market!==mk)continue;
    const days=tradingWindow(calendar,mk,now),asof=days[39];
    const prev=optional(path.join(history,"screen",mk+".json"));
    let data;
    try{
      data=await source("market/"+mk+".json");
      if(data.rows.length<1000||data.rows.length>15000||prev&&data.rows.length<prev.items.length*.8)throw Error("LIST_SIZE");
      universe(data,mk);
    }catch(e){
      if(!prev?.items.length)throw e;
      console.warn("::warning::"+mk+" roster unavailable, using last verified roster");
      data={available:true,asof:prev.roster,cols:["sym","name","ind"],rows:prev.items.map(x=>[x.s,x.name,x.ind])};
    }
    const list=selectUniverse(data,mk,history,manual,prev);
    const open=beforeOpen(mk,days[40],now);
    const queue=list.filter(x=>x.through!==asof||open&&x.origin!==asof);
    const tags={...prev?.tags};
    if(open&&!tags[asof]){
      const env=await tag(mk,days);
      if(env)tags[asof]=env;
    }
    result.markets[mk]={list,asof,roster:text(data.asof),tags,open};
    result.queue.push(...queue.filter(x=>open||x.origin).map(x=>x.s));
    console.log(mk,asof,"roster",list.length,"market window open",open);
  }
  if(requested)result.queue.sort((a,b)=>Number(b===requested)-Number(a===requested));
  if(process.env.KRONOS_OHLC_DIR){
    for(const s of result.queue){
      const q=cached(s,calendar,process.env.KRONOS_OHLC_DIR,now,history);
      if(q)result.quotes[s]=q;
    }
    console.log("Reused complete OHLC from market scan:",Object.keys(result.quotes).length);
  }
  if(result.markets.hk){
    const recent=tradingWindow(calendar,"hk",now).slice(0,40);
    // Pass just the half-day bars and adjacent prices from validated archives to the workers.
    const near=new Set();
    for(const d of hkHalfDays){
      const i=calendar.hk.indexOf(d);
      if(recent.includes(d))for(const a of calendar.hk.slice(Math.max(0,i-5),i+2))near.add(a);
    }
    if(near.size){
      result.hkSaved={};
      for(const s of result.queue){
        if(board(s)!=="hk"||result.quotes[s]||!fs.existsSync(file(history,s)))continue;
        const {actual}=validate(read(file(history,s)),s);
        if(!hkHalfDays.some(d=>near.has(d)&&actual[d]))continue;
        result.hkSaved[s]={symbol:s,actual:Object.fromEntries([...near].filter(d=>actual[d]).map(d=>[d,actual[d]]))};
      }
    }
  }
  return result;
}

export function jobs(queue){
  const n=Math.min(shards,Math.ceil(queue.length/180));
  return Array.from({length:n},(_,i)=>i);
}

export function assigned(queue,part,lane,lanes){
  const n=jobs(queue).length;
  if(![part,lane,lanes].every(Number.isInteger)||part<0||part>=n||lane<0||lane>=lanes)throw Error("PART");
  return queue.filter((_,i)=>i%(n*lanes)===part+n*lane);
}

export function cached(s,calendar,dir,now,history){
  if(!dir)return null;
  try{
    const raw=read(file(dir,s));
    if(raw.symbol!==s||!Number.isFinite(raw.at)||raw.at>now)return null;
    if(raw.rows.length<40&&history){
      const book=validate(read(file(history,s)),s);
      // Only prepend older bars after confirming the overlap and the same split basis.
      const matches=raw.rows.filter(([d])=>book.actual[d]);
      if(matches.length<3||matches.some(([d,,,,v])=>!Number.isFinite(v)||Math.abs(v/book.actual[d][3]-1)>.0001))return null;
      const prefix=Object.keys(book.actual).filter(d=>d<raw.rows[0][0]).sort().slice(-40);
      raw.rows=[...prefix.map(d=>[d,...book.actual[d]]),...raw.rows];
    }
    const data=prepare(raw,s,calendar,now);
    if(tradingWindow(calendar,raw.market,raw.at)[39]!==data.asof)return null;
    return raw;
  }catch{return null;}
}

// Parse the two-line HKEX quotation table only. Its ask and bid are not opening prices.
export function hkBulletin(html,day){
  const date=new Date(day+"T00:00:00Z");
  const tag=date.getUTCDate()+" "+date.toLocaleString("en-US",{timeZone:"UTC",month:"short"}).toUpperCase()+" "+date.getUTCFullYear();
  if(!html.slice(0,2000).replace(/\s+/g," ").includes("DATE: "+tag))throw Error("HK_DATE");
  const start=html.indexOf('name = "quotations"');
  if(start<0)throw Error("HK_TABLE");
  const lines=html.slice(start).split(/<a name/i,1)[0].split(/\r?\n/);
  const results={};
  for(let i=0;i+1<lines.length;i++){
    const row=/^[*\s]*(\d{1,4})\s+.+?\s+HKD\s+([\d.]+)\s+\S+\s+([\d.]+)\s+([\d,]+)\s*$/.exec(lines[i]);
    if(!row)continue;
    const next=/^\s+([\d.]+)\s+\S+\s+([\d.]+)\s+[\d,]+\s*$/.exec(lines[i+1]);
    if(!next)continue;
    const s=row[1].padStart(4,"0")+".HK";
    const values=[+row[2],+row[3],+next[2],+next[1],Number(row[4].replaceAll(",",""))];
    if(values.every(v=>Number.isFinite(v)&&v>0)&&!results[s])results[s]=values;
  }
  return results;
}

async function hongKongDaily(days){
  const proof={};
  for(const day of days.filter(d=>hkHalfDays.includes(d))){
    try{
      const url="https://www.hkex.com.hk/eng/stat/smstat/dayquot/d"+day.slice(2).replaceAll("-","")+"e.htm";
      const r=await fetch(url,{signal:AbortSignal.timeout(22000)});
      if(!r.ok)throw Error("HK_HTTP");
      const prices=hkBulletin(await r.text(),day);
      if(Object.keys(prices).length<300)throw Error("HK_PARTIAL");
      proof[day]=prices;
      console.log("HKEX",day,"verified quotations",Object.keys(prices).length);
    }catch{console.warn("::warning::HKEX bulletin unavailable for "+day);}
  }
  return proof;
}

export async function worker(task,out,part,lane,lanes,limit=80*60*1000){
  const end=Date.now()+limit;
  let forecast,hit=0,repaired=0;
  const run=data=>{forecast??=engine();return forecast.then(fn=>fn(data));};
  const batch=assigned(task.queue,part,lane,lanes);
  fs.mkdirSync(out,{recursive:true});
  const pathOut=path.join(out,part+"-"+lane+".jsonl");
  const done=new Set();
  if(fs.existsSync(pathOut))throw Error("DUPLICATE");
  for(const s of batch){
    if(Date.now()>end)break;
    const mk=board(s), m=task.markets[mk];
    let entry;
    try{
      const days=tradingWindow(task.calendar,mk);
      if(days[39]!==m.asof)throw Error("LATE");
      const reused=task.quotes?.[s];
      const raw=reused||await quotes(s,task.hkDaily,task.hkSaved?.[s]);
      if(raw.symbol!==s)throw Error("FEED");
      if(reused)hit++;
      const data=mk==="tw"&&!reused?supplement(raw,days.slice(0,40),task.exchange?.[s]):raw;
      const fresh=await advance(null,data,task.calendar,run,Date.now,false);
      if(data!==raw)repaired++;
      if(fresh.through!==m.asof)throw Error("LATE");
      entry=[s,fresh];
    }catch(e){entry=[s,code(e)];}
    fs.appendFileSync(pathOut,JSON.stringify(entry)+"\n");
    done.add(s);
    if(done.size%25===0)console.log("part",part,lane,done.size,"/",batch.length,"reused",hit);
    // Bound requests even if a feed is rejecting every symbol.
    if(typeof entry[1]==="string")await new Promise(r=>setTimeout(r,900));
  }
  console.log("part",part,lane,"processed",done.size,"of",batch.length,"reused",hit,"exchange supplements",repaired);
  if(done.size!==batch.length)process.exitCode=1;
}

// Verify every archive and join only observations after the previous cutoff. Never replace a record.
export function mergeBook(old,fresh,s,calendar,asof,now=Date.now()){
  validate(fresh,s);
  const mk=board(s);
  const dates=calendar[mk],end=dates.indexOf(asof);
  const f=fresh.records[0];
  if(fresh.through!==asof||fresh.replay||fresh.records.length>1||end<39||
    Object.keys(fresh.actual).length!==40||dates.slice(end-39,end+1).some(d=>!fresh.actual[d])||
    f&&(f.asof!==asof||Date.parse(f.createdAt)>now||f.points.some((p,i)=>p.day!==dates[end+1+i])))throw Error("ARCHIVE");
  if(!old)return f?fresh:null;
  validate(old,s);
  if(old.through>asof)throw Error("ROLLBACK");
  const book=structuredClone(old);
  for(const [d,v] of Object.entries(fresh.actual)){
    if(book.actual[d]&&Math.abs(v[3]/book.actual[d][3]-1)>.0001)throw Error("BASIS");
    if(d>old.through)book.actual[d]=v;
  }
  book.through=asof;
  if(f&&old.records.at(-1)?.asof!==asof)book.records.push(f);
  return validate(book,s);
}

export function compact(book,tags={}){
  const f=book?.records.at(-1);
  if(!f)return null;
  const {scores}=compare(book);
  const bins=horizons.map(()=>({above:[0,0],below:[0,0]}));
  for(const r of book.records){
    const tag=tags[r.asof];
    if(!["above","below"].includes(tag))continue;
    const rows=evaluate(r,book.actual,book.through);
    horizons.forEach((h,i)=>{
      const row=rows[h-1],b=bins[i][tag];
      if(row.state==="scored"){b[1]++;b[0]+=Number(row.direction);}
    });
  }
  return {asof:f.asof,through:book.through,h:horizons.map((h,i)=>{
    const p=f.points[h-1],s=scores[i];
    return [p.day,p.med/f.ref-1,p.lo/f.ref-1,p.hi/f.ref-1,p.risk,s.n,s.hits,s.pending,s.missing,s.mape,
      s.covered,...bins[i].above,...bins[i].below];
  })};
}

export function reducePlan(task,history,parts,now=Date.now()){
  const allowed=new Set(task.queue),entries=new Map(),errors={};
  for(const [s,x] of parts){
    if(!allowed.has(s)||entries.has(s))throw Error("UNPLANNED");
    if(typeof x==="string"&&!failures.has(x))throw Error("INVALID");
    entries.set(s,x);
  }
  const screen=path.join(history,"screen");
  fs.mkdirSync(screen,{recursive:true});
  let updated=0;
  for(const [mk,m]of Object.entries(task.markets)){
    if(!markets.includes(mk))throw Error("MARKET");
    const items=[];
    for(const {s,name,ind}of m.list){
      if(!symbols(s)||board(s)!==mk)throw Error("SYMBOL");
      const p=file(history,s);
      let book=optional(p);
      if(book)validate(book,s);
      let status=null;
      if(allowed.has(s)){
        const part=entries.get(s);
        if(!part||typeof part==="string")status=part||"MISSING";
        else {
          try {
            const next=mergeBook(book,part,s,task.calendar,m.asof,now);
            if(next&&JSON.stringify(book)!==JSON.stringify(next)){
              save(p,next);
              book=next;
              updated++;
            }
          }catch(e){
            if(!failures.has(e.message))throw e;
            status=code(e);
          }
        }
      }
      const snapshot=compact(book,m.tags);
      if(snapshot?.asof===m.asof)status=null;
      else status??="LATE";
      if(status)errors[status]=(errors[status]??0)+1;
      items.push({s,name,ind,status,...snapshot});
    }
    const state={version:1,market:mk,roster:m.roster,asof:m.asof,tags:m.tags,items};
    save(file(screen,mk),state);
    console.log(mk,m.asof,"current",items.filter(x=>!x.status).length,"of",items.length);
  }
  save(file(screen,"manual"),task.manual);
  const names=historySymbols(history);
  if(!names.every(symbols))throw Error("SYMBOL");
  save(file(history,"_watch"),names);
  console.log("updated",updated,"archived",names.length,"unavailable",errors);
  return {errors,updated};
}

async function main(){
  const [action,dir,market,add]=process.argv.slice(2);
  if(action==="plan"||action==="merge")historySymbols(dir);
  if(action==="plan"){
    const p=await plan(dir,market,add);
    const exchangeDir=process.env.KRONOS_TW_DIR;
    if(exchangeDir&&p.queue.some(s=>board(s)==="tw"&&!p.quotes[s])){
      const days=tradingWindow(p.calendar,"tw").slice(0,40);
      if(days[39]!==p.markets.tw.asof)throw Error("LATE");
      try{
        const bars=await snapshots(days,exchangeDir);
        p.exchange=Object.fromEntries(p.queue.filter(s=>bars[s]&&!p.quotes[s]).map(s=>[s,bars[s]]));
      }
      catch{console.warn("::warning::TW exchange backup unavailable, keeping primary quotes");}
    }
    if(p.queue.some(s=>board(s)==="hk"&&!p.quotes[s])){
      p.hkDaily=await hongKongDaily(tradingWindow(p.calendar,"hk").slice(0,40));
    }
    save("plan.json",p);
    const matrix=jobs(p.queue);
    const outputs="matrix="+JSON.stringify(matrix.length?matrix:[0])+"\nwork="+p.queue.length+"\n";
    console.log(outputs);
    if(process.env.GITHUB_OUTPUT)fs.appendFileSync(process.env.GITHUB_OUTPUT,outputs);
  }else if(action==="work")await worker(read("plan.json"),dir,+market,+add,3);
  else if(action==="merge"){
    const p=read("plan.json"), parts=[];
    if(fs.existsSync("parts")){
      for(const f of fs.readdirSync("parts")){
        if(!/^\d+-\d+\.jsonl$/.test(f))continue;
        const lines=fs.readFileSync(path.join("parts",f),"utf8").split("\n").filter(Boolean);
        for(const line of lines)parts.push(JSON.parse(line));
      }
    }
    const {errors,updated}=reducePlan(p,dir,parts);
    const issues=Object.entries(errors).filter(([k])=>!["LATE","STALE","NOT_FOUND","GAP","SHORT"].includes(k));
    if(issues.length)console.warn("::warning::Kronos "+JSON.stringify(issues));
    if(errors.MISSING||errors.ARCHIVE||errors.CALENDAR||errors.MODEL||errors.ROLLBACK||
        errors.FEED>Math.max(5,p.queue.length*.05)||p.queue.length>100&&!updated&&errors.FEED)process.exitCode=2;
  }else throw Error("MODE");
}
if(process.argv[1]&&pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url)await main();
