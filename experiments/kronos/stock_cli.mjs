import fs from "node:fs";
import {prepare,getQuotes,messages,tradingWindow} from "./stocks/market.mjs";
import {loadBook,compare,addReplay,frozenForecast,previous} from "./stocks/tracking.mjs";
import {engine,json} from "./stock_engine.mjs";

async function query({input,calendar=json("sessions"),origin=""}) {
  // Read a current, validated archive without a redundant quote/model request.
  const archive=await previous(input).catch(()=>null);
  if(archive && (origin!=="replay"||archive.book.replay)){
    try{
      const dates=tradingWindow(calendar,archive.result.market);
      if(archive.result.asof===dates[39]&&archive.result.points.every((p,i)=>p.day===dates[40+i])&&
         archive.result.history.every((r,i)=>r.day===dates[i+28]))
        return attach({...archive.result,stale:false},archive.book,origin);
    }catch{ /* Re-check the feed, then use the stale label if only history is available. */ }
  }
  let raw,data,now;
  try {
    raw=await getQuotes(input);
    now=Date.now();
    data=prepare(raw,input,calendar,now);
  } catch(e) {
    const old=archive;
    if (!old) throw e;
    return attach(old.result,old.book,origin);
  }
  let archiveError=false,forecast;
  let book=archive?.book.symbol===data.symbol?archive.book:await loadBook(data.symbol).catch(()=>{archiveError=true;return null;});
  const run=async x=>{
    forecast??=await engine();
    return forecast(x);
  };
  const result=frozenForecast(book,data) || await run(data);
  if (!book || (origin==="replay"&&!book.replay)) {
    result.archiveError=archiveError;
    try {
      const past=prepare(raw,input,calendar,now,true);
      book=addReplay(book,await run(past),data);
    } catch { /* A new listing may have only 40–51 valid sessions. */ }
  }
  return attach(result,book,origin);
}

function attach(result,book,origin) {
  if (origin && (origin==="replay" ? !book?.replay : !book?.records.some(r=>r.asof===origin)))
    return {error:"查無此預測起點。請選已有事前封存的日期，或留空取得預設疊圖。"};
  if (book) result.tracking=compare(book,origin);
  return result;
}

try {
  console.log(JSON.stringify(await query(JSON.parse(fs.readFileSync(0,"utf8")))));
} catch (e) {
  console.log(JSON.stringify({error:messages[e.message] || messages.MODEL}));
}
