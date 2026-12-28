// Shared by the public chart endpoint, the browser and the Discord worker.
// Only the symbol crosses the network. Public, split-adjusted daily OHLC, no portfolio context.
export const venues={
  tw:{label:"台股",currency:"TWD",zone:"Asia/Taipei",open:540,cutoff:840,index:"^TWII",benchmark:"台灣加權"},
  us:{label:"美股",currency:"USD",zone:"America/New_York",open:570,cutoff:1020,index:"^GSPC",benchmark:"標普 500"},
  hk:{label:"港股",currency:"HKD",zone:"Asia/Hong_Kong",open:540,cutoff:990,index:"^HSI",benchmark:"恒生指數"},
  jp:{label:"日股",currency:"JPY",zone:"Asia/Tokyo",open:540,cutoff:960,index:"^N225",benchmark:"日經 225"}
};
export const markets=Object.keys(venues);
export function candidates(input) {
  const s = String(input ?? "").normalize("NFKC").trim().toUpperCase();
  const hk=/^(\d{1,5})\.HK$/.exec(s)||/^(\d{1,3})$/.exec(s);
  if(hk&&Number(hk[1])>0)return [String(Number(hk[1])).padStart(4,"0")+".HK"];
  const jp=/^(\d[A-Z0-9]\d[A-Z0-9])\.(T|JP)$/.exec(s);
  if(jp)return [jp[1]+".T"];
  const tw = /^(\d{4,6}[A-Z]?)(?:\.(TW|TWO))?$/.exec(s);
  if (tw) return tw[2] ? [s] : [s + ".TW", s + ".TWO"];
  if (/^[A-Z]{1,6}(?:[.-][A-Z])?$/.test(s)) return [s.replace(".", "-")];
  throw new Error("SYMBOL");
}

export function board(symbol) {
  return /\.TWO?$/.test(symbol)?"tw":symbol.endsWith(".HK")?"hk":symbol.endsWith(".T")?"jp":"us";
}

export function resolveInput(input,market=""){
  let s=String(input??"").normalize("NFKC").trim().toUpperCase();
  if(market==="hk"&&/^\d{1,5}$/.test(s))s+=".HK";
  if(market==="jp"&&/^\d[A-Z0-9]\d[A-Z0-9]$/.test(s))s+=".T";
  const choices=candidates(s);
  if(market&&board(choices[0])!==market)throw Error("MARKET");
  return choices.length>1?s:choices[0];
}

// Bare Windows device names cannot be checked out even when followed by .json.
// Prefix only those stems and keep the exchange symbol untouched inside each book.
export function stockFile(symbol){
  return (/^(CON|PRN|AUX|NUL)$/.test(symbol)?"_":"")+symbol+".json";
}

const clocks={};
export function local(ts, market) {
  const timeZone=venues[market]?.zone;
  if(!timeZone)throw Error("CALENDAR");
  clocks[market] ??= new Intl.DateTimeFormat("en-CA", {timeZone, year:"numeric", month:"2-digit", day:"2-digit",
    hour:"2-digit", minute:"2-digit", hourCycle:"h23"});
  const parts=clocks[market].formatToParts(new Date(ts));
  const d = Object.fromEntries(parts.map(x=>[x.type,x.value]));
  return {day:d.year+"-"+d.month+"-"+d.day, hour:+d.hour, minute:+d.minute};
}

export function readChart(json, symbol) {
  const r = json?.chart?.result?.[0], m = r?.meta, q = r?.indicators?.quote?.[0];
  const market = board(symbol);
  if (!q || !Array.isArray(r.timestamp) || !m || m.symbol?.toUpperCase()!==symbol ||
      !["EQUITY","ETF"].includes(m.instrumentType)) return null;
  if (m.exchangeTimezoneName!==venues[market].zone || m.currency!==venues[market].currency) return null;
  const rows = r.timestamp.slice(-86).map((t,j)=>{
    const i = r.timestamp.length - Math.min(86,r.timestamp.length) + j;
    const day=local(t*1000,market).day;
    const flat=q.volume?.[i]===0 && q.high?.[i]===q.low?.[i];
    // All four identical prices and zero volume carry no traded observation.
    // Keep the gap unless a verified exchange candle supplies the entire day.
    if(market==="tw"&&flat&&q.open?.[i]===q.high?.[i]&&q.close?.[i]===q.high?.[i])
      return [day,null,null,null,null];
    return [day,flat?null:q.open?.[i],q.high?.[i],q.low?.[i],q.close?.[i]];
  });
  return {symbol,market,rows};
}

// HKEX half days are trading days. Some daily feeds replace this candle with a zero-volume quote.
// Keep all observed trades. Verify an unadjusted secondary series against the surrounding raw bars.
export const hkHalfDays=["2026-02-16","2026-12-24","2026-12-31","2027-02-05","2027-12-24","2027-12-31"];
const matchPrice=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&a>0&&b>0&&Math.abs(a/b-1)<.0001;
export function matchHK(raw,rows,proof={}){
  if(raw?.market!=="hk"||!Array.isArray(rows))return raw;
  const alt=new Map();
  for(const item of rows){
    if(!Array.isArray(item)||item.length<6||alt.has(item[0]))return raw;
    const [day,...rest]=item;
    const [o,c,h,l,volume]=rest.map(Number);
    if(![o,c,h,l,volume].every(x=>Number.isFinite(x)&&x>0)||h!==Math.max(o,h,l,c)||l!==Math.min(o,h,l,c))continue;
    alt.set(day,[o,h,l,c,volume]);
  }
  return fillHK(raw,alt,proof,true);
}

// Only actual observations from a validated book can restore a previously checked half day.
// Never use predictions, interpolate, or replace a reported trade.
export function restoreHK(raw,book,proof={}){
  if(raw?.market!=="hk"||book?.symbol!==raw.symbol||!book.actual)return raw;
  return fillHK(raw,new Map(Object.entries(book.actual)),proof,false);
}

function fillHK(raw,alt,proof,checkVolume){
  const result=raw.rows.map((row,i)=>{
    const [day,o,h,l,c]=row;
    if(!hkHalfDays.includes(day)||o!=null||!Number.isFinite(h)||h!==l||h!==c)return row;
    const bar=alt.get(day);
    if(!bar)return row;
    const prior=raw.rows.slice(Math.max(0,i-5),i).filter(r=>r[1]!=null);
    if(prior.length<3||prior.at(-1)[0]!==raw.rows[i-1][0])return row;
    if(!prior.slice(-3).every(r=>r.slice(1).every((v,k)=>matchPrice(v,alt.get(r[0])?.[k]))))return row;
    const next=raw.rows[i+1];
    if(next?.[1]!=null&&alt.has(next[0])&&!matchPrice(next[1],alt.get(next[0])[0]))return row;
    // When the exchange bulletin is available, require prior close, high, low, close and volume too.
    if(proof[day]){
      const ref=proof[day][raw.symbol];
      if(!ref||!matchPrice(prior.at(-1)[4],ref[0])||![1,2,3].every(k=>matchPrice(bar[k],ref[k]))||(checkVolume&&bar[4]!==ref[4]))return row;
    }
    return [day,...bar.slice(0,4)];
  });
  return result.some((r,i)=>r!==raw.rows[i])?{...raw,rows:result}:raw;
}

async function repairHK(raw,fetcher,proof,book){
  raw=restoreHK(raw,book,proof);
  if(raw.market!=="hk"||!raw.rows.slice(-55).some(([d,o,h,l,c])=>hkHalfDays.includes(d)&&o==null&&h===l&&h===c))return raw;
  const code=raw.symbol.split(".")[0].padStart(5,"0"),key="hk"+code;
  for(const url of ["https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param="+key+",day,,,85,",
    "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=116."+code+"&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57&klt=101&fqt=0&lmt=85&end=20500101"]){
    try{
      const res=await fetcher(url,{signal:AbortSignal.timeout(5000),headers:{"User-Agent":"Mozilla/5.0"}});
      if(!res.ok)continue;
      const data=(await res.json()).data;
      const rows=data?.[key]?.qt?.[key]?.[2]===code?data[key].day:
        data?.code===code&&data.market===116?data.klines.map(s=>s.split(",")):null;
      raw=matchHK(raw,rows,proof);
      if(!raw.rows.slice(-55).some(([d,o])=>hkHalfDays.includes(d)&&o==null))break;
    }catch{ /* keep a visible gap if a secondary feed is unavailable */ }
  }
  return raw;
}

export async function getQuotes(input, fetcher=fetch,proof={},book=null) {
  let error = "NOT_FOUND";
  for (const symbol of candidates(input)) {
    for (const host of ["query1","query2"]) {
      try {
        const url = "https://"+host+".finance.yahoo.com/v8/finance/chart/"+encodeURIComponent(symbol)+"?range=6mo&interval=1d";
        const r = await fetcher(url,{headers:{"User-Agent":"Mozilla/5.0"},signal:AbortSignal.timeout?.(8500)});
        if (r.status===404) break;
        if (!r.ok) { error="FEED"; continue; }
        const result=readChart(await r.json(),symbol);
        if (result) return repairHK(result,fetcher,proof,book);
        break;
      } catch { error="FEED"; }
    }
  }
  throw new Error(error);
}

export function tradingWindow(calendar, market, now=Date.now()) {
  const {day,hour,minute}=local(now,market);
  const sessions=calendar?.[market];
  if (!Array.isArray(sessions) || !sessions.length || sessions[0]>day || sessions.at(-1)<day) throw new Error("CALENDAR");
  const i=sessions.findIndex(d=>d>day || (d===day && hour*60+minute<venues[market].cutoff));
  if (i<40 || sessions.length-i<12) throw new Error("CALENDAR");
  const dates=sessions.slice(i-40,i+12);
  if (!dates.every((d,j)=>/^\d{4}-\d\d-\d\d$/.test(d) && (!j || dates[j-1]<d))) throw new Error("CALENDAR");
  return dates;
}

// A dated forecast must have been produced before its very first target opened.
export function afterClose(market, origin, when) {
  const {day,hour,minute}=local(when,market);
  return day>origin || (day===origin && hour*60+minute>=venues[market].cutoff);
}

export function beforeOpen(market, target, when) {
  const {day,hour,minute}=local(when,market);
  return day<target || (day===target && hour*60+minute<venues[market].open);
}

export function prepare(raw, input, calendar, now=Date.now(), replay=false) {
  const {symbol, market, rows}=raw || {};
  if (!candidates(input).includes(symbol) || market!==board(symbol) || !Array.isArray(rows)) throw new Error("FEED");
  let days=tradingWindow(calendar, market, now);
  if (replay) {
    const end=calendar[market].indexOf(days[39])+1;
    if (end<52) throw new Error("SHORT");
    days=calendar[market].slice(end-52,end);
  }
  // Providers may return a zero-volume placeholder on an exchange closure.
  const sessions=new Set(calendar[market]);
  const ended=rows.filter(r=>Array.isArray(r) && r[0]<=days[39]);
  const valid=ended.filter(r=>sessions.has(r[0]));
  if (ended.length>=40 && valid.at(-1)?.[0]!==days[39]) throw new Error("STALE");
  if (valid.filter(r=>r[0]>=days[0]).length>40) throw new Error("GAP");
  const complete=valid.slice(-40);
  if (complete.length<40) throw new Error("SHORT");
  if (complete[39][0]!==days[39]) throw new Error("STALE");
  for (const [i,r] of complete.entries()) {
    const v=r.slice(1);
    if (days[i]!==r[0] || v.length!==4 || !v.every(x=>Number.isFinite(x)&&x>0) ||
        Math.max(...v)!==r[2] || Math.min(...v)!==r[3]) throw new Error("GAP");
  }
  return {symbol,market,asof:days[39],days,history:complete.map(r=>r.slice(1))};
}

// Explain the current quote feed separately from the daily archival job.
export function qualityNote(raw,calendar,code,now=Date.now()){
  if(!["GAP","SHORT","STALE"].includes(code)||!Array.isArray(raw?.rows))return "";
  try{
    const days=tradingWindow(calendar,raw.market,now).slice(0,40);
    const byDay=new Map();
    for(const row of raw.rows){
      if(!Array.isArray(row))continue;
      byDay.set(row[0],byDay.has(row[0])?null:row.slice(1));
    }
    const missing=days.filter(day=>{
      const v=byDay.get(day);
      return !v||v.length!==4||!v.every(x=>Number.isFinite(x)&&x>0)||Math.max(...v)!==v[1]||Math.min(...v)!==v[2];
    });
    if(!missing.length)return "";
    return " "+venues[raw.market].label+"本次行情至 "+days[39]+"，完整 "+(40-missing.length)+"/40 根。缺漏或異常日期為 "+
      missing.slice(-3).join("、")+(missing.length>3?" 等 "+missing.length+" 日":"")+"。";
  }catch{return "";}
}

export const messages={
  SYMBOL:"請輸入個股代號，例如 2330、NVDA、0700.HK 或 7203.T。",
  MARKET:"代號與所選市場不符，請確認市場或改用自動辨識。",
  NOT_FOUND:"找不到這個個股代號，請核對市場及代號。",
  FEED:"暫時無法取得行情，請稍後重試。",
  CALENDAR:"交易日曆不足，暫停預測。",
  SHORT:"未滿 40 根完整日 K，暫停預測。",
  STALE:"最新收盤資料尚未到齊，暫停預測。",
  GAP:"最近 40 個交易日有缺漏或異常價格，暫停預測。",
  MODEL:"模型尚未就緒或下載失敗，請檢查網路後重試。",
  OUTPUT:"本次模型輸出未通過價格檢查，暫停顯示。"
};
