import fs from "node:fs";
import {prepare, getQuotes, messages} from "./stocks/market.mjs";
import {createEngine} from "./stocks/engine.mjs";

const read=name=>new Uint8Array(fs.readFileSync(new URL(name,import.meta.url)));
const json=name=>JSON.parse(new TextDecoder().decode(read("./stocks/"+name+".json")));
try {
  const {input,calendar}=JSON.parse(fs.readFileSync(0,"utf8"));
  const data=prepare(await getQuotes(input),input,calendar || json("sessions"));
  const cached="../../data_cache/kronos_lab/";
  const ort=await import(cached+"webengine/node_modules/onnxruntime-web/dist/ort.wasm.min.mjs");
  const forecast=await createEngine(ort,json("manifest"),(name,model)=>
    read(model?cached+name+"/model.safetensors":"./stocks/"+name));
  console.log(JSON.stringify(await forecast(data)));
} catch (e) {
  console.log(JSON.stringify({error:messages[e.message] || messages.MODEL}));
}
