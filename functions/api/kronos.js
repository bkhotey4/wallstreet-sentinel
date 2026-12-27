// Only return the requested symbol's public OHLC. Inference runs in the browser.
import {candidates,getQuotes} from "../../experiments/kronos/stocks/market.mjs";

function json(body,status=200) {
  return new Response(JSON.stringify(body),{status, headers:{
    "Content-Type":"application/json; charset=utf-8",
    "Access-Control-Allow-Origin":"*",
    "Cache-Control":status===200?"public, max-age=120":"no-store"
  }});
}

export async function onRequestGet({request,waitUntil}) {
  const url=new URL(request.url);
  const list=url.searchParams.getAll("symbol");
  if (list.length!==1 || list[0].length>16) return json({error:"SYMBOL"},400);
  try {
    const symbols=candidates(list[0]);
    url.search="?symbol="+(symbols.length===2 ? symbols[0].slice(0,-3) : symbols[0]);
    const key=new Request(url.toString());
    const cache=globalThis.caches?.default;
    const cached=await cache?.match(key);
    if (cached) return cached;
    const response=json(await getQuotes(list[0]));
    if (cache) waitUntil(cache.put(key,response.clone()));
    return response;
  } catch(e) {
    if (e.message==="SYMBOL") return json({error:"SYMBOL"},400);
    if (e.message==="NOT_FOUND") return json({error:"NOT_FOUND"},404);
    return json({error:"FEED"},502);
  }
}
