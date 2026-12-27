import {candidates} from "./market.mjs";
import {historyRoot} from "./tracking.mjs";

export const symbols=fetch(historyRoot+"_watch.json",{credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(6000)})
  .then(r=>r.json()).catch(()=>fetch("./watch.json").then(r=>r.json())).then(list=>{
    if(!Array.isArray(list) || !list.length || list.some(s=>candidates(s)[0]!==s))throw Error("WATCH");
    return [...new Set(list)];
  });
