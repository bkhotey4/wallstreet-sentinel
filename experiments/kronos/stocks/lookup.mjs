import {symbols,fallback} from "./watch.mjs";
import {loadBook,frozenForecast,replayBook,previous,addReplay,isCurrent} from "./tracking.mjs";
import {present,resetTracking} from "./overlay.mjs";
import {resolveInput,venues,messages,prepare,qualityNote,restoreHK} from "./market.mjs";
const $=selector=>document.querySelector(selector);
const form=$("#lookup"), input=$("#symbol"), result=$("#result"), status=$("#status"), progress=$("progress");
const api=location.hostname.endsWith(".github.io")?"https://wallstreet-sentinel.pages.dev/api/kronos":"/api/kronos";
const price=n=>n==null?"—":n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:n<1?4:2});
const percent=n=>(n>0?"+":"")+(100*n).toFixed(2)+"%";
const pct=n=>(100*n).toFixed(1)+"%";
let worker,request=0,current;

function draw(data) {
  const rows=data.history.concat(data.points);
  const values=rows.flatMap(r=>r.bar||[r.med]).concat(data.points.flatMap(r=>[r.lo,r.hi]));
  const min=Math.min(...values), span=Math.max(Math.max(...values)-min,.01);
  const mobile=$("#chart").clientWidth<620;
  const width=mobile?440:970, height=mobile?290:350, font=mobile?14:15;
  const dx=(width-(mobile?86:110))/24;
  const x=i=>16+(i+.5)*dx, y=p=>height-48-(p-min)*(height-98)/span;
  const line=(a,b,c,d,color,w=1)=>'<line x1="'+a+'" y1="'+b+'" x2="'+c+'" y2="'+d+'" stroke="'+color+'" stroke-width="'+w+'"/>';
  const text=(a,b,s,anchor="middle",fill="#506880")=>'<text x="'+a+'" y="'+b+'" font-size="'+font+'" text-anchor="'+anchor+'" fill="'+fill+'">'+s+'</text>';
  let svg='<svg viewBox="0 0 '+width+' '+height+'" role="group" aria-label="左方實際日 K，右方未來 12 個交易日的模擬值">';
  svg+='<rect fill="#eff6ff" x="'+x(11.5)+'" y="32" width="'+12*dx+'" height="'+(height-64)+'"/>';
  svg+=text(x(5.5),20,"過去 12 日 · 實際")+text(x(17.5),20,"未來 12 日 · 模擬","middle","#14589f");
  for(let i=0;i<5;i++){
    const value=min+i*span/4;
    svg+=line(16,y(value),x(23.5),y(value),"#dbe4ee")+text(width-1,y(value)+5,price(value),"end");
  }
  const band=data.points.map((r,i)=>[x(i+12),y(r.hi)]).concat(data.points.map((r,i)=>[x(i+12),y(r.lo)]).reverse());
  svg+='<polygon points="'+band.join(" ")+'" fill="#c6def9"/>';
  svg+=line(x(11.5),32,x(11.5),height-32,"#176cb6",1.5);
  const details=[];
  for(const [i,r] of rows.entries()){
    const [o,h,l,c]=r.bar||[null,null,null,r.med];
    const desc=r.day+(i<12?" 實際":" 模擬")+"　"+(r.bar?"開 "+price(o)+"　高 "+price(h)+"　低 "+price(l)+"　":"四價不合，只顯示")+"收 "+price(c);
    details.push(desc);
    svg+='<g tabindex="0" role="img" data-i="'+i+'" aria-label="'+desc+'">';
    if (r.bar) {
      const color=c>=o?"#bf3648":"#087b68";
      svg+=line(x(i),y(h),x(i),y(l),color,mobile?1.15:2);
      svg+='<rect x="'+(x(i)-dx*.26)+'" y="'+y(Math.max(o,c))+'" width="'+dx*.52+'" height="'+Math.max(1.8,Math.abs(y(c)-y(o)))+'" fill="'+color+'"/>';
    } else svg+='<circle cx="'+x(i)+'" cy="'+y(c)+'" r="3" fill="#173656"/>';
    svg+='<rect class="hit" x="'+x(i-.5)+'" y="32" width="'+dx+'" height="'+(height-64)+'" fill="transparent"/></g>';
    if ([0,5,11,16,23].includes(i)) svg+=text(x(i),height-9,r.day.slice(5).replace("-","/"));
  }
  $("#chart").innerHTML=svg+"</svg>";
  function inspect(i){
    for(const g of document.querySelectorAll("#chart g[data-i]"))g.classList.toggle("selected",+g.dataset.i===i);
    $("#detail").textContent=details[i];
    const r=rows[i],note=$("#forecastNote");
    if(i<12){
      const [o,h,l,c]=r.bar;
      note.textContent=r.day+" 的實際收盤較開盤 "+percent(c/o-1)+"，當日高低差 "+price(h-l)+"。右側從下一個交易日開始模擬。";
      return;
    }
    note.innerHTML="<strong>第 "+(i-11)+" 日 · "+percent(r.med/data.ref-1)+"</strong><p>以 "+price(data.ref)+
      " 的起點收盤計算。模擬收盤中位數 "+price(r.med)+"，中間 80% 的路徑收在 "+price(r.lo)+" 至 "+price(r.hi)+
      "。</p><p>截至這天，"+Math.round(r.risk*data.paths)+" / "+data.paths+" 條路徑曾較起點收盤跌至少 5%。</p>";
  }
  inspect(16);
  for (const group of document.querySelectorAll("#chart g[data-i]")) {
    const show=()=>inspect(+group.dataset.i);
    for(const event of ["pointerenter","focus","click"]) group.addEventListener(event,show);
  }
}

function render(data) {
  const {symbol,market,asof,ref,points}=data;
  $("#companyHub").href="../../intel/?symbol="+encodeURIComponent(symbol);
  $("#title").textContent=symbol+" · "+venues[market].label;
  $("#basis").textContent=asof+" 收盤 "+price(ref)+" "+venues[market].currency;
  const delta=p=>'<b class="'+(p>=ref?"up":"down")+'">'+percent(p/ref-1)+'</b>';
  $("#horizons").innerHTML=[5,12].map(n=>{
    const r=points[n-1];
    return '<article><h3>第 '+n+' 個交易日 · '+r.day+'</h3><strong>'+price(r.med)+'</strong>'+delta(r.med)+
      '<p>收盤 P10–P90　'+price(r.lo)+' – '+price(r.hi)+'</p><p>期間收盤曾較起點跌至少 5% 的路徑占 '+pct(r.risk)+'</p></article>';
  }).join("");
  $("#result tbody").innerHTML=points.map(r=>'<tr><td>'+r.day+'</td>'+
    [...(r.bar||[null,null,null,r.med]),r.lo,r.hi].map(p=>'<td>'+price(p)+'</td>').join("")+
    '<td>'+delta(r.med)+'</td></tr>').join("");
  current=data;
  result.hidden=false;
  draw(data);
}

function stop(){
  worker?.terminate();
  worker=null;
  progress.hidden=true;
}
function busy(message,n) {
  progress.hidden=false;
  progress.value=n;
  status.textContent=message;
}
function fail(code) {
  stop();
  status.className="bad";
  status.textContent=messages[code] || messages.MODEL;
}
async function lookup(value,update=true) {
  const id=++request;
  if(!progress.hidden) stop();
  current=null;
  resetTracking();
  $("#previewPast").hidden=true;
  $("#pastStatus").textContent="";
  result.hidden=true;
  status.className="";
  let dates,quotes;
  try {
    value=resolveInput(value,$("#venue").value);
    input.value=value;
    const suffix="?symbol="+encodeURIComponent(value);
    if(update) history.replaceState(null,"",suffix);
    busy("核對 "+value+" 的行情與交易日…",5);
    [quotes,dates]=await Promise.all([api+suffix,"./sessions.json"].map(async url=>{
      const r=await fetch(url,{credentials:"omit",signal:AbortSignal.timeout(40000)});
      return r.json();
    }));
    if (id!==request) return;
    if (quotes.error) throw new Error(quotes.error);
    const now=Date.now();
    let book=null, warning="";
    try {book=await loadBook(quotes.symbol);}
    catch {warning="封存檔暫時無法讀取，事前統計暫停顯示。";}
    if (id!==request) return;
    if (book) present(book);
    quotes=restoreHK(quotes,book);
    const data=prepare(quotes,value,dates,now);
    const frozen=frozenForecast(book,data);
    function showTracking(){
      if (location.hash==="#tracking") $("#tracking").scrollIntoView();
    }
    if(frozen) {
      progress.hidden=true;
      render(frozen);
      status.textContent="已載入 "+frozen.symbol+" 的事前封存與實際行情。";
      if(!book.replay){
        let prior=null;
        try{prior=prepare(quotes,value,dates,now,true);}catch{ /* A replay needs 52 valid bars. */ }
        if(prior){
          const button=$("#previewPast"),text=$("#pastStatus");
          button.hidden=false;
          button.onclick=()=>{
            button.hidden=true;
            text.textContent="正在本機計算回放，首次約下載 45 MB…";
            stop();
            worker=new Worker(new URL("./worker.mjs",import.meta.url),{type:"module"});
            function unavailable(){
              if(id!==request)return;
              text.textContent="回放暫時無法計算，保留原有事前預測。";
              button.hidden=false;
            }
            worker.onerror=unavailable;
            worker.onmessage=({data:msg})=>{
              if(id!==request)return;
              if(msg.error)return unavailable();
              if(!msg.result){text.textContent=msg.message;return;}
              try{
                present(addReplay(book,msg.result,data),"","replay");
                text.textContent="回放只供查看，不列入事前命中率。";
              }catch{unavailable();}
            };
            worker.postMessage(prior);
          };
        }
      }
      showTracking();
      return;
    }
    let past=null;
    if(!book) {
      try {past=prepare(quotes,value,dates,now,true);} catch { /* A replay requires twelve more candles. */ }
    }
    worker??=new Worker(new URL("./worker.mjs",import.meta.url),{type:"module"});
    let replaying=false;
    worker.onerror=()=>fail("MODEL");
    worker.onmessage=({data:message})=>{
      if (id!==request) return;
      if(message.error) fail(message.error);
      else if(message.result) {
        if(replaying) present(replayBook(message.result,data),warning);
        else {
          render(message.result);
          if(past) {
            replaying=true;
            worker.postMessage(past);
            busy("正在另算前 12 日的歷史回放…",25);
            return;
          }
        }
        progress.hidden=true;
        status.textContent="已完成 "+data.symbol+" 的 64 條模擬路徑。"+
          (!book && !past ? (warning || "尚無事前封存。回放須有連續 52 個交易日。"):"");
        showTracking();
      } else busy(replaying?"正在另算前 12 日的歷史回放…":message.message,message.progress);
    };
    worker.postMessage(data);
  } catch(e) {
    if (id!==request) return;
    if (!["SYMBOL","MARKET"].includes(e.message)) {
      const old=await previous(value).catch(()=>null);
      if(id!==request) return;
      if(old) {
        progress.hidden=true;
        render(old.result);
        present(old.book);
        const currentArchive=isCurrent(old.result,dates);
        status.className=currentArchive?"":"bad";
        status.textContent=currentArchive?"已載入 "+old.result.symbol+" 的 "+old.result.asof+" 事前封存。本次行情不完整，依封存顯示。":
          "最新行情未通過檢查，目前僅顯示 "+old.result.asof+" 的封存預測。";
        if(location.hash==="#tracking") $("#tracking").scrollIntoView();
        return;
      }
    }
    fail(e.message in messages ? e.message : "FEED");
    status.textContent+=qualityNote(quotes,dates,e.message);
  }
}

form.addEventListener("submit",e=>{e.preventDefault();lookup(input.value);});
for(const b of document.querySelectorAll(".examples button")) b.onclick=()=>{$("#venue").value="";lookup(b.textContent);};
window.addEventListener("resize",()=>{if(current) draw(current);});
const params=new URLSearchParams(location.search),symbol=params.get("symbol");
if(Object.hasOwn(venues,params.get("market")))$("#venue").value=params.get("market");
if (symbol!=null) lookup(symbol,false);

symbols.then(list=>{
  const field=$("#watchSearch"),box=$("#watchlist");
  let count=60;
  function show(){
    box.replaceChildren();
    const visible=list.filter(s=>s.includes(field.value.trim().toUpperCase()));
    $("#watchCount").textContent=(fallback?"備援清單 · ":"已封存 · ")+visible.length+" / "+list.length+" 檔";
    for(const s of visible.slice(0,count)){
      const a=document.createElement("a");
      a.textContent=s;
      a.href="?symbol="+encodeURIComponent(s)+"#tracking";
      box.append(a);
    }
    if(count<visible.length){
      const next=document.createElement("button");
      next.textContent="再顯示 60 檔";next.className="kn-more";
      next.onclick=()=>{count+=60;show();};box.append(next);
    }
  }
  field.oninput=()=>{count=60;show();};
  show();
}).catch(()=>$("#watchlist").textContent="清單暫時無法讀取，仍可使用代號查詢。");
