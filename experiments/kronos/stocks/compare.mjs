import {fetchScreen,decode,overview,coverage} from "./screen.mjs";
// Load only public, precomputed summaries when comparison is requested. Never run a model here.
import {compare,loadBook} from "./tracking.mjs";
import {board,venues,markets} from "./market.mjs";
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

function point(book,h){
  const f=book.records.at(-1), p=f.points[h-1];
  const info={symbol:book.symbol,day:p.day,asof:f.asof,through:book.through,market:board(book.symbol)};
  return {...info,value:p.med/f.ref-1,lo:p.lo/f.ref-1,hi:p.hi/f.ref-1};
}

function plot(group,h,metric,offset=0,existing=null){
  const range=metric==="range",accuracy=["accuracy","coverage","error"].includes(metric);
  const order=$("order").value;
  const all=group.slice().sort((a,b)=>Number(a.value===null)-Number(b.value===null)||
    (order==="symbol"?0:(order==="asc"?1:-1)*(a.value-b.value))||a.symbol.localeCompare(b.symbol));
  const rows=all.slice(offset,offset+25);
  const good=all.filter(r=>r.value!==null);
  const ref=rows[0];
  const market=venues[ref.market].label;
  const panel=existing||node($("comparePanels"),"div","kn-panel");
  panel.replaceChildren();
  node(panel,"h3","",market+" · "+(accuracy?"核對至 "+ref.through:"起點 "+ref.asof+" → "+ref.day)+" · "+all.length+" 檔");
  if(all.length>25){
    const pager=node(panel,"div","kn-pager");
    const prev=node(pager,"button","","上一頁");
    node(pager,"span","",(offset+1)+"–"+(offset+rows.length)+" / "+all.length);
    const next=node(pager,"button","","下一頁");
    prev.disabled=offset===0;next.disabled=offset+25>=all.length;
    const change=step=>{plot(group,h,metric,offset+step,panel);panel.scrollIntoView({block:"start"});};
    prev.onclick=()=>change(-25);next.onclick=()=>change(25);
  }
  const grid=node(panel,"div","kn-split"),chart=node(grid,"div","kn-ranges"),note=node(grid,"aside","kn-note");
  // Use the same axis across the entire group. Ranges can cross the zero line.
  const domain=range? Math.max(.01,...all.flatMap(r=>[Math.abs(r.lo),Math.abs(r.hi)])):metric==="error"?Math.max(.01,...good.map(r=>r.value)):1;
  const max=range?Math.ceil(domain*100)/100:1;
  const scale=node(chart,"div","kn-line kn-scale");
  node(scale,"span","","點代號查詢");
  const axis=node(scale,"span","");
  for (const t of (range?["−"+percent(max),"0","+"+percent(max)]:["0",percent(max/2),percent(max)]))node(axis,"span","",t);
  node(scale,"span","",range?"中位數":metric==="accuracy"?"命中 / 樣本":metric==="coverage"?"涵蓋率":metric==="error"?"誤差率":"路徑比例");
  const x=v=>range?50+50*v/max:v/max*100;
  const read=node(note,"div","kn-value");
  const buttons=new Map();
  function inspect(r){
    for(const [item,button] of buttons)button.setAttribute("aria-pressed",String(item===r));
    read.replaceChildren();
    node(read,"b","",r.symbol+(r.name?" "+r.name:"")+" · 第 "+h+" 日");
    if(range){
      node(read,"strong","",signed(r.value));
      node(read,"p","","收盤報酬 P10 至 P90 為 "+signed(r.lo)+" 至 "+signed(r.hi)+"。");
      node(read,"p","",r.lo<=0&&r.hi>=0?"區間跨過或碰到 0，模擬結果涵蓋起點收盤價。":
        "這段模擬區間全部"+(r.lo>0?"高於":"低於")+"起點收盤價。");
    }else if(accuracy){
      const s=r.s;
      node(read,"strong","",s.n?percent(r.value):s.pending?"待到期":"無樣本");
      node(read,"p","",(metric==="coverage"?"區間內 "+s.covered:metric==="error"?"方向命中 "+s.hits:"已命中 "+s.hits)+" 筆，共核對 "+s.n+" 筆。待到期 "+s.pending+" 筆，缺報價 "+s.missing+" 筆。");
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
      range?signed(r.value):metric==="accuracy"?r.s.hits+" / "+r.s.n:percent(r.value);
    if(r.value!==null){
      const bar=node(rail,"i","");
      const lo=range?x(r.lo):0,hi=range?x(r.hi):x(r.value);
      bar.style.left=lo+"%";bar.style.width=(hi-lo)+"%";
      node(rail,"u","").style.left=x(r.value)+"%";
    }else rail.style.visibility="hidden";
    node(button,"em","",label);
    const desc=r.symbol+" "+label+(range?"，P10 "+signed(r.lo)+"，P90 "+signed(r.hi):
      metric==="accuracy"&&r.value!==null?"，命中率 "+percent(r.value):"");
    button.title=desc;button.setAttribute("aria-label",desc+"，讀取註解");
    // Scrolling the annotation into view can move another row under a stationary pointer.
    row.addEventListener("pointerenter",e=>{
      if(e.pointerType==="mouse"&&window.innerWidth>790)inspect(r);
    });
    row.addEventListener("focusin",()=>inspect(r));
    button.onclick=()=>{
      inspect(r);
      if(window.innerWidth<=790 && read.getBoundingClientRect().bottom>innerHeight)read.scrollIntoView({block:"nearest"});
    };
  }
  const caption=node(note,"p","sub");
  if(range)caption.textContent="本組 "+all.filter(r=>r.value>0).length+" 檔中位數為正，"+
    all.filter(r=>r.value<0).length+" 檔為負。每檔都以自己的起點收盤為 0%。";
  else if(accuracy)caption.textContent=good.length+" 檔已有到期紀錄。樣本少時結果容易波動。歷史回放不列入統計。";
  else caption.textContent="只要期間內曾達門檻就計一次，即使最後一天已經回升。比例來自模型抽樣。";
  inspect(ref);
}

let screens=[];
function render(){
  const market=$("groupMarket").value,h=Number($("groupHorizon").value),metric=$("groupMetric").value;
  const query=$("squery").value.trim().toUpperCase(),sector=$("sector").value;
  const minimum=Math.max(0,Number($("minSamples").value)||0);
  const groups=new Map(),aggregate=new Map();
  const take=r=>{
    if(market!=="all"&&r.market!==market||sector&&r.ind!==sector||r.s.n<minimum||
        !(r.symbol+" "+(r.name||"")).toUpperCase().includes(query))return;
    const key=r.market+"-"+r.asof+"-"+r.day;
    if(!aggregate.has(key))aggregate.set(key,[]);
    aggregate.get(key).push(r);
    const score=["accuracy","error","coverage"].includes(metric);
    const value=score?(!r.s.n?null:metric==="accuracy"?r.s.hits/r.s.n:metric==="error"?r.s.mape:r.s.covered/r.s.n):
      metric==="risk"?r.risk:r.value;
    const id=score?r.market+"-"+r.through:key;
    if(!groups.has(id))groups.set(id,[]);
    groups.get(id).push({...r,value});
  };
  for(const x of loaded){
    if(x.records){
      const r=point(x,h);
      const score=compare(x).scores.find(a=>a.h===h);
      take({...r,name:"",ind:"未分類",risk:x.records.at(-1).points[h-1].risk,
        s:{...score,upN:0,upTotal:0,downN:0,downTotal:0}});
    }else if(!x.status)take(decode(x,h));
  }
  coverage($("coverageStatus"),screens,(mk,days)=>{
    $("groupMarket").value=mk;$("groupHorizon").value=String(days);
    $("groupMetric").value="accuracy";$("order").value="desc";
    render();$("comparePanels").scrollIntoView({block:"start"});
  },{market,query,sector});
  overview($("summaries"),aggregate,h,name=>{$("sector").value=name;render();});
  $("comparePanels").replaceChildren();
  $("compareLegend").innerHTML=metric==="range"?
    '<i class="kn-key"></i> 淺藍帶為模擬報酬 P10–P90　<i class="kn-dot"></i> 圓點為中位數。分組使用各自的刻度。':
    metric==="risk"?"從 0% 到 100% 比較模擬期間曾跌至少 5% 的路徑比例。":
    metric==="error"?"收盤平均絕對誤差率越低，預測越接近實際。缺價與未到期不列入。":
    metric==="coverage"?"涵蓋率為實際收盤落在 P10 到 P90 之間的比例。":"方向依收盤相對起點的漲、跌、平計算。缺報價及未到期都不列入分母。";
  if(!groups.size)node($("comparePanels"),"p","sub","此篩選條件尚無可排名的封存。未完成的個股可在上方查看原因。");
  for(const key of [...groups.keys()].sort())plot(groups.get(key),h,metric);
}

let loading=false;
async function show(){
  if(!details.open || loading || loaded)return;
  loading=true;
  const status=$("compareStatus");
  status.textContent="讀取已封存的個股資料…";
  const books=[],failed=[];
  try {
    const states=await Promise.allSettled(markets.map(fetchScreen));
    screens=states.filter(x=>x.status==="fulfilled").map(x=>x.value);
    const list=await symbols.catch(()=>[]);
    const missing=markets.filter(m=>!screens.some(b=>b.market===m));
    const legacy=list.filter(s=>missing.includes(board(s)));
    // Do not fan out thousands of history requests during a summary outage.
    const queue=legacy.length>50?[]:legacy;
    let index=0;
    async function loadNext(){
      while(index<queue.length){
        const s=queue[index++];
        try{
          const book=await loadBook(s);
          if(!book?.records.length)throw Error("PENDING");
          books.push(book);
        }catch{failed.push(s);}
      }
    }
    await Promise.all(Array.from({length:4},loadNext));
    if(!screens.length&&!books.length)throw Error("SUMMARY");
    loaded=[...screens.flatMap(x=>x.items),...books];
    const options=[...new Set(loaded.map(x=>x.ind||"未分類"))].sort((a,b)=>a.localeCompare(b,"zh-TW"));
    const old=$("sector").value;
    $("sector").replaceChildren(new Option("全部產業",""),...options.map(x=>new Option(x,x)));
    if(options.includes(old))$("sector").value=old;
    const total=screens.reduce((n,b)=>n+b.items.length,0)+legacy.length;
    const count=loaded.filter(r=>!r.status).length;
    status.textContent="已讀取 "+count+" / "+total+" 檔。下方顯示市場、產業與搜尋範圍內的封存比例。至少核對筆數只篩選排行及圖表，點代號看 K 線。";
    if(missing.length)status.textContent+=" "+missing.map(m=>venues[m].label).join("、")+"摘要暫無資料。"+(books.length?"另顯示可讀取的歷史封存。":"");
    if(failed.length)status.textContent+=" 暫無資料的代號為 "+failed.join("、")+"。";
    render();
  }catch{
    loaded=null;status.textContent="追蹤清單暫時無法讀取，請重試。";
  }finally{
    if(!loaded || failed.length||screens.length<markets.length){
      const retry=node(status,"button","","重試");
      retry.onclick=()=>{loaded=null;show();};
    }
    loading=false;
  }
}
details.addEventListener("toggle",show);
for(const id of ["groupMarket","groupHorizon","groupMetric","sector","order","minSamples","squery"]){
  $(id).addEventListener(["squery","minSamples"].includes(id)?"input":"change",()=>{
    if(id==="groupMetric"&&$("order").value!=="symbol")$("order").value=$("groupMetric").value==="error"?"asc":"desc";
    if(loaded)render();
  });
}
function deepLink(){
  if(location.hash==="#compare"){details.open=true;details.scrollIntoView();}
}
window.addEventListener("hashchange",deepLink);
deepLink();
