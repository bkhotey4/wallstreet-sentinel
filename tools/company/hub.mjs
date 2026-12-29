import {board, candidates, hkHalfDays, markets, resolveInput, venues} from "../kronos/stocks/market.mjs";
import {activity, evidence, topicMatch} from "./events.mjs";
import {financePanel, hkPanel, rawText, recovery} from "./asia.mjs";
import {decode, fetchScreen} from "../kronos/stocks/screen.mjs";

const $=id=>document.getElementById(id);
const node=(tag,text="",cls="")=>{
  const n=document.createElement(tag);
  if(cls)n.className=cls;
  n.textContent=text;
  return n;
};
const set=(id,value)=>{$(id).textContent=value;};
const num=(x,d=2)=>Number.isFinite(x)?x.toLocaleString("en-US",{maximumFractionDigits:d}):"—";
const pct=x=>Number.isFinite(x)?(x>0?"+":"")+num(x)+"%":"—";
const sign=x=>x>0?"up":x<0?"down":"";
const codeURL=s=>"?symbol="+encodeURIComponent(s);
function anchor(txt,path){
  const a=node("a",txt);
  if(path?.startsWith("https://")||path?.startsWith("?symbol="))a.href=path;
  if(path?.startsWith("https://")){a.target="_blank";a.rel="noopener noreferrer";}
  return a;
}
function stat(host,label,value,cls=""){
  const p=node("div","","stat");
  p.append(node("span",label),node("b",value,cls));$(host).append(p);
}
const official={
  us:["SEC 申報查詢","https://www.sec.gov/edgar/search/"],
  tw:["公開資訊觀測站","https://mops.twse.com.tw/mops/#/web/t05st01"],
  hk:["披露易公告查詢","https://www.hkexnews.hk/search/titlesearch.xhtml"],
  jp:["TDnet 公告查詢","https://www.release.tdnet.info/inbs/I_main_00.html"]
};
const reasons={B:"價格基準待查",R:"補查有價量",N:"補查有價，來源零量",M:"缺收盤價",Z:"成交量為零",V:"成交量未知",U:"未取得歷史檔",O:"有收盤價及成交量"};
function reasonFor(mk,d,flag){
  return mk==="hk"&&hkHalfDays.includes(d)&&flag==="Z"?"半日市零量，待核對占位報價":reasons[flag];
}
const failed={SHORT:"日 K 不足",STALE:"尚無最新收盤",GAP:"缺價或報價異常",BASIS:"價格基準變動",FEED:"行情失敗",NOT_FOUND:"無行情",LATE:"已過封存時間",MISSING:"待補批次",OUTPUT:"未通過輸出檢查",ARCHIVE:"歷史核對失敗",MODEL:"模型失敗",ROLLBACK:"資料回退",CALENDAR:"日曆不足"};
const cache=new Map(),screens=new Map();
let current, request=0, index, selection, check=0, limit=8, page=0;
async function json(name){
  if(name!=="index"&&!markets.includes(name))throw Error("MARKET");
  const mirror=location.hostname==="bkhotey4.github.io"?"https://wallstreet-sentinel.pages.dev/intel/":
    "https://bkhotey4.github.io/wallstreet-sentinel/intel/";
  // Request only market-level files. Never pass the symbol, referring page or cookies to the mirror.
  for(const base of ["./",mirror]){
    try{
      const r=await fetch(base+name+".json",{cache:"no-cache",credentials:"omit",referrerPolicy:"no-referrer",
        signal:AbortSignal.timeout(base==="./"?6000:12000)});
      if(!r.ok)throw Error("FEED");
      const data=await r.json();
      if(name==="index"?markets.some(m=>data?.[m]?.dates):data?.schema===1&&data.market===name&&
         data.stocks&&Array.isArray(data.dates)&&Array.isArray(data.events))return data;
      throw Error("FEED");
    }catch(e){if(base===mirror)throw e;}
  }
}
function book(mk){
  if(!cache.has(mk))cache.set(mk,json(mk).catch(e=>{cache.delete(mk);throw e;}));
  return cache.get(mk);
}
function screen(mk){
  if(!screens.has(mk))screens.set(mk,fetchScreen(mk).catch(()=>{screens.delete(mk);return null;}));
  return screens.get(mk);
}
function graph(){
  if(!current||$("result").hidden)return;
  const {r,data,events}=current;
  const plot=$("plot"),days=data.dates;
  const series=r.series.map((v,i)=>current.mk==="hk"&&hkHalfDays.includes(days[i])&&(r.primary||r.qc)[i]==="Z"?null:v);
  const open=plot.querySelector("details")?.open;
  plot.replaceChildren();set("readout","");
  const good=series.filter(Number.isFinite);
  if(!good.length){
    plot.append(node("p","暫無可核對的歷史收盤價，保留最新報價與事件。","warning"));
    return;
  }
  const lo=Math.min(...good),hi=Math.max(...good),gap=hi-lo||Math.max(1,hi*.01);
  const w=Math.max(236,plot.clientWidth),h=192,edge=Math.min(w*.32,Math.max(44,num(hi,3).length*7+6));
  const x=i=>8+(w-edge-14)*i/Math.max(1,days.length-1);
  const y=v=>hi===lo?83:13+142*(hi-v)/gap;
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 "+w+" "+h);
  svg.setAttribute("aria-label","調整後收盤走勢，從 "+days[0]+" 至 "+days.at(-1)+"。圓點表示同日有消息。");
  svg.setAttribute("role","img");
  function draw(tag,attrs,txt){
    const n=document.createElementNS(svg.namespaceURI,tag);
    Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));
    if(txt!==undefined)n.textContent=txt;
    svg.append(n);return n;
  }
  for(const v of hi===lo?[lo]:[lo,(hi+lo)/2,hi]){
    draw("line",{x1:7,x2:w-edge,y1:y(v),y2:y(v),stroke:"#d4e1e8"});
    draw("text",{x:w-1,y:y(v)+4,"font-size":11,"text-anchor":"end",fill:"#526876"},num(v,3));
  }
  const marks=new Map();
  for(const ev of events)if(!["行情","預定"].includes(ev.kind))marks.set(ev.date,ev);
  let path="";
  series.forEach((v,i)=>{
    if(!Number.isFinite(v))return;
    path+=(Number.isFinite(series[i-1])?" L":" M")+x(i)+" "+y(v);
    if(!Number.isFinite(series[i-1])&&!Number.isFinite(series[i+1]))draw("circle",{cx:x(i),cy:y(v),r:2,fill:"#006c64"});
  });
  draw("path",{d:path,stroke:"#006c64","stroke-width":2.5,fill:"none"});
  series.forEach((v,i)=>{
    if(Number.isFinite(v)&&marks.has(days[i]))draw("circle",{cx:x(i),cy:y(v),r:4.2,fill:"#ad5814",stroke:"white"});
  });
  for(const i of new Set([0,Math.floor(days.length*.5),days.length-1])){
    draw("text",{x:x(i),y:181,"text-anchor":i===0?"start":"middle","font-size":11,fill:"#526876"},days[i].slice(5));
  }
  const line=draw("line",{y1:3,y2:163,stroke:"#6a8795","stroke-dasharray":"3 3"});
  function point(i){
    line.setAttribute("x1",x(i));line.setAttribute("x2",x(i));
    const e=marks.get(days[i]);
    set("readout",days[i]+"　"+num(r.series[i],4)+" · "+(rawText(r,days[i])||reasonFor(current.mk,days[i],r.qc[i])||"待查")+(e?"　"+e.title:""));
  }
  svg.addEventListener("pointermove",ev=>{
    const box=svg.getBoundingClientRect(),xx=(ev.clientX-box.left)*w/box.width;
    point(Math.max(0,Math.min(days.length-1,Math.round((xx-8)/(w-edge-14)*(days.length-1)))));
  });
  point(days.length-1);plot.append(svg);
  const detail=node("details");
  detail.open=Boolean(open);
  detail.append(node("summary","逐日收盤與成交狀態"));
  days.forEach((d,i)=>detail.append(node("div",d+"　"+num(r.series[i],5)+"　"+reasonFor(current.mk,d,(r.primary||r.qc)[i])+(r.rawHK?.[d]?" ／ "+rawText(r,d):""),"note")));
  plot.append(detail);
}
function comparison(r,b){
  const measures=[["個股",r.r1d],["同業中位",r.peer?.[0]],["市場中位",r.marketMedian?.[0]]];
  const span=Math.max(.01,...measures.map(m=>Math.abs(m[1]||0)));
  for(const [label,val] of measures){
    const row=node("div","","bar"),track=node("div","","axis");
    if(Number.isFinite(val)){
      const mark=node("i");
      mark.style.width=Math.abs(val)*50/span+"%";mark.style.left=50+Math.min(0,val)*50/span+"%";
      mark.style.background=val>=0?"var(--gain)":"var(--loss)";track.append(mark);
    }
    row.append(node("span",label),track,node("span",pct(val),sign(val)));$("relative").append(row);
  }
  set("relativeNote",(r.peer?"同業含本檔 "+r.peer[1]+" 檔":"同業資料不足")+"，市場有報酬資料 "+(r.marketMedian?.[1]??"—")+" 檔。依相同報價日 "+(r.date||"待查")+" 比較，向右為上漲。");
  const stale=["stale","quote_only"].includes(r.st)||r.lag;
  stat("rank","全市場技術排名",!stale&&r.rank?r.rank+" / "+b.ranked:"—");
  if(r.fixed)stat("rank","固定池綜合排名",r.fixed.rank+" / "+r.fixed.n+" · "+num(r.fixed.score)+" 分");
  else stat("rank","固定池綜合評分","未納入或資料不足");
  if(r.fixed)$("rank").append(node("small","固定池資料日 "+(r.fixed.asof||"待查")+"，兩種排名分開計算。"));
}
function profile(){
  const {sym,mk,r,data,events}=current;
  for(const id of ["rank","fund","technical","chips","relative","shadow","related"])$(id).replaceChildren();
  set("meta",[venues[mk].label,r.board,r.ind].filter(Boolean).join("　／　"));
  set("name",(r.name||"")+"　"+sym);
  const last=data.dates.at(-1);
  const latest=r.lag&&!r.basisCheck?.[last]&&r.rawHK?.[last];
  set("px",num(latest?latest[0]:r.px,4)+" "+venues[mk].currency);
  set("move",pct(r.r1d));$("move").className=sign(r.r1d);
  set("priceDate","報價日 "+(r.date||"待查")+(r.intraday?"（當日未完成，非收盤）":"")+" · 技術日 "+(r.history_asof||"待查"));
  if(latest){
    set("move",latest[1]?"補查收盤":"補查報價 · 量待查");$("move").className="";
    set("priceDate",last+" 未調整原價 · "+(r.date||"前次")+" 原報價 "+num(r.px,4)+" HKD（"+pct(r.r1d)+"） · 技術日 "+(r.history_asof||"待查"));
  }
  for(const value of [r.lag?"報價日期待查":null,r.stl,r.patl,r.source,events.length+" 筆收錄事件"]){
    if(value)$("chips").append(node("span",value,"badge"));
  }
  hkPanel($("hkSupplement"),r,data.dates);
  comparison(r,data);
  const f=r.fund;
  if(f){
    stat("fund",f.q+(mk==="hk"?" 年報":""),f.label||"—");
    stat("fund","營收年增",pct(f.g));
    for(const [n,v] of [["毛利率年變化",f.gm],["淨利率年變化",f.nm],["自由現金流率年變化",f.fcf]])stat("fund",n,Number.isFinite(v)?(v>0?"+":"")+num(v)+" 個百分點":"—");
  }else if(mk==="jp")financePanel($("fund"),r,sym,data.stats);
  else $("fund").append(node("p","本期財報走向沒有這檔資料。","note"));
  stat("fund",r.vm||"估值指標",num(r.vnow,3));
  if(r.vm)$("fund").append(node("small","估值日 "+(r.vasof||"待查")+" · 歷史百分位 "+num(r.vpct,0)));
  stat("technical","1 個月／6 個月",pct(r.r1m)+" ／ "+pct(r.r6));
  stat("technical","技術分數／RSI",num(r.tech,1)+" ／ "+num(r.rsi,1));
  if(r.fixed)stat("technical","固定池情報分數",num(r.fixed.intel,1));
  if(r.why)$("technical").append(node("p",r.why,"note"));
  const flow=events.find(e=>e.kind==="資金");
  if(r.flows?.length)for(const line of r.flows)$("technical").append(node("p",line,"note"));
  else $("technical").append(node("p",flow?flow.date+" · "+flow.title:mk==="hk"?"未收錄南向活躍股紀錄，不能推定資金流為零。":mk==="jp"?"海外資金僅有市場週報，詳見下方市場背景。":"個股資金流未納入此頁，可回主站查法人與資金動向。","note"));
  $("toK").href="../kronos/stocks/"+codeURL(sym)+"#tracking";
  $("shadow").append(node("small","正在讀取獨立封存紀錄…"));
  const [name,url]=official[mk];set("source",name+" ↗");$("source").href=url;
  if(data.context.length){
    const box=node("div","","panel");box.append(node("h3","市場背景 · 非個股交易"));
    for(const entry of data.context){
      const row=node("div","","row");
      row.append(node("small",entry.date),anchor(entry.title,entry.url));box.append(row);
    }
    $("related").append(box);
  }
  graph();eventsView();
}
function shadows(data,sym){
  const box=$("shadow"),x=data?.items.find(item=>item.s===sym);
  box.replaceChildren();
  const msg=!data?"暫時無法連線至封存服務。":!x?"本次追蹤名單未包含此代號。":x.status?failed[x.status]||"暫無封存":"";
  if(msg){box.append(node("p",(data?.asof||"")+" "+msg,"warning"));return;}
  box.append(node("small","收盤起點 "+x.asof+" · 模擬收盤報酬中位數"));
  for(const h of [1,5,12]){
    const v=decode(x,h),el=node("div","","horizon");
    el.append(node("span","第 "+h+" 日"),node("strong",pct(v.value*100),sign(v.value)),
              node("small",v.day+" · "+(v.s.n?"方向命中 "+v.s.hits+"/"+v.s.n:"尚無到期樣本")));
    box.append(el);
  }
}

function eventsView(){
  const {data,mk,events}=current;
  const mode=$("kind").value,one=$("scope").value==="one";
  const fresh=Date.parse(data.built)-7*86400000;
  const items=one?events:data.events;
  $("scope").options[1].textContent=venues[mk].label+"全市場";
  if(!one&&!current.marketById)current.marketById=new Map(items.map(e=>[e.id,e]));
  const zone={tw:"Asia/Taipei",hk:"Asia/Hong_Kong",us:"America/New_York",jp:"Asia/Tokyo"}[mk];
  const dateFormat=new Intl.DateTimeFormat("sv-SE",{timeZone:zone});
  const today=e=>e.kind!=="行情"&&dateFormat.format(new Date(e.first))===data.localDate;
  const changes=$("changes");changes.replaceChildren();
  for(const [value,label,filter] of [["today","今日首見",today],["correction","更正及更新",e=>e.correction],["verify","最新交易日異動待查",e=>e.kind==="行情"&&e.date===data.dates.at(-1)]]){
    const b=node("button",label+" "+num(items.filter(filter).length,0));
    const filterName=value==="verify"?"latest":value;
    b.setAttribute("aria-pressed",String(mode===filterName));
    b.onclick=()=>{$("kind").value=filterName;limit=8;eventsView();};
    changes.append(b);
  }
  const st=data.stats;
  activity($("actions"),items,data,one,mode,(v,scope)=>{
    $("kind").value=v;
    if(scope)$("scope").value=scope;
    limit=8;eventsView();
    $("events").scrollIntoView();
  });
  const notices=$("announcements");notices.replaceChildren();
  if(["hk","jp"].includes(mk)){
    const feed=mk==="hk"?"東方財富公告索引":"TDnet · やのしん索引";
    const filtered=items.filter(e=>e.kind==="公告");
    const title=node("b",feed+" · "+(one?"個股":"全市場")+"公告 "+num(filtered.length,0)+" 筆");
    const actions=node("div","","quick");
    for(const [scope,text] of [["one","這家公司公告"],["market","全部公司公告"]]){
      const button=node("button",text);
      button.onclick=()=>{$("scope").value=scope;$("kind").value="docs";limit=8;eventsView();};
      actions.append(button);
    }
    notices.append(title,actions,node("small","更新日 "+(st?.disclosureAsOf||"待查")+" · "+num(st?.issuers,0)+" 家有公告"+(st?.partial?" · 本輪來源不完整，保留既有資料":"")+"。公告索引可能延遲。"+(mk==="jp"?"舊文件連結可能到期，可改查公司 IR。":"")));
  }
  if(st)set("metrics",venues[mk].label+" · 當地 "+data.localDate+"。本次整理耗時 "+num(st.ms)+" 毫秒，非行情來源 "+num(st.submissions)+" 筆，合併 "+num(st.merged)+" 筆。收錄公告及申報共 "+num(st.documents)+" 筆，其中 "+num(st.linked)+" 筆附原文或官方查詢入口。"+
    (st.timed?"具發布時間的 "+num(st.timed)+" 筆距首次收錄中位數 "+num(st.medianMin)+" 分鐘，第 95 百分位 "+num(st.p95Min)+" 分鐘。含歷史補登。":"沒有足夠的發布時間可計算延遲。")+"未逐篇人工查核，無法估算漏報率。");
  const agenda=events.filter(e=>e.kind==="預定").sort((a,b)=>a.date.localeCompare(b.date));
  set("calendar",agenda.length?"公司行事曆　"+agenda[0].date+"　"+agenda[0].title:"公司行事曆　尚無已收錄的下一個公布日");
  let selected=items.filter(e=>mode==="all"||topicMatch(mode,e)||
      mode==="today"&&today(e)||mode==="latest"&&e.kind==="行情"&&e.date===data.dates.at(-1)||
      mode==="correction"&&e.correction||mode==="next"&&e.kind==="預定"||
      mode==="fresh"&&Date.parse(e.first)>=fresh&&e.kind!=="行情"||
      mode==="verify"&&e.kind==="行情"||
      mode==="docs"&&["申報","公告","庫藏股"].includes(e.kind)||
      mode==="news"&&["新聞","財報解讀"].includes(e.kind));
  if(mode==="next")selected.reverse();
  const hint=$("chosenEvent");
  hint.replaceChildren();hint.hidden=true;
  if(current.focus){
    const e=current.byId.get(current.focus);
    const clear=node("button","返回完整時間線");
    clear.onclick=()=>{current.focus=null;history.replaceState(null,"",codeURL(current.sym)+"#events");eventsView();};
    hint.append(node("span",e?"已定位到指定事件":"事件已超出收錄範圍，以下顯示現有紀錄"),clear);
    hint.hidden=false;
    if(e)selected=[e];
    current.focus=null;
  }
  set("eventTotal",num(selected.length,0)+" 筆");
  const list=$("eventsList");list.replaceChildren();
  if(!selected.length)list.append(node("p","此範圍尚未收錄符合條件的事件，可查官方原始公告。","note"));
  for(const e of selected.slice(0,limit)){
    const article=node("article","","event"),detail=node("div");
    article.append(node("time",e.date+(e.at?" "+e.at:"")),detail);
    const heading=node("div","","quick");
    if(!one)heading.append(anchor(e.s,codeURL(e.s)));
    heading.append(node("span",e.kind,"badge"));
    if(e.correction)heading.append(node("span","更正／更新","warning"));
    if(e.sources.length>1)heading.append(node("small",e.sources.length+" 個來源連結或出處"));
    detail.append(heading,node("h4",e.title));
    const sources=node("div","","quick");
    for(const x of e.sources){
      sources.append(x.url?anchor(x.source+" ↗",x.url):node("small",x.source));
    }
    detail.append(sources);
    evidence(detail,heading,e,one?current.byId:current.marketById,data.stocks[e.s]?.ind);
    const versions=node("details");
    versions.append(node("summary","首次收錄與版本紀錄"+(e.versions.length?" · 舊版 "+e.versions.length+" 筆":"")));
    const time=s=>s.slice(0,16).replace("T"," ")+" UTC";
    versions.append(node("div","本站首次收錄 "+time(e.first)+" ／ 本版 "+time(e.changed)));
    for(const x of e.versions.slice().reverse()){
      versions.append(node("div",time(x.changed)+" · "+x.title));
      for(const [label,a,b,u] of x.changes||[])versions.append(node("small","舊版　"+label+" "+a+" → "+b+" "+u));
      if(x.facts?.length)versions.append(node("small","舊版　"+x.facts.map(([k,v,u])=>k+" "+num(v,4)+" "+u).join(" ／ ")));
      const figures=t=>t.match(/[+−-]?[0-9]+(?:[,.][0-9]+)*[%億萬元]?/g)?.join("、");
      const old=figures(x.title),now=figures(e.title);
      if(old&&now&&old!==now)versions.append(node("small","舊標題數字 "+old+" ／ 目前 "+now+"（需核對期間及單位）"));
    }
    detail.append(versions);list.append(article);
  }
  $("more").hidden=limit>=selected.length;
  set("eventNote","事件按當地日期顯示，僅在來源有提供時列時間。收錄日可能晚於事件日。行情異動以單日漲跌至少 3% 篩選，歷史僅用有量的相鄰交易日。"+(["hk","jp"].includes(mk)?"公告以來源收錄範圍為限。":"")+"未收錄不代表沒有事件。");
}
function heatmap(){
  const root=$("map");root.replaceChildren();
  for(const mk of markets){
    const line=node("div","","marketRow"),data=index?.[mk];
    line.append(node("b",venues[mk].label));root.append(line);
    if(!data?.dates?.length){line.append(node("span","尚無檢查資料","unavailable"));continue;}
    for(const d of data.dates.slice(-10)){
      const counts=data.health[data.dates.indexOf(d)];
      const n=data.count-(counts.O||0)-(counts.R||0);
      const cls=counts.U?"none":!n?"good":n/data.count>.05?"many":"some";
      const symbol={none:"—",good:"●",many:"!",some:"△"}[cls];
      const cell=node("button",d.slice(5).replace("-","/"),cls);
      cell.append(node("small",symbol+(counts.U?"":" "+num(n,0))));
      const text=venues[mk].label+" "+d+(counts.U?" 無歷史檔":" 有 "+n+" 檔待查，共 "+data.count+" 檔");
      cell.title=text;cell.setAttribute("aria-label",text);
      cell.dataset.key=mk+d;cell.setAttribute("aria-pressed",String(selection?.mk===mk&&selection?.d===d));
      cell.onclick=()=>inspect(mk,d);
      line.append(cell);
    }
  }
}
async function inspect(mk,d){
  const id=++check;selection=null;page=0;$("recovery").replaceChildren();
  for(const option of $("reason").options)if(["R","N","original","recovered","reported","unresolved","basis"].includes(option.value))option.hidden=mk!=="hk";
  $("auditQuery").value="";$("reason").value="issues";$("auditRows").replaceChildren();
  set("page","");set("auditStatus","正在核對 "+venues[mk].label+"…");
  try{
    const data=await book(mk);
    if(id!==check)return;
    const i=data.dates.indexOf(d);
    if(i<0){set("auditStatus","資料版本更新中，請重新整理頁面。");return;}
    selection={mk,d,i,data};
    recovery($("recovery"),data,i,key=>{$("reason").value=key;$("auditQuery").value="";page=0;auditList();});
    heatmap();auditList();
    const k=await screen(mk);
    if(id!==check)return;
    selection.k=k;
    if($("reason").value==="k")auditList();
  }catch(e){if(id===check)set("auditStatus",e.name==="TimeoutError"?"名單連線逾時，請重新點選日期。":"暫時無法取得此市場名單。");}
}
function auditList(){
  if(!selection)return;
  const {mk,d,i,data,k}=selection,mode=$("reason").value,c=data.health[i];
  const root=$("auditRows");root.replaceChildren();
  const keyword=$("auditQuery").value.trim().normalize("NFKC").toUpperCase();
  const base=venues[mk].label+" · ";
  let list=[];
  if(mode==="k"){
    if(k)list=k.items.filter(x=>x.status).map(x=>[x.s,x.name,failed[x.status]||"待核對"]);
    set("auditStatus",base+(k?k.asof+" 最新封存 · "+num(list.length,0)+" / "+num(k.items.length,0)+" 檔未完成":k===null?"封存服務暫時無回應，請稍後重試。":"封存名單讀取中…"));
  }else{
    for(const [s,r] of Object.entries(data.stocks)){
      const flag=r.qc[i];
      const baseGap=data.stats?.recovery?.[i]?.baseline;
      const missing=baseGap?r.gapOn===d:(r.primary||r.qc)[i]==="M";
      if(mode==="lag"?r.lag:mode==="issues"?!["O","R"].includes(flag):mode==="original"?missing:
        mode==="recovered"?missing&&"RO".includes(flag):mode==="reported"?missing&&"NZV".includes(flag):mode==="unresolved"?missing&&"MU".includes(flag):mode==="basis"?missing&&flag==="B":flag===mode){
        const desc=rawText(r,d)||reasonFor(mk,d,flag);
        list.push([s,r.name,mode==="lag"?"報價日 "+(r.date||"未知"):desc+(r.haltSeen?" · "+r.haltSeen+" 停牌標記":"")]);
      }
    }
    set("auditStatus",base+(mode==="lag"?"最近交易日 "+data.dates.at(-1)+" · "+list.length+" 檔報價待查":
      d+" · "+(c.U?"歷史檔尚未載入":"已確認有價量 "+num((c.O||0)+(c.R||0))+" 檔"+(mk==="hk"?"（含補查 "+num(c.R||0)+"）":"")+" · 缺價 "+num(c.M||0)+" · 來源零量 "+num((c.Z||0)+(c.N||0))+" · 量未知 "+num(c.V||0)+(c.B?" · 基準待查 "+num(c.B):""))));
  }
  const rows=list.filter(([s,n])=>(s+" "+(n||"")).toUpperCase().includes(keyword));
  const total=Math.max(1,Math.ceil(rows.length/12));
  page=Math.min(Math.max(0,page),total-1);
  for(const [sym,name,reason] of rows.slice(12*page,12*(page+1))){
    const row=node("div","","row");
    const r=data.stocks[sym];
    const until=["lag","k"].includes(mode)?data.dates.length-1:i;
    const last=r?Math.max(r.qc.lastIndexOf("O",until),r.qc.lastIndexOf("R",until)):-1;
    const status=last>=0?"最近有價量 "+data.dates[last]:"本期無可確認價量";
    const a=anchor(sym+"　"+(name||""),codeURL(sym));
    if(!r)a.href="../kronos/stocks/"+codeURL(sym);
    row.append(a,node("small",reason+" · "+status));
    root.append(row);
  }
  if(!rows.length&&!(mode==="k"&&!k))root.append(node("p","此條件沒有符合的項目。","note"));
  set("page",num(rows.length)+" 檔 · "+(page+1)+" / "+total+" 頁");
  $("back").disabled=page===0;$("forward").disabled=page===total-1;
}
async function lookup(value,venue="",push=true){
  const id=++request;
  current=null;$("result").hidden=true;$("status").className="";
  set("status","正在核對市場與收盤資料…");
  try{
    const resolved=resolveInput(value,venue);
    const choices=candidates(resolved),mk=board(choices[0]);
    const data=await book(mk);
    if(id!==request)return;
    const sym=choices.find(s=>Object.hasOwn(data.stocks,s));
    if(!sym){
      set("status",venues[mk].label+"本期掃描未收錄 "+resolved+"。可確認市場或改查 Kronos。");
      const a=node("a"," 個股行情 ↗");a.href="../kronos/stocks/"+codeURL(resolved);$("status").append(a);
      $("status").className="bad";return;
    }
    $("ticker").value=sym;$("venue").value="";
    if(push)history.pushState(null,"",codeURL(sym));
    const events=data.events.filter(e=>e.s===sym);
    const params=new URLSearchParams(location.search);
    current={sym,mk,r:data.stocks[sym],events,data,query:location.search,byId:new Map(events.map(e=>[e.id,e])),focus:params.get("event")};
    limit=8;$("kind").value=["actions","links","impact","docs"].includes(params.get("view"))?params.get("view"):"all";
    $("scope").value=params.get("scope")==="market"?"market":"one";
    set("status","本站整理 "+data.built.slice(0,16).replace("T"," ")+" UTC · "+venues[mk].label+"名單 "+num(Object.keys(data.stocks).length)+" 檔");
    $("result").hidden=false;
    profile();
    const day=new URLSearchParams(location.search).get("day");
    if(data.dates.length)inspect(mk,data.dates.includes(day)?day:data.dates.at(-1));
    if(["#events","#quality","#financials","#actions"].includes(location.hash))$(location.hash.slice(1)).scrollIntoView();
    const k=await screen(mk);
    if(id===request)shadows(k,sym);
  }catch(e){
    if(id!==request)return;
    $("status").className="bad";$("result").hidden=true;
    set("status",e.name==="TimeoutError"?"市場資料連線逾時，可重新查詢。":["MARKET","SYMBOL"].includes(e.message)?"代號格式或市場不符，請檢查代號和交易所。":"市場資料暫時無法載入，請稍後重試。");
  }
}
function initial(){
  const sym=new URLSearchParams(location.search).get("symbol")||"2330";
  $("ticker").value=sym;lookup(sym,"",false);
}
$("search").onsubmit=e=>{e.preventDefault();lookup($("ticker").value,$("venue").value);};
for(const b of $("examples").children)b.onclick=()=>lookup(b.dataset.s);
for(const id of ["kind","scope"])$(id).onchange=()=>{if(current){limit=8;eventsView();}};
$("more").onclick=()=>{limit+=12;eventsView();};
$("reason").onchange=$("auditQuery").oninput=()=>{page=0;auditList();};
$("back").onclick=()=>{page--;auditList();};
$("forward").onclick=()=>{page++;auditList();};
window.addEventListener("popstate",()=>{if(location.search!==current?.query)initial();});
let plotWidth=0;
new ResizeObserver(([entry])=>{
  if(entry.contentRect.width!==plotWidth){plotWidth=entry.contentRect.width;graph();}
}).observe($("plot").parentElement);
function marketSummary(x){
  const host=$("actionMarkets");
  if(!markets.some(m=>x[m]?.study))return;
  $("overview").hidden=false;
  for(const m of markets){
    const info=x[m]?.study;
    if(!info?.symbol||!info.documents){
      host.append(node("span",venues[m].label+"　暫無收錄","action-market"));continue;
    }
    const card=anchor("",codeURL(info.symbol)+"&scope=market&view=actions#events");
    card.className="action-market";
    const label=node("div","","spread");
    label.append(node("strong",venues[m].label+" ↗"),node("small",num(info.issuers,0)+" 家"+(x[m].partial?" · 更新不全":"")));
    const track=node("span","","count-track"),bar=node("i");
    bar.style.width=(100*info.classified/info.documents)+"%";track.append(bar);
    card.append(label,node("b",num(info.classified,0)+" ／ "+num(info.documents,0)+" 份"),track,
                node("small",info.since+" ～ "+info.latest));
    host.append(card);
  }
}
json("index").then(x=>{index=x;heatmap();marketSummary(x);}).catch(()=>set("map","資料地圖暫時無法載入。"));
initial();
