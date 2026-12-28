import {candidates} from "./market.mjs";
import {historyRoot} from "./tracking.mjs";

function valid(list){
  if(!Array.isArray(list)||!list.length||list.some(s=>candidates(s)[0]!==s))throw Error("WATCH");
  return [...new Set(list)];
}
export let fallback=false;
export const symbols=fetch(historyRoot+"_watch.json",{credentials:"omit",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(8000)})
  .then(r=>{if(!r.ok)throw Error("WATCH");return r.json();}).then(valid)
  .catch(async()=>{fallback=true;return valid(await (await fetch("./watch.json")).json());});
