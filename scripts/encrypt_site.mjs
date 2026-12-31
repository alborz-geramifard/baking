#!/usr/bin/env node
// Builds the password-protected home page for the published site.
//
//   SITE_USERNAME=… SITE_PASSWORD=… node scripts/encrypt_site.mjs <out-dir>
//
// Inlines recipes.js into index.html, gzips it, encrypts it with AES-256-GCM
// under a random key, and writes login.html with that payload as
// <out-dir>/index.html. The random key is included once per login, encrypted
// under a key derived (PBKDF2-SHA256) from that username and password. More
// logins: SITE_USERNAME_2 / SITE_PASSWORD_2, then _3 and so on. A login with
// SITE_RECIPES_2 (recipe ids, separated by spaces or commas) gets a limited
// view: its own copy of the site, under its own random key, with only those
// recipes in it. Without it, the login opens every recipe. The username is
// not case-sensitive; the password is. No dependencies beyond Node 18+.
// Key derivation must stay in step with deriveKey() in login.html.

import { readFile, writeFile, mkdir } from "node:fs/promises";
import { gzipSync } from "node:zlib";
import { webcrypto as crypto } from "node:crypto";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ITERATIONS = 310000;
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outDir = process.argv[2];
// Any characters are allowed. NFC makes "é" the same bytes however it was typed;
// a trailing line break (easy to save into a secret by accident, impossible to
// type in the password box) is dropped.
const readLogin = suffix => ({
  name: (process.env["SITE_USERNAME" + suffix] || "").normalize("NFC").trim(), // as shown on the page
  username: (process.env["SITE_USERNAME" + suffix] || "").normalize("NFC").trim().toLowerCase(),
  password: (process.env["SITE_PASSWORD" + suffix] || "").normalize("NFC").replace(/[\r\n]+$/, ""),
  recipes: (process.env["SITE_RECIPES" + suffix] || "").split(/[\s,]+/).filter(Boolean),
});

if (!outDir) { console.error("usage: node scripts/encrypt_site.mjs <out-dir>"); process.exit(2); }
const logins = [readLogin("")];
if (!logins[0].username || !logins[0].password) { console.error("SITE_USERNAME and SITE_PASSWORD must both be set."); process.exit(1); }
for (let n = 2; n <= 9; n++) {
  const login = readLogin("_" + n);
  if (login.username && login.password) logins.push(login);
  else if (login.username || login.password) {
    // Half a login is skipped, so it can't block the deploy or the other logins.
    console.log(`::warning::Login ${n} is skipped: SITE_USERNAME_${n} and SITE_PASSWORD_${n} must both be set.`);
  }
}

const [index, recipes, login] = await Promise.all(
  ["index.html", "recipes.js", "login.html"].map(f => readFile(path.join(root, f), "utf8")));

const tag = '<script src="recipes.js"></script>';
if (!index.includes(tag)) throw new Error(`index.html no longer contains ${tag}`);
// Function replacer, so "$" in the recipes is never read as a pattern.
// SIGNED_IN makes index.html show who is signed in and Log out; login.html puts the username there.
const buildSite = js => index.replace(tag, () => `<script>\nwindow.SIGNED_IN = /*USER*/null;\n${js.replace(/<\/(script)/gi, "<\\/$1")}\n</script>`);
const sandbox = { window: {} };
vm.runInNewContext(recipes, sandbox);
// recipes.js cut down to the given ids. An unknown id stops the deploy (the site
// already online stays up) instead of publishing a view with a recipe missing.
function onlyRecipes(ids) {
  const unknown = ids.filter(id => !sandbox.window.RECIPES.some(r => r.id === id));
  if (unknown.length) throw new Error(`SITE_RECIPES names recipes that aren't in recipes.js: ${unknown.join(", ")}`);
  return `window.RECIPES = ${JSON.stringify(sandbox.window.RECIPES.filter(r => ids.includes(r.id)))};`;
}

const enc = new TextEncoder();
async function deriveKey({ username, password }) {
  const salt = await crypto.subtle.digest("SHA-256", enc.encode("baking-with-alborz/v1/" + username));
  const base = await crypto.subtle.importKey("raw", enc.encode(username + "\u0000" + password), "PBKDF2", false, ["deriveBits"]);
  return crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: ITERATIONS }, base, 256);
}
async function encrypt(rawKey, bytes) {
  const key = await crypto.subtle.importKey("raw", rawKey, "AES-GCM", false, ["encrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, bytes);
  return { iv: Buffer.from(iv).toString("base64"), data: Buffer.from(data).toString("base64") };
}

// One encrypted copy per distinct view; each key box says which copy it opens.
const views = new Map();
for (const { recipes: ids } of logins) {
  const view = [...ids].sort().join(" ");
  if (views.has(view)) continue;
  const key = crypto.getRandomValues(new Uint8Array(32));
  const html = buildSite(ids.length ? onlyRecipes(ids) : recipes);
  views.set(view, { index: views.size, key, box: await encrypt(key, gzipSync(html, { level: 9 })) });
}
const keys = await Promise.all(logins.map(async login => {
  const { index, key } = views.get([...login.recipes].sort().join(" "));
  // The box holds the 32-byte key, then the username to show (padded, so its length isn't given away).
  const box = Buffer.concat([key, Buffer.from(login.name.padEnd(64))]);
  return { site: index, ...await encrypt(await deriveKey(login), box) };
}));
const payload = { iterations: ITERATIONS, keys, sites: [...views.values()].map(v => v.box) };
const marker = "/*PAYLOAD*/null";
if (!login.includes(marker)) throw new Error(`login.html no longer contains ${marker}`);
await mkdir(outDir, { recursive: true });
await writeFile(path.join(outDir, "index.html"), login.replace(marker, () => JSON.stringify(payload)));
const kb = Math.round(payload.sites.reduce((n, b) => n + b.data.length, 0) / 1024);
console.log(`Wrote ${path.join(outDir, "index.html")} (${kb} KB encrypted).`);
logins.forEach((l, i) => console.log(`  login ${i + 1}: ${l.recipes.length ? "only " + l.recipes.join(", ") : "every recipe"}`));
