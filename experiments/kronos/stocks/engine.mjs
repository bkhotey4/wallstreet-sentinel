// Shared browser and Discord inference. Fixed dimensions are part of the exported graphs.
const BATCH = 16, PATHS = 64;
const array = (n, f) => Array.from({length:n}, (_,i)=>f(i));

export async function verified(bytes, digest) {
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  const hex = Array.from(new Uint8Array(hash), n=>n.toString(16).padStart(2,"0")).join("");
  if (hex!==digest) throw new Error("MODEL");
  return bytes;
}

function seeded(key) {
  let x = 2166136261;
  for (const c of key) x = Math.imul(x ^ c.charCodeAt(0), 16777619);
  x ||= 1;
  return () => {
    x ^= x<<13; x ^= x>>>17; x ^= x<<5;
    return (x>>>0)/4294967296;
  };
}

// T=1, nucleus sampling includes the first token crossing 90% cumulative mass.
function sample(logits, random) {
  const [batch, size] = logits.dims;
  const result = new BigInt64Array(batch);
  for (let i=0;i<batch;i++) {
    const row = logits.data.subarray(i*size,(i+1)*size);
    const order = array(size, j=>j).sort((a,b)=>row[b]-row[a]);
    const mass = order.map(j=>Math.exp(row[j]-row[order[0]]));
    const limit = 0.9*mass.reduce((a,b)=>a+b,0);
    if (!(limit>0)) throw new Error("OUTPUT");
    let total=0, j=0;
    while (total<=limit) total+=mass[j++];
    let draw=random()*total;
    j=0;
    while (draw>mass[j]) draw-=mass[j++];
    result[i]=BigInt(order[j]);
  }
  return result;
}

function quantile(values,p) {
  const v=values.sort((a,b)=>a-b);
  const i=p*(v.length-1), l=Math.floor(i);
  return v[l]+(v[Math.ceil(i)]-v[l])*(i-l);
}

export function summarize({symbol,market,asof,days,history}, paths) {
  const ref=history[39][3];
  const points=days.slice(40).map((day,i)=>{
    const rows=paths.map(path=>path[i]);
    if (!rows.every(row=>row.length===4 && row.every(n=>Number.isFinite(n) && n>0))) throw new Error("OUTPUT");
    const bar=array(4,c=>quantile(rows.map(r=>r[c]),.5));
    const valid=bar[1]===Math.max(...bar) && bar[2]===Math.min(...bar);
    const close=rows.map(r=>r[3]);
    const hit=paths.filter(path=>path.slice(0,i+1).some(r=>r[3]<=ref*.95)).length;
    return {day,bar:valid?bar:null,med:bar[3],lo:quantile(close,.1),hi:quantile(close,.9),risk:hit/paths.length};
  });
  return {symbol,market,asof,ref,history:history.slice(-12).map((bar,i)=>({day:days[i+28],bar})),points,paths:paths.length};
}

export async function createEngine(ort, manifest, read) {
  ort.env.wasm.numThreads=1;
  ort.env.wasm.simd=true;
  const weights={}, graph={};
  await Promise.all(Object.entries(manifest.models).map(async ([key,model])=>{
    weights[key]=await verified(await read(model.name,model),model.sha256);
  }));
  for (const [name,hash] of Object.entries(manifest.graphs)) {
    const bytes=await verified(await read(name+".onnx"),hash);
    const data=["encode","decode"].includes(name)?weights.token:weights.mini;
    graph[name]=await ort.InferenceSession.create(bytes,{executionProviders:["wasm"],
      externalData:[{path:"model.safetensors",data}]});
  }
  const floats=(data,dims)=>new ort.Tensor("float32",new Float32Array(data),dims);
  const ids=(data,n)=>new ort.Tensor("int64",data,[BATCH,n]);
  function repeat(data,n) {
    const batch=new data.constructor(BATCH*n);
    for (let i=0;i<BATCH;i++) batch.set(data.subarray(0,n),i*n);
    return batch;
  }
  function append(prev,next,n) {
    const data=new BigInt64Array(BATCH*(n+1));
    for (let i=0;i<BATCH;i++) {
      data.set(prev.subarray(i*n,i*n+n),i*(n+1));
      data[i*(n+1)+n]=next[i];
    }
    return data;
  }
  return async function forecast(input,progress=()=>{}) {
    const {history,days,symbol,asof}=input;
    const random=seeded(symbol+"@"+asof);
    const mean=array(4,j=>history.reduce((s,r)=>s+r[j],0)/40);
    const scale=mean.map((m,j)=>Math.sqrt(history.reduce((s,r)=>s+(r[j]-m)**2,0)/40)+1e-5);
    // Price only. The upstream predictor uses zero volume and amount for OHLC input.
    const x=history.flatMap(row=>row.map((v,j)=>Math.max(-5,Math.min(5,(v-mean[j])/scale[j]))).concat(0,0));
    const stamps=new Float32Array(days.map(d=>new Date(d+"T00:00:00Z")).flatMap(d=>
      [0,0,(d.getUTCDay()+6)%7,d.getUTCDate(),d.getUTCMonth()+1]));
    const enc=await graph.encode.run({x:floats(x,[1,40,6])});
    const paths=[];
    for (let batch=0;batch<PATHS/BATCH;batch++) {
      let a=repeat(enc.a.data,40), b=repeat(enc.b.data,40);
      for (let n=40;n<52;n++) {
        const stamp=floats(repeat(stamps,n*5),[BATCH,n,5]);
        const {logits,ctx}=await graph.first.run({a:ids(a,n),b:ids(b,n),stamp});
        const pick=sample(logits,random);
        const second=await graph.second.run({ctx,pick:ids(pick,1)});
        a=append(a,pick,n);
        b=append(b,sample(second.logits,random),n);
        progress((batch*12+n-39)/(12*PATHS/BATCH));
      }
      const {price}=await graph.decode.run({a:ids(a,52),b:ids(b,52)});
      for (let i=0;i<BATCH;i++) paths.push(array(12,t=>array(4,j=>price.data[(i*12+t)*4+j]*scale[j]+mean[j])));
    }
    return summarize(input,paths);
  };
}
