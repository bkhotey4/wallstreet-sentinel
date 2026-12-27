import {createEngine,verified} from "./engine.mjs";

const cdn="https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist/";
const status=(message,progress)=>postMessage({message,progress});
let forecast;

async function read(name,model) {
  if (!model) return new Uint8Array(await (await fetch("./"+name)).arrayBuffer());
  const url="https://huggingface.co/NeoQuasar/"+name+"/resolve/"+model.revision+"/model.safetensors";
  let cache;
  try {
    cache=await caches.open("kronos-mini-v1");
    const local=await cache.match(url);
    if (local) return await verified(new Uint8Array(await local.arrayBuffer()),model.sha256);
  } catch { /* Private browsing and limited storage can disable Cache Storage. */ }
  const res=await fetch(url,{credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(120000)});
  if (!res.ok) throw new Error("MODEL");
  const data=await verified(new Uint8Array(await res.arrayBuffer()),model.sha256);
  try { await cache?.put(url,new Response(data)); } catch { /* Optional cache. */ }
  return data;
}

self.onmessage=async ({data})=>{
  try {
    if (!forecast) {
      status("載入 Kronos-mini 並核對模型檔案，首次使用需下載約 45 MB…",12);
      const ort=await import(cdn+"ort.wasm.min.mjs");
      ort.env.wasm.wasmPaths=cdn;
      const manifest=await (await fetch("manifest.json")).json();
      forecast=await createEngine(ort,manifest,read);
    }
    status("正在模擬 64 條價格路徑…",25);
    const result=await forecast(data,fraction=>status("正在模擬 64 條價格路徑…",Math.round(25+74*fraction)));
    postMessage({result});
  } catch(e) {
    postMessage({error:e.message==="OUTPUT"?"OUTPUT":"MODEL"});
  }
};
