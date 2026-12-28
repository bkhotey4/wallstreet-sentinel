// Both clients evaluate the same frozen forecasts. No price from an unfinished session is used.
import {afterClose,beforeOpen,board,candidates,tradingWindow,stockFile} from "./market.mjs";
export const historyRoot="https://raw.githubusercontent.com/bkhotey4/wallstreet-sentinel/kronos-history/";
export const horizons=[1,5,12];
export const model="Kronos-mini/40x64/v1";
const day=d=>typeof d==="string" && /^20\d\d-\d\d-\d\d$/.test(d) &&
  Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10)===d;
const positive=n=>Number.isFinite(n) && n>0;
const shape=(obj,keys)=>obj && Object.keys(obj).sort().join(",")===keys;
const validBar=b=>Array.isArray(b) && b.length===4 && b.every(positive) &&
  b[1]===Math.max(...b) && b[2]===Math.min(...b);

function checkRecord(f,market,through,replay) {
  if (!shape(f,"asof,createdAt,points,ref") || !day(f.asof) || f.asof>through || !positive(f.ref) ||
      !Array.isArray(f.points) || f.points.length!==12 || typeof f.createdAt!=="string" ||
      !Number.isFinite(Date.parse(f.createdAt)) || new Date(f.createdAt).toISOString()!==f.createdAt) return false;
  if (!replay && (!beforeOpen(market,f.points[0].day,Date.parse(f.createdAt)) ||
      !afterClose(market,f.asof,Date.parse(f.createdAt)))) return false;
  if (replay && f.points.at(-1).day>through) return false;
  return f.points.every((p,i)=>shape(p,"bar,day,hi,lo,med,risk") && day(p.day) &&
    p.day>(i ? f.points[i-1].day : f.asof) && positive(p.med) && positive(p.lo) && positive(p.hi) &&
    p.lo<=p.med && p.med<=p.hi && Number.isFinite(p.risk) && p.risk>=0 && p.risk<=1 &&
    (p.bar===null || validBar(p.bar) && p.bar[3]===p.med));
}

export function validate(book,symbol) {
  const market=board(symbol);
  if (!shape(book,"actual,model,records,replay,schema,symbol,through") || book.symbol!==symbol ||
      candidates(symbol)[0]!==symbol || book.schema!==1 || book.model!==model || !day(book.through) ||
      !Array.isArray(book.records) || !book.actual || Array.isArray(book.actual) ||
      !Object.entries(book.actual).every(([k,b])=>day(k) && k<=book.through && validBar(b)) ||
      !book.records.every((r,i)=>checkRecord(r,market,book.through,false) &&
        (!i || r.asof>book.records[i-1].asof) && book.actual[r.asof]?.[3]===r.ref) ||
      (book.replay!==null && (!checkRecord(book.replay,market,book.through,true) ||
        book.actual[book.replay.asof]?.[3]!==book.replay.ref))) throw Error("ARCHIVE");
  return book;
}

export function freeze({asof,ref,points},when=new Date()) {
  return {asof,ref,points,createdAt:when.toISOString()};
}

export function evaluate(f,actual,through) {
  return f.points.map(p=>{
    const bar=p.day<=through ? actual[p.day]:null;
    if (!bar) return {day:p.day,state:p.day>through?"pending":"missing"};
    const close=bar[3];
    return {day:p.day,actual:bar,state:"scored",
      direction:Math.sign(p.med-f.ref)===Math.sign(close-f.ref),
      color:p.bar ? Math.sign(p.med-p.bar[0])===Math.sign(close-bar[0]):null,
      error:Math.abs(p.med-close)/close, covered:close>=p.lo && close<=p.hi};
  });
}

export function stats(rows) {
  const done=rows.filter(r=>r.state==="scored"), n=done.length;
  const count=key=>done.filter(row=>row[key]).length;
  return {n,hits:count("direction"),covered:count("covered"),
    colors:count("color"),colorN:done.filter(r=>r.color!==null).length,
    mape:n?done.reduce((s,r)=>s+r.error,0)/n:null,
    pending:rows.filter(r=>r.state==="pending").length,missing:rows.filter(r=>r.state==="missing").length};
}

export function compare(book,selected="") {
  const {actual,through,records,replay}=book;
  const history=records.map(f=>evaluate(f,actual,through));
  const scores=horizons.map(h=>({h,...stats(history.map(items=>items[h-1]))}));
  // Prefer a completed origin. Until one matures, show a live partial result before any replay.
  const useful=records.filter((_,i)=>history[i].some(r=>r.state==="scored"));
  const lastFull=records.findLast((_,i)=>history[i].every(r=>r.state==="scored"));
  const f=(selected==="replay" ? replay:records.find(r=>r.asof===selected)) ||
    lastFull || useful[0] || replay || records.at(-1);
  const rows=f?evaluate(f,actual,through):[];
  return {through,scores,count:records.length,f,replay:!!f && f===replay,rows,summary:stats(rows)};
}

export function replayBook(prediction,input) {
  const {symbol,asof,days,history}=input;
  const actual=Object.fromEntries(history.map((bar,i)=>[days[i],bar]));
  return validate({schema:1,symbol,model,through:asof,actual,records:[],replay:freeze(prediction)},symbol);
}

// Attach an on-demand illustration in memory. Do not write it or change any forward scores.
export function addReplay(book,prediction,input){
  if(!book)return replayBook(prediction,input);
  if(book.symbol!==input.symbol||book.through!==input.asof||
    input.days.slice(0,40).some((d,i)=>book.actual[d]?.[3]!==input.history[i][3]))throw Error("BASIS");
  return validate({...book,replay:freeze(prediction)},book.symbol);
}

export async function loadBook(symbol,fetcher=fetch) {
  if (candidates(symbol)[0]!==symbol) throw Error("SYMBOL");
  const get=name=>fetcher(historyRoot+name,{credentials:"omit",referrerPolicy:"no-referrer",
    signal:AbortSignal.timeout(8000)});
  const name=stockFile(symbol);
  let res=await get(name);
  // Also read the legacy URL during the move and while CDN copies expire.
  if(res.status===404&&name!==symbol+".json")res=await get(symbol+".json");
  if (res.status===404) return null;
  if (!res.ok) throw Error("ARCHIVE");
  return validate(await res.json(),symbol);
}

// Reuse the frozen output only when it corresponds to this exact market session and price basis.
export function frozenForecast(book,input) {
  const f=book?.records.at(-1);
  if (!f || f.asof!==input.asof || f.ref!==input.history[39][3] || book.symbol!==input.symbol) return null;
  return {symbol:input.symbol,market:input.market,ref:f.ref,asof:f.asof,points:f.points,paths:64,
    history:input.history.slice(-12).map((bar,i)=>({day:input.days[i+28],bar}))};
}

// When the current public feed is incomplete, a verified record is still current
// only if its history and every forecast day match the exchange calendar.
export function isCurrent(result,calendar,now=Date.now()){
  try{
    const dates=tradingWindow(calendar,result.market,now);
    return result.asof===dates[39]&&result.points.length===12&&result.history.length===12&&
      result.points.every((p,i)=>p.day===dates[40+i])&&result.history.every((r,i)=>r.day===dates[i+28]);
  }catch{return false;}
}

export async function previous(input,fetcher=fetch) {
  for(const symbol of candidates(input)){
    const book=await loadBook(symbol,fetcher);
    const record=book?.records.at(-1);
    if(!record) continue;
    const history=Object.keys(book.actual).filter(day=>day<=record.asof).sort().slice(-12)
      .map(day=>({day,bar:book.actual[day]}));
    if(history.length===12) return {book,result:{...record,symbol,market:board(symbol),history,paths:64,stale:true}};
  }
  return null;
}
