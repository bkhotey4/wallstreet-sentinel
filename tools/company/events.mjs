// All figures and comparison dates come from the same public record used by Discord.
const el=(tag,text="",cls="")=>{
  const n=document.createElement(tag);
  n.textContent=text;if(cls)n.className=cls;
  return n;
};
const num=v=>Number.isFinite(v)?v.toLocaleString("en-US",{maximumFractionDigits:4}):"—";
const change=(v,suffix="%")=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(2)+suffix:"—";
const topics=["股份回購","籌資與轉售","財報與展望","股東表決","持股異動","股本調整","借貸與保證","投資與認購","其他公告"];
const periods=[1,5,20];
export const tracked=e=>!!e.topic&&e.topic!=="其他公告";
export const review=e=>!!(e.disputed||e.changes?.length||e.priorId||e.updates?.length||e.versions?.length||e.reports?.length||e.kind==="新聞"&&e.sources.length>1);
export const measured=e=>e.impact?.post.some(line=>Number.isFinite(line[1]));
export const eventPath=e=>"?symbol="+encodeURIComponent(e.s)+"&event="+encodeURIComponent(e.id)+"#events";

export function activity(host,items,data,one,filter,choose){
  host.replaceChildren();
  if(!data.stats?.study){host.hidden=true;return;}
  host.hidden=false;
  const docs=items.filter(e=>e.topic);
  const counts=topics.map(topic=>docs.filter(e=>e.topic===topic).length);
  const top=Math.max(...counts,1);
  const head=el("div","","spread");
  head.append(el("h3",one?"公司行動與公告":"全市場公司行動與公告"),el("small",num(docs.length)+" 份文件 · "+num(new Set(docs.map(e=>e.s)).size)+" 家公司"));
  host.append(head);
  const groups=el("div","","event-groups");
  for(const [i,topic] of topics.entries()){
    if(!counts[i])continue;
    const key="topic"+i;
    const button=el("button","","topic-row");
    button.setAttribute("aria-pressed",String(filter===key));
    button.onclick=()=>choose(filter===key?"docs":key);
    const track=el("span","","count-track");
    const bar=el("i");bar.style.width=(counts[i]*100/top)+"%";track.append(bar);
    button.append(el("span",topic),track,el("b",num(counts[i])));
    groups.append(button);
  }
  host.append(groups);
  const shortcuts=el("div","","quick");
  for(const [id,label,n] of [["actions","公司行動",docs.filter(tracked).length],["links","版本與轉述",items.filter(review).length],["impact","已可比較",docs.filter(measured).length]]){
    const b=el("button",label+" "+num(n));
    b.setAttribute("aria-pressed",String(id===filter));
    b.onclick=()=>choose(id);shortcuts.append(b);
  }
  if(one){
    const all=el("button","查看全市場行動");all.onclick=()=>choose("actions","market");shortcuts.append(all);
  }
  host.append(shortcuts,el("small",docs.length?"點選長條篩選主題。每份文件按標題分入一個主題，同一計畫可有多次公告。提案、決議或說明書本身無法確認實際發行股數。":"這家公司尚無收錄公告，可切換至全市場查看。"));
}

export function topicMatch(mode,e){
  if(mode==="actions")return tracked(e);
  if(mode==="links")return review(e);
  if(mode==="impact")return measured(e);
  if(/^topic[0-8]$/.test(mode))return e.topic===topics[Number(mode.at(-1))];
  return false;
}

function reactions(e,industry){
  const x=e.impact;
  const box=el("details","","reaction");
  const first=x.post[0],ok=Number.isFinite(first[1]);
  const label=ok?"首日 "+change(first[1])+(Number.isFinite(first[2])?" ／ 相對市場 "+change(first[1]-first[2]," 個百分點"):""):
    (first.length===1?"首日待收盤 "+x.start:"首日價量不足");
  box.append(el("summary","公告後表現 · "+label));
  box.append(el("p","起算收盤 "+x.base+"　首個完整交易日 "+x.start+(e.at?"":"　未提供時刻，從公告日後起算"),"note"));
  if(x.before)box.append(el("small","公告日前一交易日 "+x.before[0]+"　單日 "+change(x.before[1])));
  const span=Math.max(0.01,...x.post.flatMap(row=>[row[1],row[2],row[4]]).filter(Number.isFinite).map(Math.abs));
  for(const [i,[end,v,market,n,sector,count,others]] of x.post.entries()){
    const line=el("div","","horizon-return");
    line.append(el("b",periods[i]+" 日　"+(end||"待更新行事曆")));
    if(n===undefined){line.append(el("small","　待收盤"));box.append(line);continue;}
    for(const [name,value] of [["個股",v],["市場中位數 · "+num(n)+" 檔",market],["同業中位數 · "+num(count)+" 檔",sector]]){
      const row=el("div","","return-row"),track=el("span","","return-track");
      const bar=el("i");
      if(Number.isFinite(value)){
        bar.style.width=Math.abs(value)*50/span+"%";
        bar.style.left=50+Math.min(value,0)*50/span+"%";
        bar.className=value<0?"negative":"positive";
        track.append(bar);
      }
      row.append(el("span",name),track,el("b",change(value)));line.append(row);
    }
    const note=[];
    if(Number.isFinite(v)&&Number.isFinite(market))note.push("相對市場 "+change(v-market," 個百分點"));
    if(Number.isFinite(v)&&Number.isFinite(sector))note.push("相對同業 "+change(v-sector," 個百分點"));
    if(!Number.isFinite(v))note.push("個股價量或基準待查");
    if(others)note.push("期間另有 "+num(others)+" 份公司文件");
    line.append(el("small",note.join(" ／ ")));box.append(line);
  }
  const peers=x.post.some(r=>r[5]>0);
  box.append(el("p",(peers?"同業依本期「"+industry+"」分類。":"缺少可比產業分類或樣本。")+
    "比較本期名單的調整收盤累計報酬，樣本含個股，少於 5 檔不列中位數。期間每天須有成交量，排除補查原價。以發布日回看，非當時可知的投資訊號，漲跌無法證明因果。","note"));
  return box;
}

export function evidence(detail,heading,e,byId,industry){
  if(e.topic)heading.append(el("span",e.topic+" · "+e.stage,"badge"));
  if(e.disputed)heading.append(el("span","轉述數字不一致，待核對","warning"));
  if(e.kind==="公告"&&e.correction&&!e.priorId&&!e.versions?.length&&!e.changes?.length)detail.append(el("small","修訂或說明類文件，尚未配對原件。"));
  for(const [label,old,v,unit] of e.changes||[]){
    detail.append(el("p",label+"　更正前 "+num(Number(old))+" → 更正後 "+num(Number(v))+" "+unit,"revision"));
  }
  if(e.facts?.length)detail.append(el("p",e.facts.map(([k,v,u])=>k+" "+num(v)+" "+u).join(" ／ "),"revision"));
  if(e.numbers)detail.append(el("p","標題數字變動　"+e.numbers.map(a=>a.join("、")).join(" → ")+"　請核對口徑","revision"));
  for(const [id,label] of [[e.priorId,"原件"],...(e.updates||[]).map(v=>[v,"後續文件"])]){
    const other=byId.get(id);
    if(other){
      const a=el("a",label+" · "+other.date+"　"+other.title,"linked-event");
      a.href=eventPath(other);detail.append(a);
    }
  }
  if(e.reports?.length){
    const section=el("details");
    section.append(el("summary","轉述紀錄 "+e.reports.length+" 則 · 未另計為公司公告"));
    for(const story of e.reports){
      section.append(el("p",story.source+"　"+story.first.slice(0,16).replace("T"," ")+" UTC 首見　"+story.title));
    }
    detail.append(section);
  }
  if(e.impact)detail.append(reactions(e,industry));
  else if(e.topic)detail.append(el("small","缺少可比的交易日或歷史行情。"));
  const url=el("a","此事件連結","event-link");url.href=eventPath(e);detail.append(url);
}
