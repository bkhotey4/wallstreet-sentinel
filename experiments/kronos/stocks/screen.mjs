// Small, market-level files. Fetch individual OHLC books only when opening a ticker.
import {board,candidates,venues} from "./market.mjs";
import {historyRoot,horizons} from "./tracking.mjs";

export function decode(entry,h){
  const [day,value,lo,hi,risk,n,hits,pending,missing,mape,covered,upN,upTotal,downN,downTotal]=entry.h[horizons.indexOf(h)];
  return {day,value,lo,hi,risk,s:{n,hits,pending,missing,mape,covered,upN,upTotal,downN,downTotal},
    market:board(entry.s),symbol:entry.s,asof:entry.asof,through:entry.through,name:entry.name,ind:entry.ind};
}
export async function fetchScreen(market){
  const res=await fetch(historyRoot+"screen/"+market+".json",{credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(16000)});
  if(!res.ok)throw Error("SUMMARY");
  const b=await res.json();
  if(b.version!==1||b.market!==market||!Array.isArray(b.items)||!b.items.length||
    !b.items.every(x=>candidates(x.s)[0]===x.s&&board(x.s)===market&&typeof x.ind==="string"&&typeof x.name==="string"&&
      (x.status||x.asof===b.asof&&x.h?.length===3&&x.h.every(r=>r.length===15&&r.slice(1,9).every(Number.isFinite)&&
        (r[5]===0?r[9]===null:Number.isFinite(r[9]))&&r[6]<=r[5]&&r[2]<=r[1]&&r[1]<=r[3]))))throw Error("SUMMARY");
  return b;
}

const label={SHORT:"日 K 不足",STALE:"尚無最新收盤",GAP:"缺價或報價異常",BASIS:"價格基準變動",FEED:"行情失敗",NOT_FOUND:"無行情",
  LATE:"已過封存時間",MISSING:"待補批次",OUTPUT:"未通過輸出檢查",ARCHIVE:"歷史核對失敗",MODEL:"模型失敗",ROLLBACK:"資料回退",CALENDAR:"日曆不足"};
const mk=k=>venues[k].label;
const pct=n=>(100*n).toFixed(1)+"%";
const signed=n=>(n>0?"+":"")+pct(n);
const ratio=(a,b)=>b?pct(a/b)+"（"+a+"/"+b+"）":"尚無樣本";
const el=(parent,tag,cls,t)=>{
  const node=document.createElement(tag);node.className=cls;
  if(t!=null)node.textContent=t;
  parent.append(node);return node;
};

// All rates refer to these tickers only. Never pool currencies or treat pending results as misses.
export function coverage(root,sets,choose,filter){
  root.replaceChildren();
  const {market,sector,query}=filter;
  for(const b of sets){
    if(market!=="all"&&market!==b.market)continue;
    const list=b.items.filter(x=>(!sector||x.ind===sector)&&(!query||(x.s+" "+x.name).toUpperCase().includes(query)));
    if(!list.length)continue;
    const ready=list.filter(x=>!x.status),pending=list.filter(x=>x.status);
    const box=el(root,"article","kn-cover"),title=el(box,"h3","");
    el(title,"span","",mk(b.market)+" · 已封存 "+ready.length+" / "+list.length+" 檔");
    el(title,"strong","",pct(ready.length/list.length));
    el(box,"p","sub","收盤 "+b.asof+"　名單 "+(b.roster||"未提供")+"　"+venues[b.market].currency);
    const track=el(box,"div","kn-track");
    const groups=new Map();
    for(const x of pending)groups.set(x.status,(groups.get(x.status)||0)+1);
    for(const [code,count] of [["ok",ready.length],...groups]){
      const bar=el(track,"i","");
      bar.style.width=(count/list.length*100)+"%";
      bar.style.background=code==="ok"?"#187a79":code==="SHORT"?"#8195c4":code==="GAP"?"#ebb577":"#b77372";
      bar.title=(code==="ok"?"已封存":label[code]||code)+" "+count+" 檔";
    }
    if(ready.length){
      el(box,"p","sub","事前方向命中率 · 點日數查看排行");
      horizons.forEach((h,i)=>{
        let hits=0,n=0,waiting=0,missing=0;
        for(const row of ready){
          const v=row.h[i];hits+=v[6];n+=v[5];waiting+=v[7];missing+=v[8];
        }
        const line=el(box,"div","kn-rate"),button=el(line,"button","","第 "+h+" 日");
        button.setAttribute("aria-label","查看"+mk(b.market)+"第 "+h+" 日命中率");
        button.onclick=()=>choose(b.market,h);
        const slot=el(line,"div","");
        if(n)el(slot,"i","").style.width=100*hits/n+"%";
        const status=n?ratio(hits,n):waiting?"待到期 "+waiting+" 筆":"尚無樣本";
        el(line,"span","",status);
        line.title="已命中 "+hits+" / "+n+" 筆，待到期 "+waiting+" 筆，缺價 "+missing+" 筆";
      });
    }
    if(!pending.length)continue;
    const d=el(box,"details","");
    el(d,"summary","","未完成 "+pending.length+" 檔 · "+Array.from(groups,([k,n])=>(label[k]||k)+" "+n).join("　"));
    d.open=!!query;
    const reason=el(d,"select","");
    reason.setAttribute("aria-label",mk(b.market)+"未完成原因");
    reason.add(new Option("全部原因",""));
    for(const [code,n] of groups)reason.add(new Option((label[code]||code)+" ("+n+")",code));
    const field=el(d,"input","");
    field.placeholder="查未完成代號或名稱";field.type="search";field.setAttribute("aria-label",field.placeholder);
    const out=el(d,"div",""),pager=el(d,"div","kn-missing-pages");
    const prev=el(pager,"button","","前 15 檔"),count=el(pager,"span",""),next=el(pager,"button","","後 15 檔");
    function missing(offset=0){
      const key=field.value.trim().toUpperCase();
      const rows=pending.filter(x=>(!reason.value||x.status===reason.value)&&(x.s+" "+x.name).toUpperCase().includes(key));
      out.replaceChildren();
      for(const x of rows.slice(offset,offset+15)){
        const a=el(out,"a","",x.s+" "+x.name+" · "+(label[x.status]||x.status));
        a.href="?symbol="+encodeURIComponent(x.s)+"#tracking";
      }
      if(!rows.length)out.append("查無符合項目。");
      pager.style.display=rows.length>15?"flex":"none";
      prev.disabled=!offset;next.disabled=offset+15>=rows.length;
      count.textContent=(offset+1)+"–"+Math.min(offset+15,rows.length)+" / "+rows.length;
      prev.onclick=()=>missing(offset-15);next.onclick=()=>missing(offset+15);
    }
    field.oninput=reason.onchange=()=>missing();missing();
  }
}
function distribution(box,rows,key,limits,labels,colors){
  const heat=el(box,"div","kn-heat");
  const buckets=Array(labels.length).fill(0);
  for(const r of rows){
    let i=limits.findIndex(m=>key(r)<m);
    buckets[i<0?limits.length:i]++;
  }
  buckets.forEach((n,i)=>{
    const tile=el(heat,"span","",labels[i]);
    tile.style.background="color-mix(in srgb, "+colors[i]+" "+(12+50*n/rows.length)+"%, white)";
    el(tile,"b","",n+" 檔");
  });
}

function scatter(box,rows){
  const canvas=el(box,"canvas","");
  canvas.setAttribute("role","img");
  canvas.setAttribute("aria-label","橫軸模擬收盤報酬中位數，縱軸期間曾跌至少 5% 的路徑比例。下方排名圖可查個別股票。");
  const caption=el(box,"p","kn-read","點選散點可查看代號、模擬報酬與路徑比例。");
  const points=[];
  function draw(){
    if(!canvas.isConnected||canvas.clientWidth<100)return;
    const w=canvas.clientWidth,r=Math.min(2,devicePixelRatio||1);
    canvas.width=Math.round(w*r);canvas.height=205*r;
    const ctx=canvas.getContext("2d");
    ctx.scale(r,r);
    const max=Math.max(.01,...rows.map(x=>Math.abs(x.value)));
    const x=v=>40+(v/max+1)/2*(w-62),y=v=>166-148*v;
    ctx.font='11px system-ui';ctx.fillStyle="#466079";ctx.strokeStyle="#d4dfe8";
    ctx.textAlign="right";
    for(const p of [0,.5,1]){
      ctx.fillText(p*100+"%",35,y(p)+4);
      ctx.beginPath();ctx.moveTo(40,y(p));ctx.lineTo(w-22,y(p));ctx.stroke();
    }
    ctx.beginPath();ctx.moveTo(x(0),y(0));ctx.lineTo(x(0),y(1));ctx.stroke();
    ctx.textAlign="left";ctx.fillText(signed(-max),26,185);
    ctx.textAlign="center";ctx.fillText("0%",x(0),185);
    ctx.textAlign="right";ctx.fillText(signed(max),w-2,185);
    points.length=0;
    for(const item of rows){
      const a=x(item.value),b=y(item.risk);
      points.push([a,b,item]);ctx.fillStyle=item.value>=0?"#0569a8aa":"#b15c21aa";
      ctx.beginPath();ctx.arc(a,b,3,0,2*Math.PI);ctx.fill();
    }
  }
  canvas.onclick=ev=>{
    let best=Infinity,item;
    for(const [x,y,p]of points){
      const d=Math.hypot(ev.offsetX-x,ev.offsetY-y);
      if(d<best){best=d;item=p;}
    }
    if(item&&best<21){
      caption.replaceChildren();
      const a=el(caption,"a","",item.symbol+" "+item.name+" · "+signed(item.value)+" ｜ "+pct(item.risk)+" ↗");
      a.href="?symbol="+encodeURIComponent(item.symbol);
    }
  };
  return draw;
}

let observer;
export function overview(root,groups,h,choose){
  observer?.disconnect();
  root.replaceChildren();
  const draws=[];
  for(const rows of groups.values()){
    if(!rows.length)continue;
    const b=rows[0],box=el(root,"div","kn-market");
    el(box,"h3","",mk(b.market)+" · 第 "+h+" 日 · "+rows.length+" 檔");
    el(box,"p","sub",b.asof+" → "+b.day+"　收盤報酬中位數分布");
    distribution(box,rows,r=>r.value,[-.05,0,.05],["< −5%","−5% 至 <0","0 至 <5%","≥ 5%"],["#e09859","#ffd4a0","#a6d7f8","#68aadc"]);
    const hit=rows.reduce((a,r)=>a+r.s.hits,0),count=rows.reduce((a,r)=>a+r.s.n,0);
    const stat=el(box,"div","kn-score");
    el(stat,"p","",count?"事前方向命中 "+ratio(hit,count)+" · 按已核對筆數加總":"事前方向命中 · 尚無到期樣本");
    function rate(name,n,d){
      if(!d)return;
      const line=el(stat,"div","kn-rate");
      el(line,"span","",name);
      const track=el(line,"div","");
      const bar=el(track,"i","");
      bar.style.width=(n/d*100)+"%";
      el(line,"span","",ratio(n,d));
    }
    const scores=rows.filter(r=>r.s.n>0);
    if(scores.length){
      el(box,"p","sub","各股收盤平均絕對誤差率 · 有效 "+scores.length+" 檔");
      distribution(box,scores,r=>r.s.mape,[.01,.03,.05],["< 1%","1 至 <3%","3 至 <5%","≥ 5%"],["#8fcacf","#a6d7f8","#ffd4a0","#e09859"]);
      const total=k=>rows.reduce((a,r)=>a+r.s[k],0);
      rate("全體",hit,count);
      rate("均線上",total("upN"),total("upTotal"));
      rate("均線下",total("downN"),total("downTotal"));
      el(stat,"p","sub","以預測當日"+venues[b.market].benchmark+"收盤與 20 日均線分組，線上含持平。缺大盤資料的樣本僅計入全體。");
    }else el(box,"p","sub","到期後才顯示誤差分布和大盤環境比較，缺價與回放不計。");
    const sectors=new Map();
    for(const r of rows){
      const list=sectors.get(r.ind)||[];list.push(r.value);sectors.set(r.ind,list);
    }
    const all=[...sectors].map(([name,v])=>{
      v.sort((a,b)=>a-b);const k=Math.floor(v.length/2);
      return {name,n:v.length,m:(v[k]+v[Math.floor((v.length-1)/2)])/2};
    }).sort((a,b)=>b.m-a.m);
    el(box,"p","sub",b.market==="hk"&&sectors.size===1&&sectors.has("港股")?
      "港股主板名單未分產業，顯示所選個股的報酬中位數。":"產業報酬中位數 · 點名稱篩選 · 各檔等權");
    const max=Math.max(.0001,...all.map(r=>Math.abs(r.m)));
    let other;
    for(const [i,r] of all.entries()){
      if(i===4){other=el(box,"details","");el(other,"summary","","另 "+(all.length-4)+" 個產業");}
      const line=el(other||box,"div","kn-sector");
      el(line,"button","",r.name+" ("+r.n+")").onclick=()=>choose(r.name);
      const track=el(line,"div","");
      track.style.background="linear-gradient(90deg,transparent 49.5%,#a7baca 49.5% 50.5%,transparent 50.5%)";
      const bar=el(track,"i","");
      bar.style.width=50*Math.abs(r.m)/max+"%";
      bar.style.marginLeft=50+50*Math.min(0,r.m)/max+"%";
      if(r.m<0)bar.style.background="#e2a268";
      el(line,"span","",signed(r.m));
    }
    const d=el(box,"details","");
    el(d,"summary","","模擬報酬與下跌風險散點圖");
    el(d,"p","sub","橫軸為模擬收盤報酬中位數。縱軸為期間內收盤曾比起點低至少 5% 的路徑比例。點可能重疊。");
    const draw=scatter(d,rows);draws.push(draw);d.ontoggle=draw;
  }
  observer=new ResizeObserver(()=>draws.forEach(fn=>fn()));observer.observe(root);
}
