import {compare} from "./tracking.mjs";
const $=id=>document.getElementById(id);
const pct=n=>n==null?"—":(100*n).toFixed(1)+"%";
const hit=(n,d)=>d?pct(n/d)+" ("+n+"/"+d+")":"—";
const num=n=>n==null?"—":n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:n<1?4:2});
const four=bar=>bar.map((v,i)=>["開","高","低","收"][i]+" "+num(v)).join("　");
const state=r=>r.state==="pending"?"待收盤":"缺報價";
const mark=q=>q===null?"—":q?"✓":"×";
let showing;

function showDay(i) {
  const p=showing.f.points[i],r=showing.rows[i];
  for(const g of $("overlay").querySelectorAll("g[data-i]"))g.classList.toggle("selected",+g.dataset.i===i);
  const note=$("compareNote");
  if(r.actual) {
    const diff=p.med-r.actual[3], description=diff===0?"相同":(diff>0?"高估 ":"低估 ")+num(Math.abs(diff));
    note.innerHTML="<strong>"+p.day+" · "+description+"</strong><p>預測收盤 "+num(p.med)+"，實際 "+num(r.actual[3])+
      "。實際收盤"+(r.covered?"落在":"超出")+" P10–P90 區間 "+num(p.lo)+" 至 "+num(p.hi)+"。</p><p>"+
      (showing.replay?"這是歷史回放，未列入事前成績。":"與起點收盤 "+num(showing.f.ref)+" 相比，漲跌方向"+(r.direction?"命中。":"未命中。"))+"</p>";
  }else note.textContent=p.day+" "+state(r)+"，這一筆尚未納入方向、誤差或區間統計。";
  $("comparison").innerHTML='<strong>'+p.day+'</strong>　'+
    (r.actual?"收盤誤差 "+pct(r.error)+"　方向 "+mark(r.direction):state(r))+
    '<br><b style="color:#2355c1">預測</b>'+(p.bar?four(p.bar):"收 "+num(p.med))+
    '<br><b>實際</b>'+(r.actual?four(r.actual):state(r));
}

function draw() {
  const {f,rows}=showing;
  const numbers=f.points.flatMap((p,i)=>[p.lo,p.hi,...(p.bar||[p.med]),...(rows[i].actual||[])]);
  const low=Math.min(...numbers),span=Math.max(Math.max(...numbers)-low,.01);
  const mobile=$("overlay").clientWidth<620;
  const w=mobile?430:952,h=mobile?284:316,dx=(w-(mobile?92:102))/12;
  const x=i=>14+(i+.5)*dx, y=v=>h-52-(v-low)*(h-78)/span;
  let svg='<svg role="group" aria-label="同日預測及實際日 K" viewBox="0 0 '+w+' '+h+'">';
  const line=(x1,y1,x2,y2,c,width=1)=>'<line x1="'+x1+'" x2="'+x2+'" y1="'+y1+'" y2="'+y2+'" stroke="'+c+'" stroke-width="'+width+'"/>';
  const text=(a,b,t,anchor="middle")=>'<text x="'+a+'" y="'+b+'" font-size="'+(mobile?13:14)+'" text-anchor="'+anchor+'" fill="#465f79">'+t+'</text>';
  for(let i=0;i<=4;i++){
    const price=low+span*i/4;
    svg+=line(14,y(price),x(11.5),y(price),"#d5e1ed")+text(w-1,y(price)+5,num(price),"end");
  }
  const band=f.points.map((p,i)=>[x(i),y(p.hi)]).concat(f.points.map((p,i)=>[x(i),y(p.lo)]).reverse());
  svg+='<polygon class="predicted" fill="#c6def980" points="'+band.join(" ")+'"/>';
  function candle(i,bar,predicted) {
    const [o,hi,lo,c]=bar;
    const stroke=predicted?"#2355c1":c===o?"#48596b":c>o?"#bd354a":"#067762";
    const width=dx*(predicted ? .57 : .28);
    const body=Math.abs(y(o)-y(c)), height=Math.max(2,body);
    return '<g class="'+(predicted?"predicted":"observed")+'">'+
      line(x(i),y(hi),x(i),y(lo),stroke,predicted?3:1.5)+
      '<rect x="'+(x(i)-width/2)+'" y="'+(y(Math.max(o,c))-(height-body)/2)+'" width="'+width+'" height="'+height+
      '" stroke="'+stroke+'" stroke-width="'+(predicted?1.8:1)+'" fill="'+(predicted?"#edf5ff":stroke)+'"/></g>';
  }
  f.points.forEach((p,i)=>{
    const r=rows[i];
    svg+='<g data-i="'+i+'" tabindex="0" role="img" aria-label="'+p.day+' 預測收盤 '+num(p.med)+' 實際 '+(r.actual?num(r.actual[3]):state(r))+'">';
    svg+=p.bar?candle(i,p.bar,true):'<circle class="predicted" cx="'+x(i)+'" cy="'+y(p.med)+'" r="3" fill="#2355c1"/>';
    if(r.actual) svg+=candle(i,r.actual,false);
    svg+='<rect class="hit" x="'+x(i-.5)+'" y="6" width="'+dx+'" height="'+(h-40)+'" fill="transparent"/></g>';
    if(!mobile || [0,2,4,6,8,11].includes(i)) svg+=text(x(i),h-15,p.day.slice(5).replace("-","/"));
  });
  $("overlay").innerHTML=svg+"</svg>";
  for(const group of $("overlay").querySelectorAll("[data-i]")){
    const show=()=>showDay(+group.dataset.i);
    for (const e of ["pointerenter","focus","click"]) group.addEventListener(e,show);
  }
}

function display(book,selected) {
  const {f,replay,rows,summary:s}=showing=compare(book,selected);
  $("comparebody").hidden=!f;
  if(!f) return;
  $("origin").value=replay?"replay":f.asof;
  $("kind").textContent=replay?"歷史回放 · 不列入事前命中率":"事前封存 · "+f.createdAt.slice(0,16).replace("T"," ")+" UTC";
  $("kind").className=replay?"":"live";
  $("overlayStats").textContent=(replay?"本次回放":"本次封存")+" ｜ 已核對 "+s.n+"/12　方向 "+hit(s.hits,s.n)+
    "　K 棒顏色 "+hit(s.colors,s.colorN)+"　收盤誤差 "+pct(s.mape)+"　區間涵蓋 "+hit(s.covered,s.n);
  $("auditRows").innerHTML=rows.map((r,i)=>"<tr><td>"+r.day+"</td><td>"+num(f.points[i].med)+"</td>"+
    (r.actual?[num(r.actual[3]),pct(r.error),mark(r.direction),mark(r.color),mark(r.covered)].map(v=>"<td>"+v+"</td>").join(""):
      '<td colspan="5">'+state(r)+"</td>")+"</tr>").join("");
  draw();
  showDay(Math.max(0,rows.findLastIndex(r=>r.actual)));
}

export function resetTracking() {
  showing=null;
  $("tracking").hidden=$("jump").hidden=true;
  $("layers").value=$("overlay").className="";
}
export function present(book,warning="",selected="") {
  const {scores,through,count}=compare(book);
  $("tracking").hidden=$("jump").hidden=false;
  $("trackTitle").textContent=book.symbol+" · 事前預測命中率";
  $("trackInfo").textContent=warning || (count?"截至 "+through+"，每日封存 "+count+" 個預測起點。"+(scores[0].n?"":"尚無到期樣本。"):
    "此代號尚無事前封存，以下僅供回放核對。");
  $("scorecards").innerHTML=scores.map(s=>'<article><b>第 '+s.h+' 日方向</b><strong>'+
    (s.n?pct(s.hits/s.n):"—")+'</strong><p>'+(s.n?'命中 '+s.hits+' / '+s.n:'尚無樣本')+
    '</p><div class="trackbar"><div style="width:'+(s.n?pct(s.hits/s.n):"0%")+
    '"></div></div><p>收盤誤差 '+pct(s.mape)+'</p><p>區間涵蓋 '+(s.n?pct(s.covered/s.n):"—")+
    '</p><p>待到期 '+s.pending+' · 缺 '+s.missing+'</p></article>').join("");
  const options=book.records.slice().reverse().map(f=>new Option(f.asof+" · 事前封存",f.asof));
  if(book.replay) options.push(new Option(book.replay.asof+" · 歷史回放","replay"));
  $("origin").replaceChildren(...options);
  $("origin").onchange=()=>display(book,$("origin").value);
  $("layers").onchange=()=>$("overlay").className=$("layers").value;
  display(book,selected);
}
window.addEventListener("resize",()=>{if(showing?.f) draw();});
