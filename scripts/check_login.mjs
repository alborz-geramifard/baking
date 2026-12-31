#!/usr/bin/env node
// Checks whether a username and password open the published sign-in page,
// entirely on this computer (nothing is sent anywhere but a plain page fetch).
//
//   node scripts/check_login.mjs [url-or-file]
//
// Asks for the username and password (the password is not shown as you type).
// Default target: the live site. If the pair doesn't match, it also tries the
// usual ways a secret ends up different from what you meant (quotes saved
// into it, extra spaces, caps lock) and says which one, if any, opens it.
// Key derivation must stay in step with deriveKey() in login.html.

import { readFile } from "node:fs/promises";
import { webcrypto as crypto } from "node:crypto";
import { gunzipSync } from "node:zlib";
import readline from "node:readline";

const target = process.argv[2] || "https://alborz-geramifard.com/baking/";
const page = /^https?:/.test(target)
  ? await (await fetch(target, { cache: "no-store" })).text()
  : await readFile(target, "utf8");
const m = page.match(/const PAYLOAD = (\{.*?\});/s);
if (!m) {
  console.error(page.includes("/*PAYLOAD*/null")
    ? "This page has no encrypted site in it (the 'back soon' page): the deploy didn't find the secrets."
    : "Couldn't find the sign-in payload in that page.");
  process.exit(2);
}
const PAYLOAD = JSON.parse(m[1]);
const enc = new TextEncoder();

async function opens(username, password) {
  const user = username.normalize("NFC").trim().toLowerCase();
  password = password.normalize("NFC");
  const salt = await crypto.subtle.digest("SHA-256", enc.encode("baking-with-alborz/v1/" + user));
  const base = await crypto.subtle.importKey("raw", enc.encode(user + "\u0000" + password), "PBKDF2", false, ["deriveBits"]);
  const raw = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: PAYLOAD.iterations }, base, 256);
  const unseal = async (rawKey, box) => {
    const key = await crypto.subtle.importKey("raw", rawKey, "AES-GCM", false, ["decrypt"]);
    return crypto.subtle.decrypt({ name: "AES-GCM", iv: Buffer.from(box.iv, "base64") }, key, Buffer.from(box.data, "base64"));
  };
  try {
    // Any of the site's logins will do.
    const [opened, site] = await Promise.any(PAYLOAD.keys.map(async box => [await unseal(raw, box), box.site]));
    const gz = await unseal(opened.slice(0, 32), PAYLOAD.sites[site]);
    gunzipSync(Buffer.from(gz));
    return true;
  } catch { return false; }
}

const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: !!process.stdin.isTTY });
const lines = rl[Symbol.asyncIterator]();
let hiding = false;
const write = rl._writeToOutput.bind(rl);
rl._writeToOutput = s => { if (!hiding) write(s); };
async function ask(question, hidden) {
  process.stdout.write(question);
  hiding = hidden;
  const { value = "" } = await lines.next();
  hiding = false;
  if (hidden || !process.stdin.isTTY) process.stdout.write("\n");
  return value;
}

const username = await ask("Username: ", false);
const password = await ask("Password (hidden): ", true);
rl.close();
console.log(`Checking against ${target} (page built with ${PAYLOAD.iterations} iterations)…`);

if (await opens(username, password)) {
  console.log("✓ That pair opens the site. If the browser still says no, it is showing an old copy:");
  console.log("  reload the page (or open it with ?signout on the end) and try again.");
  process.exit(0);
}

const swapCase = s => [...s].map(c => c === c.toUpperCase() ? c.toLowerCase() : c.toUpperCase()).join("");
const variants = [
  ["quotes saved around the password", u => u, p => `"${p}"`],
  ["single quotes saved around the password", u => u, p => `'${p}'`],
  ["quotes saved around the username", u => `"${u}"`, p => p],
  ["quotes saved around both", u => `"${u}"`, p => `"${p}"`],
  ["a space at the end of the password", u => u, p => p + " "],
  ["a space at the start of the password", u => u, p => " " + p],
  ["spaces trimmed off the password", u => u, p => p.trim()],
  ["caps lock (password case flipped)", u => u, swapCase],
  ["first letter of the password capitalised", u => u, p => p.charAt(0).toUpperCase() + p.slice(1)],
  ["first letter of the password lower-case", u => u, p => p.charAt(0).toLowerCase() + p.slice(1)],
  ["username and password swapped", (u, p) => p, (p, u) => u],
];
for (const [label, fu, fp] of variants) {
  const u = fu(username, password), p = fp(password, username);
  if (u === username && p === password) continue;
  if (await opens(u, p)) {
    console.log(`✗ Not as typed, but it opens with ${label}.`);
    console.log("  Set the secret again with exactly what you want to type, then redeploy:");
    console.log("  gh secret set SITE_USERNAME && gh secret set SITE_PASSWORD && gh workflow run pages.yml");
    console.log("  (for the second login: SITE_USERNAME_2 and SITE_PASSWORD_2)");
    process.exit(1);
  }
}
console.log("✗ That pair doesn't open the site, nor any of the usual near-misses.");
console.log("  Most likely a typo when the secret was set (gh's prompt hides what you type).");
console.log("  Set both again, then redeploy:");
console.log("  gh secret set SITE_USERNAME && gh secret set SITE_PASSWORD && gh workflow run pages.yml");
console.log("  (for the second login: SITE_USERNAME_2 and SITE_PASSWORD_2)");
process.exit(1);
