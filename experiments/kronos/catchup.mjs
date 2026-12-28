// Run only inside the existing cloud heartbeat. No bot, model, private data or alert dependencies.
import fs from "node:fs";
import {pathToFileURL} from "node:url";
import {local,markets,venues,tradingWindow,beforeOpen} from "./stocks/market.mjs";

export function dueMarkets(calendar,now=Date.now()){
  const result=[];
  for(const mk of markets){
    const {day,hour,minute}=local(now,mk);
    const minutes=hour*60+minute-venues[mk].cutoff;
    // Give the primary scheduled job an hour to start. Only try on this market's trading day.
    if(minutes<60||minutes>330||!calendar[mk]?.includes(day))continue;
    const days=tradingWindow(calendar,mk,now);
    if(days[39]===day&&beforeOpen(mk,days[40],now))result.push({mk,day,minutes});
  }
  return result.sort((a,b)=>b.minutes-a.minutes);
}

export async function missingMarket(calendar,runs,screen,now=Date.now()){
  if(!Array.isArray(runs)||runs.some(r=>r.status!=="completed"))return null;
  for(const {mk,day,minutes} of dueMarkets(calendar,now)){
    const attempts=runs.filter(r=>r.display_title==="Kronos · "+mk &&
      Date.parse(r.created_at)>=now-minutes*60000-60000);
    if(attempts.length>=2||attempts.some(r=>now-Date.parse(r.created_at)<60*60000))continue;
    const last=await screen(mk);
    if(last&&(!/^20\d\d-\d\d-\d\d$/.test(last.asof)||last.market!==mk||!Array.isArray(last.items)))continue;
    if(!last||last.asof<day)return mk;
  }
  return null;
}

async function main(){
  const calendar=JSON.parse(fs.readFileSync(new URL("./stocks/sessions.json",import.meta.url),"utf8"));
  if(!dueMarkets(calendar).length)return;
  const repo=process.env.REPO,token=process.env.GH_TOKEN;
  if(!token||!repo||!/^[-.\w]+\/[-.\w]+$/.test(repo))throw Error("CONFIG");
  const request=(route,extra={})=>fetch("https://api.github.com/repos/"+repo+"/"+route,{
    signal:AbortSignal.timeout(5000),...extra,
    headers:{Authorization:"Bearer "+token,Accept:"application/vnd.github.raw+json","Content-Type":"application/json"}});
  const api="actions/workflows/kronos.yml/";
  const r=await request(api+"runs?branch=main&per_page=30");
  if(!r.ok)throw Error("RUNS "+r.status);
  const mk=await missingMarket(calendar,(await r.json()).workflow_runs,async key=>{
    const data=await request("contents/screen/"+key+".json?ref=kronos-history");
    if(data.status===404)return null;
    if(!data.ok)throw Error("SCREEN "+data.status);
    return data.json();
  });
  if(!mk)return;
  console.log("Kronos catch-up",mk);
  if(process.argv[2]!=="--dispatch"||process.env.GITHUB_ACTIONS!=="true")return;
  const res=await request(api+"dispatches",{method:"POST",body:JSON.stringify({ref:"main",inputs:{market:mk}})});
  if(!res.ok)throw Error("DISPATCH "+res.status);
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url)await main();
