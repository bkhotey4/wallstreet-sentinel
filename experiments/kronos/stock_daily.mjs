// Run from the project root with a separate data-only checkout. Never backdate a live forecast.
import fs from "node:fs";
import path from "node:path";
import {pathToFileURL} from "node:url";
import {beforeOpen,board,markets,candidates,getQuotes,restoreHK,prepare,tradingWindow,stockFile} from "./stocks/market.mjs";
import {validate,freeze,model} from "./stocks/tracking.mjs";
import {json,engine} from "./stock_engine.mjs";

export async function advance(prior,raw,calendar,forecast,clock=()=>Date.now(),withReplay=true) {
  const now=clock(), {symbol,market}=raw;
  const input=prepare(raw,symbol,calendar,now);
  const {asof,days,history}=input;
  const old=prior ? validate(prior,symbol):null;
  if (old && old.through>asof) throw Error("ROLLBACK");
  const book=old ? structuredClone(old):{schema:1,model,symbol,through:asof,actual:{},records:[],replay:null};
  // Avoid joining pre-split targets to rescaled prices. Do not revise previously observed values.
  history.forEach((bar,i)=>{
    const d=days[i], original=book.actual[d];
    if (original && Math.abs(bar[3]/original[3]-1)>.0001) throw Error("BASIS");
    if (!original && (!old || d>old.through)) book.actual[d]=bar;
  });
  book.through=asof;
  if (book.records.at(-1)?.asof!==asof && beforeOpen(market,days[40],clock())) {
    const prediction=await forecast(input);
    const when=new Date(clock());
    if (beforeOpen(market,days[40],when.getTime())) book.records.push(freeze(prediction,when));
  }
  if (withReplay && !book.replay) {
    // One separately labeled example to inspect before enough real predictions mature.
    let earlier;
    try { earlier=prepare(raw,symbol,calendar,now,true); } catch { /* fewer than 52 valid sessions */ }
    if (earlier) book.replay=freeze(await forecast(earlier),new Date(clock()));
  }
  return validate(book,symbol);
}

export async function quotes(symbol,proof,book) {
  try { return await getQuotes(symbol,fetch,proof,book); }
  catch {
    const r=await fetch("https://wallstreet-sentinel.pages.dev/api/kronos?symbol="+encodeURIComponent(symbol),
      {signal:AbortSignal.timeout(20000)});
    if (!r.ok) throw Error("FEED");
    const data=await r.json();
    if (data.symbol!==symbol) throw Error("FEED");
    return restoreHK(data,book,proof);
  }
}

export function read(file) {
  if (fs.lstatSync(file).isSymbolicLink()) throw Error("LINK");
  return JSON.parse(fs.readFileSync(file,"utf8"));
}
export function save(file,data) {
  const tmp=file+"."+process.pid+".new";
  fs.writeFileSync(tmp,JSON.stringify(data)+"\n",{flag:"wx"});
  fs.renameSync(tmp,file);
}

export function historySymbols(dir){
  const names=[];
  for(const name of fs.readdirSync(dir)){
    if(name==="_watch.json"||!name.endsWith(".json"))continue;
    const s=name.slice(0,-5).replace(/^_/,"");
    if(candidates(s)[0]!==s)throw Error("WATCH");
    const safe=stockFile(s);
    if(name!==safe){
      if(name!==s+".json"||fs.existsSync(path.join(dir,safe)))throw Error("WATCH");
      // Rename the verified legacy book in the isolated data checkout, byte for byte.
      validate(read(path.join(dir,name)),s);
      fs.renameSync(path.join(dir,name),path.join(dir,safe));
    }
    names.push(s);
  }
  return names.sort();
}

async function main(){
  const [dir,market="all",calendarFile,addSymbol]=process.argv.slice(2);
  if (!dir || !["all",...markets].includes(market)) throw Error("Expected data directory and market");
  const calendar=calendarFile?read(calendarFile):json("sessions");
  const symbols=read(new URL("./stock_watch.json",import.meta.url));

  fs.mkdirSync(dir,{recursive:true});
  if (fs.lstatSync(dir).isSymbolicLink()) throw Error("PATH");
  // Only a maintainer can request an additional public symbol via workflow_dispatch.
  // Existing data files keep their symbol enrolled on subsequent scheduled runs.
  for(const s of historySymbols(dir))if(!symbols.includes(s))symbols.push(s);
  if (addSymbol) {
    const resolved=(await getQuotes(addSymbol).catch(async ()=>{
      for (const s of candidates(addSymbol)) {
        try { return await quotes(s); } catch { /* try the other TW board */ }
      }
      throw Error("FEED");
    })).symbol;
    if (!symbols.includes(resolved)) symbols.push(resolved);
  }
  if (symbols.length!==new Set(symbols).size || symbols.some(s=>candidates(s)[0]!==s)) throw Error("WATCH");
  let forecast,failed=0;
  for(const s of symbols) {
    if (market!=="all" && market!==board(s)) continue;
    try {
      const file=path.join(dir,stockFile(s));
      const prior=fs.existsSync(file)?validate(read(file),s):null;
      const dates=tradingWindow(calendar,board(s));
      if (prior?.replay && prior.through===dates[39] && prior.records.at(-1)?.asof===dates[39]) {
        console.log(s,prior.through,"unchanged");
        continue;
      }
      const raw=await quotes(s);
      const book=await advance(prior,raw,calendar,async data=>{
        forecast??=await engine();
        return forecast(data);
      });
      if (JSON.stringify(prior)!==JSON.stringify(book)) save(file,book);
      console.log(s,book.through,book.records.length,"live",book.replay?1:0,"replay");
    } catch(e) {
      failed++;
      console.error(s,/^[A-Z_]{2,20}$/.test(e.message)?e.message:"UPDATE_FAILED");
    }
  }
  const available=symbols.filter(s=>fs.existsSync(path.join(dir,stockFile(s)))).sort();
  const catalog=path.join(dir,"_watch.json");
  if (!fs.existsSync(catalog) || JSON.stringify(read(catalog))!==JSON.stringify(available)) save(catalog,available);
  if (failed) process.exitCode=1;
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) await main();
