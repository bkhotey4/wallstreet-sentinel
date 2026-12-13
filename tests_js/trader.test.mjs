// functions/me/trader.js + functions/api/trader_push.js: the private page only for a valid Access token of the owner (2026-12-13)
import assert from "node:assert/strict";
import { verifyAccess, onRequestGet } from "../functions/me/trader.js";
import { onRequestPost, sameSecret } from "../functions/api/trader_push.js";

const enc = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const kp = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"]);
const other = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"]);
const pub = { ...(await crypto.subtle.exportKey("jwk", kp.publicKey)), kid: "k1" };
const fetcher = async (url) => { assert.equal(url, "https://team1.cloudflareaccess.com/cdn-cgi/access/certs"); return { ok: true, json: async () => ({ keys: [pub] }) }; };
async function jwt(claims, key = kp.privateKey, kid = "k1") {
  const h = enc({ alg: "RS256", kid }), p = enc(claims);
  const s = Buffer.from(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(`${h}.${p}`))).toString("base64url");
  return `${h}.${p}.${s}`;
}
const now = Date.now();
const env = { ACCESS_TEAM: "team1", ACCESS_AUD: "aud123", OWNER_EMAIL: "owner@example.com" };
const good = { aud: ["aud123"], iss: "https://team1.cloudflareaccess.com", exp: Math.floor(now / 1000) + 600, email: "Owner@Example.com" };
assert.ok(await verifyAccess(await jwt(good), env, fetcher, now));
assert.equal(await verifyAccess(await jwt({ ...good, email: "x@example.com" }), env, fetcher, now), null, "other email");
assert.equal(await verifyAccess(await jwt({ ...good, aud: ["nope"] }), env, fetcher, now), null, "other application");
assert.equal(await verifyAccess(await jwt({ ...good, iss: "https://evil.cloudflareaccess.com" }), env, fetcher, now), null, "other team");
assert.equal(await verifyAccess(await jwt({ ...good, exp: Math.floor(now / 1000) - 5 }), env, fetcher, now), null, "expired");
assert.equal(await verifyAccess(await jwt(good, other.privateKey), env, fetcher, now), null, "forged signature");
assert.equal(await verifyAccess(await jwt(good, kp.privateKey, "k9"), env, fetcher, now), null, "unknown key id");
assert.equal(await verifyAccess("a.b.c", env, fetcher, now), null);
assert.equal(await verifyAccess(null, env, fetcher, now), null);
const t = await jwt(good);
const [h, , s] = t.split(".");
assert.equal(await verifyAccess(`${h}.${enc({ ...good, email: "owner@example.com", exp: good.exp + 99999 })}.${s}`, env, fetcher, now), null, "tampered claims");

// handler: fail closed without settings; no token → 403 and nothing read from KV
let reads = 0;
const kv = { store: {}, async get(k) { reads++; return this.store[k] ?? null; }, async put(k, v) { this.store[k] = v; } };
const req = (hdr = {}) => new Request("https://wallstreet-sentinel.pages.dev/me/trader", { headers: hdr });
assert.equal((await onRequestGet({ request: req(), env: { TRADER_KV: kv } })).status, 503);
assert.equal((await onRequestGet({ request: req(), env: { ...env, TRADER_KV: kv } })).status, 403);
assert.equal((await onRequestGet({ request: req({ "Cf-Access-Jwt-Assertion": "x.y.z" }), env: { ...env, TRADER_KV: kv } })).status, 403);
assert.equal(reads, 0, "KV is never read before the token checks out");

// upload: wrong or short key refused; a good key stores the page
assert.equal(await sameSecret("a".repeat(30), "a".repeat(30)), true);
assert.equal(await sameSecret("a".repeat(30), "b".repeat(30)), false);
assert.equal(await sameSecret("short", "short"), false, "keys shorter than 24 characters are refused");
const key = "k".repeat(40);
const post = (k, body) => new Request("https://x/api/trader_push", { method: "POST", headers: { "X-Push-Key": k }, body });
assert.equal((await onRequestPost({ request: post(key, "<!doctype html><p>x"), env: { TRADER_KV: kv } })).status, 503);
assert.equal((await onRequestPost({ request: post("wrong", "<!doctype html><p>x"), env: { TRADER_KV: kv, TRADER_PUSH_KEY: key } })).status, 401);
assert.equal((await onRequestPost({ request: post(key, "hello"), env: { TRADER_KV: kv, TRADER_PUSH_KEY: key } })).status, 400);
assert.equal((await onRequestPost({ request: post(key, "<!doctype html><p>mine"), env: { TRADER_KV: kv, TRADER_PUSH_KEY: key } })).status, 200);
assert.equal(kv.store.dashboard, "<!doctype html><p>mine");
console.log("trader tests ok");
