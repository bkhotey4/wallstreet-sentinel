// Public supplements are deliberately separate from the adjusted-price series.
function el(tag,text="",cls=""){
  const out=document.createElement(tag);
  out.textContent=text;
  if(cls)out.className=cls;
  return out;
}
const n=(value,digits=1)=>Number.isFinite(value)?value.toLocaleString("en-US",{maximumFractionDigits:digits}):"—";
const growth=v=>Number.isFinite(v)?(v>0?"+":"")+n(v,2)+"%":"—";
const provider=code=>code==="T"?"騰訊財經":"Yahoo Finance";
const names=["期間","營業收入","營業利益","淨利","自由現金流","毛利"];
const changes=["","revenue","operating","net","cash"];

export function financePanel(host,r,sym,stats,period="",metric=1){
  const data=r.jpFinance;
  if(!data){
    host.append(el("p","這檔暫無可核對的財報。可先看下方公司決算公告。","note"));
    return;
  }
  const currency=data.currency||"JPY";
  const unit=currency==="JPY"?"億日圓":"百萬 "+currency;
  const amount=v=>Number.isFinite(v)?n(currency==="JPY"?v/100:v,2):"—";
  if(!period)period=data.q?.length?"q":"fy";
  const rows=data[period],latest=rows.at(-1),delta=data[period+"YoY"]||{};
  if(rows.every(row=>!Number.isFinite(row[metric])))metric=[1,2,3,4,5].find(i=>rows.some(row=>Number.isFinite(row[i])))||1;
  let box=host.querySelector(".jp-fin");
  if(!box){box=el("div","","jp-fin");host.prepend(box);}
  box.replaceChildren();
  const mode=el("div","","quick");
  for(const [key,label] of [["q","單季"],["fy","年度"]]){
    const b=el("button",label);
    b.disabled=!data[key]?.length;
    b.setAttribute("aria-pressed",String(key===period));
    b.onclick=()=>financePanel(host,r,sym,stats,key,metric);
    mode.append(b);
  }
  const pick=el("select");
  pick.setAttribute("aria-label","日股財報圖表指標");
  for(let i=1;i<names.length;i++){
    const option=el("option",names[i]);option.value=i;
    option.disabled=rows.every(row=>!Number.isFinite(row[i]));
    pick.append(option);
  }
  pick.value=metric;
  pick.onchange=()=>financePanel(host,r,sym,stats,period,Number(pick.value));
  mode.append(pick);
  box.append(mode,el("small","截至 "+latest[0]+" · "+(period==="q"?"單季 3 個月":"全年 12 個月")+" · "+unit));
  const values=rows.map(v=>v[metric]).filter(Number.isFinite);
  const min=Math.min(0,...values),max=Math.max(0,...values),span=max-min||1;
  const zero=-100*min/span;
  const chart=el("div","","jp-chart");
  for(const row of rows){
    const v=row[metric],line=el("div","","jp-line"),axis=el("div","","jp-axis");
    const base=el("i","","jp-origin");base.style.left=zero+"%";axis.append(base);
    if(Number.isFinite(v)){
      const bar=el("i");
      bar.style.width=Math.abs(v)*100/span+"%";bar.style.left=zero+Math.min(0,v)*100/span+"%";
      bar.style.background=v<0?"#b45226":"var(--teal)";axis.append(bar);
    }
    line.append(el("span",row[0].slice(0,7)),axis,el("b",amount(v)));chart.append(line);
  }
  box.append(chart);
  const table=el("div");
  for(let i=1;i<=5;i++){
    const row=el("div","","jp-number");
    const v=delta[changes[i]];
    row.append(el("span",names[i]),el("b",amount(latest[i])),el("span",i===5?"":growth(v),v>0?"up":v<0?"down":""));
    table.append(row);
  }
  box.append(table,el("p","右欄為年增率。"+(delta.prior?"對照 "+delta.prior+"。":"缺少去年同期。")+"缺值或去年基期非正數時不計年增。","note"));
  const detail=el("details");
  detail.append(el("summary","逐期原始數字 · 百萬"+(currency==="JPY"?"日圓":" "+currency)));
  for(const row of rows.slice().reverse()){
    detail.append(el("b",row[0]),el("p",names.slice(1).map((label,i)=>label+" "+n(row[i+1],4)).join(" ／ "),"note"));
  }
  box.append(detail);
  const link=el("a","Yahoo Finance 財報 ↗");
  link.href="https://finance.yahoo.com/quote/"+encodeURIComponent(sym)+"/financials/";
  link.target="_blank";link.rel="noopener noreferrer";
  const note=el("p","","note");
  note.append(link,document.createTextNode(" · 取數日 "+(data.updated||"待查")+"。決算公告與數字可能不同步。"));
  box.append(note);
  if(stats?.financials)box.append(el("small","日股已收錄 "+n(stats.financials)+" 檔 · 季報 "+n(stats.quarterly)+" ／ 年報 "+n(stats.annual)));
}

export function rawText(r,d){
  const v=r?.rawHK?.[d];
  if(!v)return "";
  const ref=r?.basisCheck?.[d];
  if(ref)return "價格基準待查 · "+provider(v[2])+" 收盤 "+n(v[0],4)+" ／ "+ref[0]+" 騰訊前收 "+n(ref[1],4)+" HKD";
  return "補查原價 "+n(v[0],4)+" HKD · "+(v[1]?n(v[1])+" 股":"來源零量，成交待查")+" · "+provider(v[2]);
}

export function hkPanel(host,r,dates){
  host.replaceChildren();
  host.hidden=true;
  if(!r.haltSeen&&!r.rawHK)return;
  host.hidden=false;
  if(r.haltSeen)host.append(el("b",r.haltSeen+" 騰訊財經顯示停牌。該標記僅代表觀察時點。","warning"));
  const latest=dates.at(-1);
  if(r.rawHK?.[latest])host.append(el("b",latest+"　"+rawText(r,latest)));
  if(!r.rawHK)return;
  const details=el("details");
  details.append(el("summary","港股補查明細 · "+n(Object.keys(r.rawHK).length)+" 日"));
  for(const d of dates.slice().reverse()){
    if(r.rawHK[d])details.append(el("p",d+"　"+rawText(r,d),"note"));
  }
  host.append(details,el("small","補查價為未調整收盤，保留原報價及技術指標。零量欄位無法確認實際成交。"));
}

export function recovery(host,data,i,select){
  host.replaceChildren();
  const r=data.stats?.recovery?.[i];
  if(!r?.missing)return;
  host.append(el("b",r.day+(r.baseline?" · 原始快照缺價 ":" · 主要來源缺價 ")+n(r.missing)+" 檔"));
  const track=el("div","","recovery-track"),labels=el("div","","quick");
  for(const [key,count,label,color] of [["recovered",r.traded,"補得價量","#08796e"],["reported",r.zero,"補得報價，量待查","#b67618"],["basis",r.basis||0,"價格基準待查","#795793"],["unresolved",r.unresolved,"仍缺價","#99423a"]]){
    const seg=el("i");seg.style.width=count/r.missing*100+"%";seg.style.background=color;track.append(seg);
    const b=el("button",label+" "+n(count));
    b.style.borderLeft="5px solid "+color;
    b.disabled=!count;b.onclick=()=>select(key);labels.append(b);
  }
  host.append(track,labels);
  if(r.basis)host.append(el("p","價格基準待查表示同日收盤與下一交易日前收不同，需查合併、除權或交易櫃檯。暫不列入補齊。","note"));
  if(r.haltSeen)host.append(el("small","仍缺價中有 "+n(r.haltSeen)+" 檔近期顯示停牌，個股頁可查觀察日期。"));
}
