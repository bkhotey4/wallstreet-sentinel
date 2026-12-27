// Load only public, precomputed summaries when comparison is requested. Never run a model here.
import {compare,loadBook} from "./tracking.mjs";
import {board} from "./market.mjs";
import {symbols} from "./watch.mjs";

const $=id=>document.getElementById(id);
const percent=n=>(n*100).toFixed(1)+"%";
const signed=n=>n===0?"0%":(n<0?"−":"+")+(Math.abs(n)<.00005?"<0.01%":(Math.abs(n)*100).toFixed(2)+"%");
const details=$("compare");
let loaded=null;

function node(parent,tag,cls,text){
  const el=document.createElement(tag);
  el.className=cls;
  if(text!=null) el.textContent=text;
  parent.appendChild(el);
  return el;
}

function point(book,h,metric){
  const f=book.records.at(-1), p=f.points[h-1];
  const info={symbol:book.symbol,day:p.day,asof:f.asof,through:book.through,market:board(book.symbol)};
  if(metric==="accuracy"){
    const s=compare(book).scores.find(s=>s.h===h);
    return {...info,s,value:s.n ? s.hits/s.n:null};
  }
  if(metric==="risk") return {...info,value:p.risk};
  return {...info,value:p.med/f.ref-1,lo:p.lo/f.ref-1,hi:p.hi/f.ref-1};
}

function plot(group,h,metric){
  const range=metric==="range",accuracy=metric==="accuracy";
  const rows=group.slice().sort((a,b)=>(b.value??-1)-(a.value??-1)||a.symbol.localeCompare(b.symbol));
  const good=rows.filter(r=>r.value!==null);
  const ref=rows[0];
  const market=ref.market==="tw"?"台股":"美股";
  const panel=node($("comparePanels"),"div","kn-panel");
  node(panel,"h3","",market+" · "+(accuracy?"核對至 "+ref.through:"起點 "+ref.asof+" → "+ref.day)+" · "+rows.length+" 檔");
  const grid=node(panel,"div","kn-split"),chart=node(grid,"div","kn-ranges"),note=node(grid,"aside","kn-note");
  // Use the same axis across the entire group. Ranges can cross the zero line.
  const domain=range? Math.max(.01,...rows.flatMap(r=>[Math.abs(r.lo),Math.abs(r.hi)])):1;
  const max=range?Math.ceil(domain*100)/100:1;
  const scale=node(chart,"div","kn-line kn-scale");
  node(scale,"span","","點代號查詢");
  const axis=node(scale,"span","");
  for (const t of (range?["−"+percent(max),"0","+"+percent(max)]:["0","50%","100%"]))node(axis,"span","",t);
  node(scale,"span","",range?"中位數":accuracy?"命中 / 樣本":"路徑比例");
  const x=v=>range?50+50*v/max:v*100;
  const read=node(note,"div","kn-value");
  const buttons=new Map();
  function inspect(r){
    for(const [item,button] of buttons)button.setAttribute("aria-pressed",String(item===r));
    read.replaceChildren();
    node(read,"b","",r.symbol+" · 第 "+h+" 日");
    if(range){
      node(read,"strong","",signed(r.value));
      node(read,"p","","收盤報酬 P10 至 P90 為 "+signed(r.lo)+" 至 "+signed(r.hi)+"。");
      node(read,"p","",r.lo<=0&&r.hi>=0?"區間跨過或碰到 0，模擬結果涵蓋起點收盤價。":
        "這段模擬區間全部"+(r.lo>0?"高於":"低於")+"起點收盤價。");
    }else if(accuracy){
      const s=r.s;
      node(read,"strong","",s.n?percent(r.value):s.pending?"待到期":"無樣本");
      node(read,"p","","已命中 "+s.hits+" 筆，共核對 "+s.n+" 筆。待到期 "+s.pending+" 筆，缺報價 "+s.missing+" 筆。");
    }else{
      node(read,"strong","",percent(r.value));
      node(read,"p","","64 條路徑中有 "+Math.round(r.value*64)+" 條在前 "+h+" 日內，至少一次收盤較起點低 5% 或更多。");
    }
  }
  for (const r of rows){
    const row=node(chart,"div","kn-line kn-stock");
    const link=node(row,"a","kn-ticker");
    link.href="?symbol="+encodeURIComponent(r.symbol)+(accuracy?"#tracking":"");
    node(link,"b","",r.symbol);
    const button=node(row,"button","kn-select");
    button.type="button";
    buttons.set(r,button);
    const rail=node(button,"span","kn-rail");
    rail.style.setProperty("--zero",range?"50%":"0%");
    const label=r.value===null?(r.s.pending?"待到期":"無樣本"):
      range?signed(r.value):accuracy?r.s.hits+" / "+r.s.n:percent(r.value);
    if(r.value!==null){
      const bar=node(rail,"i","");
      const lo=range?x(r.lo):0,hi=range?x(r.hi):x(r.value);
      bar.style.left=lo+"%";bar.style.width=(hi-lo)+"%";
      node(rail,"u","").style.left=x(r.value)+"%";
    }else rail.style.visibility="hidden";
    node(button,"em","",label);
    const desc=r.symbol+" "+label+(range?"，P10 "+signed(r.lo)+"，P90 "+signed(r.hi):
      accuracy&&r.value!==null?"，命中率 "+percent(r.value):"");
    button.title=desc;button.setAttribute("aria-label",desc+"，讀取註解");
    row.addEventListener("pointerenter",()=>inspect(r));
    row.addEventListener("focusin",()=>inspect(r));
    button.onclick=()=>{
      inspect(r);
      if(window.innerWidth<=790 && read.getBoundingClientRect().bottom>innerHeight)read.scrollIntoView({block:"nearest"});
    };
  }
  const caption=node(note,"p","sub");
  if(range)caption.textContent="本組 "+rows.filter(r=>r.value>0).length+" 檔中位數為正，"+
    rows.filter(r=>r.value<0).length+" 檔為負。每檔都以自己的起點收盤為 0%。";
  else if(accuracy)caption.textContent=good.length+" 檔已有到期紀錄。橫條表示命中率，樣本少時比例容易波動。歷史回放不列入統計。";
  else caption.textContent="只要期間內曾達門檻就計一次，即使最後一天已經回升。比例來自模型抽樣。";
  inspect(ref);
}

function render(){
  const market=$("groupMarket").value,h=Number($("groupHorizon").value),metric=$("groupMetric").value;
  const groups=new Map();
  for (const book of loaded){
    if(market!=="all"&&board(book.symbol)!==market) continue;
    const row=point(book,h,metric);
    const key=row.market+"-"+(metric==="accuracy"?row.through:row.asof+"-"+row.day);
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(row);
  }
  $("comparePanels").replaceChildren();
  $("compareLegend").innerHTML=metric==="range"?
    '<i class="kn-key"></i> 淺藍帶為模擬報酬 P10–P90　<i class="kn-dot"></i> 圓點為中位數。分組使用各自的刻度。':
    metric==="accuracy"?"方向依收盤相對起點的漲、跌、平計算。缺報價及未到期都不列入分母。":
    "從 0% 到 100% 比較模擬期間曾跌至少 5% 的路徑比例。";
  if(!groups.size)node($("comparePanels"),"p","sub","此篩選條件尚無可讀取的封存。");
  for (const key of [...groups.keys()].sort())plot(groups.get(key),h,metric);
}

let loading=false;
async function show(){
  if(!details.open || loading || loaded)return;
  loading=true;
  const status=$("compareStatus");
  status.textContent="讀取已封存的個股資料…";
  const books=[],failed=[];
  try {
    const list=await symbols;
    let index=0;
    async function loadNext(){
      while(index<list.length){
        const s=list[index++];
        try{
          const book=await loadBook(s);
          if(!book?.records.length)throw Error("PENDING");
          books.push(book);
        }catch{failed.push(s);}
      }
    }
    await Promise.all(Array.from({length:4},loadNext));
    loaded=books;
    status.textContent="已讀取 "+books.length+" / "+list.length+" 檔。點橫條讀註解，點代號看 K 線。";
    if(failed.length)status.textContent+=" 暫無資料的代號為 "+failed.join("、")+"。";
    render();
  }catch{
    status.textContent="追蹤清單暫時無法讀取，請重試。";
  }finally{
    if(!loaded || failed.length){
      const retry=node(status,"button","","重試");
      retry.onclick=()=>{loaded=null;show();};
    }
    loading=false;
  }
}
details.addEventListener("toggle",show);
for(const id of ["groupMarket","groupHorizon","groupMetric"])$(id).onchange=()=>{if(loaded)render();};
function deepLink(){
  if(location.hash==="#compare"){details.open=true;details.scrollIntoView();}
}
window.addEventListener("hashchange",deepLink);
deepLink();
