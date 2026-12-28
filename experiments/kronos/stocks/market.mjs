// Shared by the public chart endpoint, the browser and the Discord worker.
// Only the symbol crosses the network. Public, split-adjusted daily OHLC, no portfolio context.
export function candidates(input) {
  const s = String(input ?? "").normalize("NFKC").trim().toUpperCase();
  const tw = /^(\d{4,6}[A-Z]?)(?:\.(TW|TWO))?$/.exec(s);
  if (tw) return tw[2] ? [s] : [s + ".TW", s + ".TWO"];
  if (/^[A-Z]{1,6}(?:[.-][A-Z])?$/.test(s)) return [s.replace(".", "-")];
  throw new Error("SYMBOL");
}

export function board(symbol) { return /\.TWO?$/.test(symbol) ? "tw" : "us"; }

// Bare Windows device names cannot be checked out even when followed by .json.
// Prefix only those stems and keep the exchange symbol untouched inside each book.
export function stockFile(symbol){
  return (/^(CON|PRN|AUX|NUL)$/.test(symbol)?"_":"")+symbol+".json";
}

const clocks={};
function local(ts, market) {
  const timeZone = market === "tw" ? "Asia/Taipei" : "America/New_York";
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
  if (market==="tw" ? (m.exchangeTimezoneName!=="Asia/Taipei" || m.currency!=="TWD") :
      (m.exchangeTimezoneName!=="America/New_York" || m.currency!=="USD")) return null;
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

export async function getQuotes(input, fetcher=fetch) {
  let error = "NOT_FOUND";
  for (const symbol of candidates(input)) {
    for (const host of ["query1","query2"]) {
      try {
        const url = "https://"+host+".finance.yahoo.com/v8/finance/chart/"+encodeURIComponent(symbol)+"?range=6mo&interval=1d";
        const r = await fetcher(url,{headers:{"User-Agent":"Mozilla/5.0"},signal:AbortSignal.timeout?.(8500)});
        if (r.status===404) break;
        if (!r.ok) { error="FEED"; continue; }
        const result=readChart(await r.json(),symbol);
        if (result) return result;
        break;
      } catch { error="FEED"; }
    }
  }
  throw new Error(error);
}

export function tradingWindow(calendar, market, now=Date.now()) {
  const {day,hour}=local(now,market);
  const sessions=calendar?.[market];
  if (!Array.isArray(sessions) || !sessions.length || sessions[0]>day || sessions.at(-1)<day) throw new Error("CALENDAR");
  const i=sessions.findIndex(d=>d>day || (d===day && hour<(market==="tw"?14:17)));
  if (i<40 || sessions.length-i<12) throw new Error("CALENDAR");
  const dates=sessions.slice(i-40,i+12);
  if (!dates.every((d,j)=>/^\d{4}-\d\d-\d\d$/.test(d) && (!j || dates[j-1]<d))) throw new Error("CALENDAR");
  return dates;
}

// A dated forecast must have been produced before its very first target opened.
export function afterClose(market, origin, when) {
  const {day,hour}=local(when,market);
  return day>origin || (day===origin && hour>=(market==="tw"?14:17));
}

export function beforeOpen(market, target, when) {
  const {day,hour,minute}=local(when,market);
  return day<target || (day===target && hour*60+minute<(market==="tw"?540:570));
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

export const messages={
  SYMBOL:"請輸入台美股代號，例如 2330、6488.TWO、NVDA 或 BRK.B。",
  NOT_FOUND:"找不到這個台美股代號，請核對市場及代號。",
  FEED:"暫時無法取得行情，請稍後重試。",
  CALENDAR:"交易日曆不足，暫停預測。",
  SHORT:"未滿 40 根完整日 K，暫停預測。",
  STALE:"最新收盤資料尚未到齊，暫停預測。",
  GAP:"最近 40 個交易日有缺漏或異常價格，暫停預測。",
  MODEL:"模型尚未就緒或下載失敗，請檢查網路後重試。",
  OUTPUT:"本次模型輸出未通過價格檢查，暫停顯示。"
};
