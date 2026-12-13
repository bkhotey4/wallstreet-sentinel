// Cloudflare Pages Function: GET /me/trader — the owner's private day-trade page (2026-12-13).
// The owner asked (12-13): personal paper orders, trade plans, budget and performance only on a login-protected page that only
// he can see; personal data never on the public page or in the public repo.  Two locks:
//   1. Cloudflare Access (Zero Trust) application on wallstreet-sentinel.pages.dev, path "me", allowing only the owner's email:
//      a visitor who is not signed in never reaches this code.
//   2. This function verifies the Access token itself (signature against the team's public keys, audience, issuer, expiry,
//      and email == OWNER_EMAIL) before reading the page from KV, so a missing or mis-set Access rule still shows nothing.
// Settings (Cloudflare dashboard → the Pages project → Settings, never in this repo): KV binding TRADER_KV; variables ACCESS_TEAM
// (the Zero Trust team name), ACCESS_AUD (the application's Audience tag), OWNER_EMAIL.  Missing any of them → 503, no data.
let CERTS = { at: 0, team: "", keys: [] };

function b64u(s) {
  s = s.replace(/-/g, "+").replace(/_/g, "/");
  while (s.length % 4) s += "=";
  return Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
}

const teamHost = (t) => (String(t).includes(".") ? String(t).replace(/^https?:\/\//, "").replace(/\/.*$/, "") : `${t}.cloudflareaccess.com`);

async function keys(team, fetcher) {
  if (CERTS.team === team && Date.now() - CERTS.at < 3600e3 && CERTS.keys.length) return CERTS.keys;
  const r = await fetcher(`https://${teamHost(team)}/cdn-cgi/access/certs`);
  if (!r.ok) throw new Error(`certs ${r.status}`);
  const js = await r.json();
  CERTS = { at: Date.now(), team, keys: js.keys || [] };
  return CERTS.keys;
}

// → the token's claims when it is a valid Access token for this application and the owner; otherwise null
export async function verifyAccess(jwt, env, fetcher = fetch, now = Date.now()) {
  try {
    const [h, p, s] = String(jwt || "").split(".");
    if (!h || !p || !s) return null;
    const head = JSON.parse(new TextDecoder().decode(b64u(h)));
    const claims = JSON.parse(new TextDecoder().decode(b64u(p)));
    if (head.alg !== "RS256") return null;
    const jwk = (await keys(env.ACCESS_TEAM, fetcher)).find((k) => k.kid === head.kid);
    if (!jwk) return null;
    const key = await crypto.subtle.importKey("jwk", { kty: jwk.kty, n: jwk.n, e: jwk.e, alg: "RS256", ext: true },
      { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64u(s), new TextEncoder().encode(`${h}.${p}`));
    if (!ok) return null;
    const aud = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
    if (!aud.includes(env.ACCESS_AUD)) return null;
    if (claims.iss !== `https://${teamHost(env.ACCESS_TEAM)}`) return null;
    if (!claims.exp || claims.exp * 1000 < now) return null;
    if (claims.nbf && claims.nbf * 1000 > now + 60e3) return null;
    const owners = String(env.OWNER_EMAIL).toLowerCase().split(",").map((x) => x.trim()).filter(Boolean);
    if (!owners.includes(String(claims.email || "").toLowerCase())) return null;
    return claims;
  } catch {
    return null;
  }
}

const HDR = { "content-type": "text/html; charset=utf-8", "cache-control": "private, no-store", "x-robots-tag": "noindex, nofollow",
  "referrer-policy": "no-referrer", "x-frame-options": "DENY" };

function note(status, msg) {
  return new Response(`<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">` +
    `<title>我的當沖（私人）</title><body style="font:15px/1.6 system-ui,sans-serif;padding:24px;max-width:640px;margin:auto"><h1 style="font-size:18px">我的當沖（私人）</h1><p>${msg}</p></body></html>`,
    { status, headers: HDR });
}

export async function onRequestGet({ request, env }) {
  if (!env.TRADER_KV || !env.ACCESS_TEAM || !env.ACCESS_AUD || !env.OWNER_EMAIL) return note(503, "這個頁面還沒設定好登入保護，先不顯示任何資料。");
  const claims = await verifyAccess(request.headers.get("Cf-Access-Jwt-Assertion"), env);
  if (!claims) return note(403, "需要站長本人登入才能看。");
  const html = await env.TRADER_KV.get("dashboard");
  if (!html) return note(200, "已登入，但電腦還沒上傳過私人頁。在家裡電腦執行 python -m wsb.daytrade push。");
  return new Response(html, { headers: HDR });
}
