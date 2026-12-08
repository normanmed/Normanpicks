"use strict";
/* =====================================================================
   NormanPicks live-systems Worker — comments, reactions, newsletter
   subscriptions and contact messages. Plain JS, zero dependencies,
   free tier only (Workers + one KV namespace, binding NP_KV).

   Public endpoints (JSON, CORS restricted to the two site origins):
     POST /comment    {slug, name, email, body, parentId?, company_website?}
     POST /react      {slug, emoji}
     GET  /reactions?slug=<slug>
     POST /subscribe  {email, company_website?}
     POST /contact    {name, email, subject, body, company_website?}
     POST /amazon     {url|asin, accessKey, secretKey, partnerTag,
                      marketplace?} — dashboard PA-API import: signed
                      Amazon Product Advertising API 5.0 GetItems call.
                      Credentials arrive per-request from the dashboard
                      and are NEVER stored or logged by this Worker.
     POST /resolve    {url} — dashboard "Import from link": follows the
                      redirects and identifies the product. Amazon pages
                      are walled to automated fetches, so for Amazon only
                      the final URL is read (ASIN + title from the URL
                      slug — the page HTML is never parsed). Non-Amazon
                      pages get a best-effort OG-metadata read.
   Legacy tolerance: POST / with {type:"comment"|"reaction", articleSlug,
   ...} routes to the same handlers (older cached pages).

   Admin endpoints (header X-Admin-Key must equal the ADMIN_KEY secret):
     GET    /admin/queue
     POST   /admin/moderate            {key, action:"approve"|"reject"}
     GET    /admin/subscribers         (?format=csv for CSV)
     DELETE /admin/subscribers?email=<email>
     GET    /admin/messages
     POST   /admin/messages/read       {key, read?}

   Storage (KV binding NP_KV):
     cmt:<slug>:<ts36>:<rand>   pending comment record (JSON)
     rxn:<slug>                 reaction counts {counts:{emoji:n}}
     sub:<email-lowercase>      subscriber {email, date, source}
     msg:<ts36>:<rand>          contact message record (JSON)

   Comments are NEVER public from here: they sit in KV as pending
   until the dashboard approves them; approval returns the record to
   the dashboard, which writes it into data.json on Publish.
   ===================================================================== */

const ALLOWED_ORIGINS = [
  "https://normanpicks.pages.dev",
  "https://normanpicks.com",
];
const REACTION_EMOJIS = ["👍", "❤️", "🔥", "🤔", "👏"]; // same five as the site
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,120}$/;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

/* Best-effort per-isolate rate sanity (no KV cost): max 30 writes per
   IP per rolling minute. Real edge rate limiting can be layered on in
   the Cloudflare dashboard for free; the moderation queue is the real
   spam defence — nothing here becomes public unapproved. */
const RL = new Map();
function rateOk(ip) {
  const now = Date.now();
  const arr = (RL.get(ip) || []).filter(ts => now - ts < 60000);
  arr.push(now);
  RL.set(ip, arr);
  if (RL.size > 5000) RL.clear();
  return arr.length <= 30;
}

function corsHeaders(req) {
  const origin = req.headers.get("Origin") || "";
  const h = { "Vary": "Origin" };
  if (ALLOWED_ORIGINS.includes(origin)) {
    h["Access-Control-Allow-Origin"] = origin;
    h["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS";
    h["Access-Control-Allow-Headers"] = "Content-Type, X-Admin-Key";
    h["Access-Control-Max-Age"] = "86400";
  }
  return h;
}
function json(req, obj, status) {
  return new Response(JSON.stringify(obj), {
    status: status || 200,
    headers: Object.assign({ "Content-Type": "application/json; charset=utf-8" }, corsHeaders(req)),
  });
}
function fail(req, msg, status) { return json(req, { ok: false, error: msg }, status || 400); }

function clean(v, max) {
  return String(v == null ? "" : v).trim().slice(0, max);
}
function rand() {
  const a = new Uint8Array(6);
  crypto.getRandomValues(a);
  return Array.from(a, b => b.toString(36).padStart(2, "0")).join("").replace(/[^a-z0-9]/g, "x").slice(0, 8);
}
function tsKey() { return Date.now().toString(36); }
async function readJson(req) {
  try { return await req.json(); } catch (e) { return null; }
}
/* Honeypot: a filled company_website means a bot. Answer with a fake
   success and store nothing. */
function honeypotHit(body) { return !!clean(body && body.company_website, 200); }
function slugOf(body) {
  const s = clean(body && (body.slug || body.articleSlug), 130).toLowerCase();
  return SLUG_RE.test(s) ? s : "";
}

/* ---------------- public handlers ---------------- */

async function handleComment(req, env, body) {
  if (honeypotHit(body)) return json(req, { ok: true, status: "pending" });
  const slug = slugOf(body);
  const name = clean(body.name, 60);
  const email = clean(body.email, 120).toLowerCase();
  const text = clean(body.body, 1000);
  const parentId = clean(body.parentId, 80);
  if (!slug) return fail(req, "bad_slug");
  if (!name) return fail(req, "name_required");
  if (!EMAIL_RE.test(email)) return fail(req, "bad_email");
  if (!text) return fail(req, "body_required");
  const id = "cmt:" + slug + ":" + tsKey() + ":" + rand();
  const rec = {
    id: id, slug: slug, name: name, email: email, body: text,
    parentId: parentId || "", createdAt: new Date().toISOString(),
    status: "pending",
  };
  await env.NP_KV.put(id, JSON.stringify(rec));
  return json(req, { ok: true, status: "pending" });
}

async function reactionCounts(env, slug) {
  const raw = await env.NP_KV.get("rxn:" + slug);
  let counts = {};
  if (raw) { try { counts = (JSON.parse(raw) || {}).counts || {}; } catch (e) { counts = {}; } }
  const out = {};
  REACTION_EMOJIS.forEach(e => { out[e] = Math.max(0, parseInt(counts[e], 10) || 0); });
  return out;
}
async function handleReact(req, env, body) {
  const slug = slugOf(body);
  const emoji = clean(body.emoji, 8);
  if (!slug) return fail(req, "bad_slug");
  if (!REACTION_EMOJIS.includes(emoji)) return fail(req, "bad_emoji");
  const counts = await reactionCounts(env, slug);
  counts[emoji] += 1;
  await env.NP_KV.put("rxn:" + slug, JSON.stringify({ counts: counts }));
  return json(req, { ok: true, slug: slug, counts: counts });
}
async function handleReactionsGet(req, env, url) {
  const slug = slugOf({ slug: url.searchParams.get("slug") || "" });
  if (!slug) return fail(req, "bad_slug");
  return json(req, { ok: true, slug: slug, counts: await reactionCounts(env, slug) });
}

async function handleSubscribe(req, env, body) {
  if (honeypotHit(body)) return json(req, { ok: true });
  const email = clean(body.email, 120).toLowerCase();
  if (!EMAIL_RE.test(email)) return fail(req, "bad_email");
  const key = "sub:" + email;
  const existing = await env.NP_KV.get(key);
  if (existing) return json(req, { ok: true, already: true });
  await env.NP_KV.put(key, JSON.stringify({
    email: email, date: new Date().toISOString(), source: "site",
  }));
  return json(req, { ok: true });
}

async function handleContact(req, env, body) {
  if (honeypotHit(body)) return json(req, { ok: true });
  const name = clean(body.name, 60);
  const email = clean(body.email, 120).toLowerCase();
  const subject = clean(body.subject, 120);
  const text = clean(body.body, 4000);
  if (!name) return fail(req, "name_required");
  if (!EMAIL_RE.test(email)) return fail(req, "bad_email");
  if (!text) return fail(req, "body_required");
  const id = "msg:" + tsKey() + ":" + rand();
  const rec = {
    id: id, name: name, email: email, subject: subject, body: text,
    receivedAt: new Date().toISOString(), read: false,
  };
  await env.NP_KV.put(id, JSON.stringify(rec));
  return json(req, { ok: true });
}

/* ---------------- link resolver (dashboard product import) ----------------
   Follows a pasted product link (short links included) to its final URL.
   Amazon blocks automated page reads, so an Amazon result is derived
   from the final URL alone: the ASIN and the readable slug title.
   Anything else gets a light OG-metadata read of the final page. */

const KNOWN_STORES = { "bestbuy.com": "Best Buy", "walmart.com": "Walmart", "target.com": "Target" };
function isAmazonHost(host) { return /(^|\.)amazon\.[a-z.]{2,}$/i.test(host || ""); }
function decodeEntities(s) {
  return String(s || "")
    .replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#0?39;|&apos;/g, "'")
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&#(\d+);/g, (m, n) => String.fromCharCode(parseInt(n, 10)));
}
function metaContent(html, key) {
  const esc = key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pats = [
    new RegExp("<meta[^>]+(?:property|name)=[\"']" + esc + "[\"'][^>]*content=[\"']([^\"']*)[\"']", "i"),
    new RegExp("<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*(?:property|name)=[\"']" + esc + "[\"']", "i"),
  ];
  for (const p of pats) { const m = html.match(p); if (m) return decodeEntities(m[1]).trim(); }
  return "";
}
function amazonAsin(pathname) {
  const m = String(pathname || "").match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})(?:[/?]|$)/i);
  return m ? m[1].toUpperCase() : "";
}
function amazonSlugTitle(pathname) {
  const segs = String(pathname || "").split("/").filter(s => s !== "");
  let idx = segs.findIndex(s => s.toLowerCase() === "dp");
  if (idx < 0) {
    const g = segs.findIndex((s, i) => s.toLowerCase() === "gp" && (segs[i + 1] || "").toLowerCase() === "product");
    idx = g < 0 ? -1 : g;
  }
  if (idx <= 0) return "";
  let slug = segs[idx - 1] || "";
  try { slug = decodeURIComponent(slug); } catch (e) { /* keep raw */ }
  return slug.replace(/[-_]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 200);
}
async function handleResolve(req, env, body) {
  const raw = clean(body && body.url, 2000);
  let u = null;
  try { u = new URL(raw); } catch (e) { /* handled below */ }
  if (!u || (u.protocol !== "http:" && u.protocol !== "https:")) return fail(req, "bad_url");
  let finalUrl = "";
  try {
    const res = await fetch(u.toString(), {
      redirect: "follow",
      headers: { "User-Agent": "Mozilla/5.0 (compatible; NormanPicks link resolver)", "Accept": "text/html,application/xhtml+xml" },
    });
    finalUrl = res.url || u.toString();
    let fu = null;
    try { fu = new URL(finalUrl); } catch (e) { /* handled below */ }
    if (!fu) return json(req, { ok: false, error: "resolve_failed", finalUrl: finalUrl });
    if (isAmazonHost(fu.hostname)) {
      /* Never parse the (walled) Amazon page — URL data only. */
      try { if (res.body) res.body.cancel(); } catch (e) { /* ignore */ }
      return json(req, {
        ok: true, finalUrl: finalUrl, store: "Amazon",
        asin: amazonAsin(fu.pathname), title: amazonSlugTitle(fu.pathname),
      });
    }
    let html = "";
    try { html = (await res.text()).slice(0, 200000); } catch (e) { html = ""; }
    const host = fu.hostname.replace(/^www\./i, "").toLowerCase();
    return json(req, {
      ok: true, finalUrl: finalUrl,
      store: KNOWN_STORES[host] || host,
      title: metaContent(html, "og:title") || metaContent(html, "twitter:title"),
      image: metaContent(html, "og:image"),
    });
  } catch (e) {
    return json(req, { ok: false, error: "resolve_failed", finalUrl: finalUrl });
  }
}

/* ---------------- Amazon PA-API 5.0 (dashboard import, full details) ----
   The only legitimate full-extraction route for Amazon: the owner's own
   Product Advertising API credentials, sent per-request by the
   dashboard, used to sign ONE GetItems call, then forgotten. Signing is
   AWS Signature Version 4 over WebCrypto — zero dependencies. */

const PAAPI_RESOURCES = [
  "ItemInfo.Title", "ItemInfo.ByLineInfo", "ItemInfo.Features",
  "ItemInfo.ProductInfo", "Images.Primary.Large", "Offers.Listings.Price",
];
async function sha256Hex(str) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return Array.from(new Uint8Array(buf), b => b.toString(16).padStart(2, "0")).join("");
}
async function hmacBytes(keyBytes, msg) {
  const key = await crypto.subtle.importKey("raw", keyBytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg));
  return new Uint8Array(sig);
}
function bytesToHex(bytes) {
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}
async function paapiSign(secretKey, region, service, amzDate, dateStamp, canonicalRequest) {
  const scope = dateStamp + "/" + region + "/" + service + "/aws4_request";
  const stringToSign = "AWS4-HMAC-SHA256\n" + amzDate + "\n" + scope + "\n" + (await sha256Hex(canonicalRequest));
  let k = await hmacBytes(new TextEncoder().encode("AWS4" + secretKey), dateStamp);
  k = await hmacBytes(k, region);
  k = await hmacBytes(k, service);
  k = await hmacBytes(k, "aws4_request");
  return { scope: scope, signature: bytesToHex(await hmacBytes(k, stringToSign)) };
}
async function handleAmazon(req, env, body) {
  const accessKey = clean(body && body.accessKey, 128);
  const secretKey = String((body && body.secretKey) || "").trim().slice(0, 256);
  const partnerTag = clean(body && body.partnerTag, 64);
  const marketplace = clean(body && body.marketplace, 60) || "www.amazon.com";
  if (!accessKey || !secretKey || !partnerTag) return fail(req, "paapi_credentials_required");
  /* ASIN: direct field, else from the URL (path first, redirect-follow
     for short links — the same URL-only reading as /resolve). */
  let asin = clean(body && body.asin, 10).toUpperCase();
  if (!asin && body && body.url) {
    const raw = clean(body.url, 2000);
    let u = null;
    try { u = new URL(raw); } catch (e) { /* handled below */ }
    if (!u || (u.protocol !== "http:" && u.protocol !== "https:")) return fail(req, "bad_url");
    asin = amazonAsin(u.pathname);
    if (!asin) {
      try {
        const res = await fetch(u.toString(), {
          redirect: "follow",
          headers: { "User-Agent": "Mozilla/5.0 (compatible; NormanPicks link resolver)", "Accept": "text/html,application/xhtml+xml" },
        });
        try { if (res.body) res.body.cancel(); } catch (e) { /* ignore */ }
        asin = amazonAsin(new URL(res.url || "").pathname);
      } catch (e) {
        return json(req, { ok: false, error: "resolve_failed" });
      }
    }
  }
  if (!/^[A-Z0-9]{10}$/.test(asin)) return fail(req, "asin_not_found");

  const host = marketplace.replace(/^www\./i, "webservices.");
  const region = "us-east-1";
  const service = "ProductAdvertisingAPI";
  const target = "com.amazon.paapi5.v1.ProductAdvertisingAPIv1.GetItems";
  const payload = JSON.stringify({
    ItemIds: [asin],
    ItemIdType: "ASIN",
    Marketplace: marketplace,
    PartnerTag: partnerTag,
    PartnerType: "Associates",
    Resources: PAAPI_RESOURCES,
  });
  const now = new Date();
  const amzDate = now.toISOString().replace(/[:-]|\.\d{3}/g, "");
  const dateStamp = amzDate.slice(0, 8);
  const headers = {
    "content-type": "application/json; charset=utf-8",
    "host": host,
    "x-amz-date": amzDate,
    "x-amz-target": target,
  };
  const signedHeaders = Object.keys(headers).sort().join(";");
  const canonicalHeaders = Object.keys(headers).sort().map(k => k + ":" + headers[k] + "\n").join("");
  const canonicalRequest = "POST\n/paapi5/getitems\n\n" + canonicalHeaders + "\n" + signedHeaders + "\n" + (await sha256Hex(payload));
  const signed = await paapiSign(secretKey, region, service, amzDate, dateStamp, canonicalRequest);
  const authorization = "AWS4-HMAC-SHA256 Credential=" + accessKey + "/" + signed.scope +
    ", SignedHeaders=" + signedHeaders + ", Signature=" + signed.signature;

  let data = null;
  try {
    const res = await fetch("https://" + host + "/paapi5/getitems", {
      method: "POST",
      headers: Object.assign({}, headers, { "Authorization": authorization }),
      body: payload,
    });
    try { data = await res.json(); } catch (e) { data = null; }
    if (!data) return json(req, { ok: false, error: "paapi_http_" + res.status });
  } catch (e) {
    return json(req, { ok: false, error: "paapi_request_failed" });
  }
  const errs = (data.Errors || []).filter(Boolean);
  if (errs.length) {
    const e0 = errs[0] || {};
    return json(req, { ok: false, error: String(e0.Code || "PAAPIError") + ": " + String(e0.Message || "") });
  }
  const item = data.ItemsResult && data.ItemsResult.Items && data.ItemsResult.Items[0];
  if (!item) return json(req, { ok: false, error: "paapi_item_not_found" });
  const info = item.ItemInfo || {};
  const byline = info.ByLineInfo || {};
  const listing = item.Offers && item.Offers.Listings && item.Offers.Listings[0];
  const price = listing && listing.Price ? listing.Price : null;
  return json(req, {
    ok: true,
    asin: item.ASIN || asin,
    title: (info.Title && info.Title.DisplayValue) || "",
    brand: (byline.Brand && byline.Brand.DisplayValue) || (byline.Manufacturer && byline.Manufacturer.DisplayValue) || "",
    features: (info.Features && Array.isArray(info.Features.DisplayValues)) ? info.Features.DisplayValues.slice(0, 12) : [],
    image: (item.Images && item.Images.Primary && item.Images.Primary.Large && item.Images.Primary.Large.URL) || "",
    price: price && typeof price.Amount === "number" ? price.Amount : null,
    currency: (price && price.Currency) || "",
  });
}

/* ---------------- admin handlers ---------------- */

function adminOk(req, env) {
  const want = env.ADMIN_KEY || "";
  if (!want) return false;
  return (req.headers.get("X-Admin-Key") || "") === want;
}
async function listPrefix(env, prefix) {
  const out = [];
  let cursor;
  do {
    const page = await env.NP_KV.list({ prefix: prefix, cursor: cursor, limit: 1000 });
    for (const k of page.keys) {
      const raw = await env.NP_KV.get(k.name);
      if (!raw) continue;
      try { out.push(JSON.parse(raw)); } catch (e) { /* skip corrupt */ }
    }
    cursor = page.list_complete ? undefined : page.cursor;
  } while (cursor);
  return out;
}
async function handleAdmin(req, env, url, path) {
  if (!env.ADMIN_KEY) return fail(req, "admin_not_configured", 503);
  if (!adminOk(req, env)) return fail(req, "unauthorized", 401);

  if (path === "/admin/queue" && req.method === "GET") {
    const comments = await listPrefix(env, "cmt:");
    comments.sort((a, b) => String(a.createdAt).localeCompare(String(b.createdAt)));
    return json(req, { ok: true, comments: comments });
  }
  if (path === "/admin/moderate" && req.method === "POST") {
    const body = await readJson(req);
    if (!body) return fail(req, "bad_json");
    const key = clean(body.key, 200);
    const action = clean(body.action, 10);
    if (!key.startsWith("cmt:")) return fail(req, "bad_key");
    if (action !== "approve" && action !== "reject") return fail(req, "bad_action");
    const raw = await env.NP_KV.get(key);
    if (!raw) return fail(req, "not_found", 404);
    let rec; try { rec = JSON.parse(raw); } catch (e) { return fail(req, "corrupt", 500); }
    await env.NP_KV.delete(key);
    if (action === "reject") return json(req, { ok: true, removed: true, key: key });
    rec.status = "approved";
    return json(req, { ok: true, comment: rec });
  }
  if (path === "/admin/subscribers" && req.method === "GET") {
    const subs = await listPrefix(env, "sub:");
    subs.sort((a, b) => String(a.date).localeCompare(String(b.date)));
    if (url.searchParams.get("format") === "csv") {
      const cell = v => '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"';
      const csv = "email,date,source\r\n" + subs.map(s => [s.email, s.date, s.source || "site"].map(cell).join(",")).join("\r\n");
      return new Response(csv, {
        status: 200,
        headers: Object.assign({ "Content-Type": "text/csv; charset=utf-8" }, corsHeaders(req)),
      });
    }
    return json(req, { ok: true, subscribers: subs });
  }
  if (path === "/admin/subscribers" && req.method === "DELETE") {
    const email = clean(url.searchParams.get("email") || "", 120).toLowerCase();
    if (!EMAIL_RE.test(email)) return fail(req, "bad_email");
    await env.NP_KV.delete("sub:" + email);
    return json(req, { ok: true, removed: email });
  }
  if (path === "/admin/messages" && req.method === "GET") {
    const msgs = await listPrefix(env, "msg:");
    msgs.sort((a, b) => String(b.receivedAt).localeCompare(String(a.receivedAt)));
    return json(req, { ok: true, messages: msgs });
  }
  if (path === "/admin/messages/read" && req.method === "POST") {
    const body = await readJson(req);
    if (!body) return fail(req, "bad_json");
    const key = clean(body.key, 200);
    if (!key.startsWith("msg:")) return fail(req, "bad_key");
    const raw = await env.NP_KV.get(key);
    if (!raw) return fail(req, "not_found", 404);
    let rec; try { rec = JSON.parse(raw); } catch (e) { return fail(req, "corrupt", 500); }
    rec.read = body.read === false ? false : true;
    await env.NP_KV.put(key, JSON.stringify(rec));
    return json(req, { ok: true, message: rec });
  }
  return fail(req, "not_found", 404);
}

/* ---------------- router ---------------- */

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";
    if (req.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(req) });
    }
    try {
      if (!env.NP_KV) return fail(req, "kv_not_bound", 503);
      if (path.startsWith("/admin/")) return await handleAdmin(req, env, url, path);
      if (req.method === "GET" && path === "/reactions") return await handleReactionsGet(req, env, url);
      if (req.method === "GET" && path === "/") {
        return json(req, { ok: true, service: "normanpicks-worker", version: 1 });
      }
      if (req.method === "POST") {
        const ip = req.headers.get("CF-Connecting-IP") || "unknown";
        if (!rateOk(ip)) return fail(req, "rate_limited", 429);
        const body = await readJson(req);
        if (!body) return fail(req, "bad_json");
        if (path === "/comment") return await handleComment(req, env, body);
        if (path === "/react") return await handleReact(req, env, body);
        if (path === "/subscribe") return await handleSubscribe(req, env, body);
        if (path === "/contact") return await handleContact(req, env, body);
        if (path === "/resolve") return await handleResolve(req, env, body);
        if (path === "/amazon") return await handleAmazon(req, env, body);
        if (path === "/") {
          /* legacy single-endpoint style used by older cached pages */
          if (body.type === "comment") return await handleComment(req, env, body);
          if (body.type === "reaction") return await handleReact(req, env, body);
          return fail(req, "bad_type");
        }
      }
      return fail(req, "not_found", 404);
    } catch (e) {
      return fail(req, "server_error", 500);
    }
  },
};
