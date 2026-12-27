import {candidates,messages,prepare} from "./market.mjs";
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
  $("#detail").textContent=details[11];
  for (const group of document.querySelectorAll("#chart g[data-i]")) {
    const show=()=>$("#detail").textContent=details[+group.dataset.i];
    for(const event of ["pointerenter","focus","click"]) group.addEventListener(event,show);
  }
}

function render(data) {
  const {symbol,market,asof,ref,points}=data;
  $("#title").textContent=symbol+" · "+(market==="tw"?"台股":"美股");
  $("#basis").textContent=asof+" 收盤 "+price(ref)+" "+(market==="tw"?"TWD":"USD");
  const delta=p=>'<b class="'+(p>=ref?"up":"down")+'">'+percent(p/ref-1)+'</b>';
  $("#horizons").innerHTML=[5,12].map(n=>{
    const r=points[n-1];
    return '<article><h3>第 '+n+' 個交易日 · '+r.day+'</h3><strong>'+price(r.med)+'</strong>'+delta(r.med)+
      '<p>收盤 P10–P90　'+price(r.lo)+' – '+price(r.hi)+'</p><p>期間收盤曾較起點跌至少 5% 的路徑占 '+pct(r.risk)+'</p></article>';
  }).join("");
  $("tbody").innerHTML=points.map(r=>'<tr><td>'+r.day+'</td>'+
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
  result.hidden=true;
  status.className="";
  try {
    candidates(value);
    value=value.normalize("NFKC").trim().toUpperCase();
    input.value=value;
    const suffix="?symbol="+encodeURIComponent(value);
    if(update) history.replaceState(null,"",suffix);
    busy("核對 "+value+" 的行情與交易日…",5);
    const [quotes,dates]=await Promise.all([api+suffix,"./sessions.json"].map(async url=>{
      const r=await fetch(url,{credentials:"omit",signal:AbortSignal.timeout(40000)});
      return r.json();
    }));
    if (id!==request) return;
    if (quotes.error) throw new Error(quotes.error);
    const data=prepare(quotes,value,dates);
    worker??=new Worker(new URL("./worker.mjs",import.meta.url),{type:"module"});
    worker.onerror=()=>fail("MODEL");
    worker.onmessage=({data})=>{
      if (id!==request) return;
      if(data.error) fail(data.error);
      else if(data.result) {
        progress.hidden=true;
        status.textContent="已完成 "+data.result.symbol+" 的 64 條模擬路徑。";
        render(data.result);
      } else busy(data.message,data.progress);
    };
    worker.postMessage(data);
  } catch(e) {
    if(id===request) fail(e.message in messages ? e.message : "FEED");
  }
}

form.addEventListener("submit",e=>{e.preventDefault();lookup(input.value);});
for(const b of document.querySelectorAll(".examples button")) b.onclick=()=>lookup(b.textContent);
window.addEventListener("resize",()=>{if(current) draw(current);});
const symbol=new URLSearchParams(location.search).get("symbol");
if (symbol!=null) lookup(symbol,false);
