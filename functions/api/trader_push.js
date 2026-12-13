// Cloudflare Pages Function: POST /api/trader_push (2026-12-13).
// The owner's own PC uploads the private day-trade page (wallstreet_bot/wsb/daytrade/cloud.py) into Cloudflare KV, so the page
// never passes through this public repo or the public site build.  It is shown only at /me/trader (functions/me/trader.js),
// behind Cloudflare Access.  Settings (Cloudflare dashboard, never in this repo): KV binding TRADER_KV, secret TRADER_PUSH_KEY.
// Fails closed: without both settings every upload is refused.
const MAX = 3_000_000;

export async function sameSecret(a, b) {
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([crypto.subtle.digest("SHA-256", enc.encode(String(a))), crypto.subtle.digest("SHA-256", enc.encode(String(b)))]);
  const u = new Uint8Array(x), v = new Uint8Array(y);
  let d = 0;
  for (let i = 0; i < u.length; i++) d |= u[i] ^ v[i];
  return d === 0 && String(b).length >= 24;
}

export async function onRequestPost({ request, env }) {
  if (!env.TRADER_KV || !env.TRADER_PUSH_KEY) return new Response("not configured", { status: 503 });
  if (!(await sameSecret(request.headers.get("X-Push-Key") || "", env.TRADER_PUSH_KEY))) return new Response("unauthorized", { status: 401 });
  const body = await request.text();
  if (body.length > MAX || !/^<!doctype html>/i.test(body)) return new Response("bad page", { status: 400 });
  await env.TRADER_KV.put("dashboard", body, { metadata: { ts: Date.now() } });
  return new Response("ok", { headers: { "cache-control": "no-store" } });
}

export function onRequestGet() {
  return new Response("method not allowed", { status: 405 });
}
