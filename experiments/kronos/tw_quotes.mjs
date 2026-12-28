// Exchange snapshots are shared by all workers. Only cover isolated missing bars,
// never a listing boundary, a trading halt or a change in price basis.
import fs from "node:fs";
import path from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {read,save} from "./stock_daily.mjs";

const valid=v=>Array.isArray(v)&&v.length===4&&v.every(x=>Number.isFinite(x)&&x>0)&&
  v[1]===Math.max(...v)&&v[2]===Math.min(...v);
const closeEnough=(x,y)=>Number.isFinite(x)&&Math.abs(x/y-1)<=.0001;
const number=s=>/^\d+(,\d{3})*(\.\d+)?$/.test(String(s).trim())?Number(String(s).replaceAll(",","")):NaN;

export function parseDaily(data,board,day){
  if(!["TW","TWO"].includes(board)||data?.date!==day.replaceAll("-","")||
     data.stat?.toLowerCase()!=="ok")throw Error("EXCHANGE_DATE");
  const fields=board==="TW"?["證券代號","開盤價","最高價","最低價","收盤價","成交股數"]:
    ["代號","開盤","最高","最低","收盤","成交股數"];
  const t=data.tables?.find(t=>fields.every(k=>t.fields?.includes(k)));
  if(!t?.data?.length)throw Error("EXCHANGE_SCHEMA");
  const [sym,o,h,l,c,vol]=fields.map(k=>t.fields.indexOf(k));
  const bars={};
  for(const row of t.data){
    if(!/^\d{4,6}[A-Z]?$/.test(row[sym])||!(number(row[vol])>0))continue;
    const v=[o,h,l,c].map(i=>number(row[i]));
    if(!valid(v))continue;
    const s=row[sym]+"."+board;
    if(s in bars)throw Error("EXCHANGE_DUPLICATE");
    bars[s]=v;
  }
  return {day,board,bars};
}

// Limit requests to one per exchange every three seconds, and stop on repeated failures.
// Cache only dated, validated snapshots, never a partial or error response.
export async function snapshots(days,dir,fetcher=fetch){
  fs.mkdirSync(dir,{recursive:true});
  const out={};
  await Promise.all(["TW","TWO"].map(async board=>{
    let previous=0,errors=0,hits=0;
    for(const day of days.slice().reverse()){
      if(!/^\d{4}-\d\d-\d\d$/.test(day))throw Error("CALENDAR");
      const file=path.join(dir,day+"."+board+".json");
      let snapshot;
      try{
        const x=read(file);
        if(x.day===day&&x.board===board&&Object.keys(x.bars).length>=300)snapshot=x;
      }catch{ /* missing or invalid cache */ }
      if(!snapshot&&errors<3){
        try{
          await delay(Math.max(0,previous+3100-Date.now()));
          previous=Date.now();
          const url=board==="TW"?
            "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?type=ALLBUT0999&response=json&date="+day.replaceAll("-",""):
            "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?response=json&date="+day.replaceAll("-","/");
          const res=await fetcher(url,{signal:AbortSignal.timeout(10000)});
          if(!res.ok)throw Error("EXCHANGE_HTTP");
          const x=parseDaily(await res.json(),board,day);
          if(Object.keys(x.bars).length<300)throw Error("EXCHANGE_PARTIAL");
          save(file,x);
          snapshot=x;
          errors=0;
        }catch{ errors++; }
      }
      if(!snapshot)continue;
      hits++;
      for(const [s,v] of Object.entries(snapshot.bars)){
        if(s.endsWith("."+board)&&valid(v))(out[s]??={})[day]=v;
      }
    }
    console.log(board,"verified exchange sessions",hits,"of",days.length);
  }));
  return out;
}

export function supplement(raw,days,bars){
  if(!bars||raw?.market!=="tw"||!Array.isArray(raw.rows)||days.length!==40)return raw;
  const values=new Map();
  let prev="";
  for(const r of raw.rows){
    if(!Array.isArray(r)||r.length!==5||typeof r[0]!=="string"||r[0]<=prev)return raw;
    prev=r[0];
    values.set(r[0],r.slice(1));
  }
  const matches=d=>{
    const v=values.get(d),b=bars[d];
    return valid(v)&&valid(b)&&v.every((x,i)=>closeEnough(x,b[i]));
  };
  const added=[];
  for(let i=1;i<39;i++){
    const d=days[i],v=values.get(d),b=bars[d];
    if(!valid(b)||valid(v)||!matches(days[i-1])||!matches(days[i+1]))continue;
    // Reject a disputed price. Even a partial primary bar must agree where populated.
    if(v&&(!v.some(x=>x==null)||v.some((x,k)=>x!=null&&!closeEnough(x,b[k]))))continue;
    added.push([d,...b]);
  }
  if(!added.length)return raw;
  const changed=new Set(added.map(r=>r[0]));
  const rows=raw.rows.filter(r=>!changed.has(r[0])).concat(added).sort((a,b)=>a[0].localeCompare(b[0]));
  return {...raw,rows};
}
