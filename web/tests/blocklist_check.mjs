// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/blocklist_check.mjs - does a common ad or tracker block list stop a file of the built site, or a request the
// page makes? A blocked module stops the whole page ("Magpie could not start: Failed to fetch dynamically imported
// module": 2026-12-20, EasyPrivacy's /analyse.js rule). Fetches the lists uBlock Origin, AdGuard and Brave turn on by
// default, keeps the rules a browser applies to a first-party script on any site (no domain= list, no third-party), and
// matches them against every file of OUT and every /api path the page names, as URLs under BASE.
//   node web/tests/blocklist_check.mjs OUT LISTDIR [BASE]      (BASE default https://example.github.io/magpie/)
// Exit 0: no rule matches; 1: a rule matches (each printed); 2: a list could not be read.
import { readFileSync, readdirSync, statSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { join, relative } from 'node:path';

const [out, listdir, base = 'https://example.github.io/magpie/'] = process.argv.slice(2);
if (!out || !listdir) { console.error('usage: node web/tests/blocklist_check.mjs OUT LISTDIR [BASE]'); process.exit(2); }
const LISTS = {
  'easylist.txt': 'https://easylist.to/easylist/easylist.txt',
  'easyprivacy.txt': 'https://easylist.to/easylist/easyprivacy.txt',
  'adguard-tracking.txt': 'https://filters.adtidy.org/extension/ublock/filters/3.txt',
  'ublock-privacy.txt': 'https://ublockorigin.github.io/uAssets/filters/privacy.txt',
  'ublock-filters.txt': 'https://ublockorigin.github.io/uAssets/filters/filters.txt',
};
mkdirSync(listdir, { recursive: true });
for (const [name, url] of Object.entries(LISTS)) {
  const p = join(listdir, name);
  if (existsSync(p) && Date.now() - statSync(p).mtimeMs < 86400e3) continue;
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error('HTTP ' + r.status);
    writeFileSync(p, await r.text());
  } catch (e) {
    console.error('cannot read ' + url + ': ' + e.message);
    process.exit(2);
  }
}
const files = [];
const walk = d => { for (const n of readdirSync(d)) { const p = join(d, n); statSync(p).isDirectory() ? walk(p) : files.push(relative(out, p)); } };
walk(out);
const origin = base.replace(/^(https?:\/\/[^/]+)\/.*$/, '$1/');
const apis = new Set();
for (const f of files.filter(f => /\.(js|html)$/.test(f))) for (const m of readFileSync(join(out, f), 'utf8').matchAll(/\/api\/[a-z_0-9/]+/g)) apis.add(m[0].slice(1));
const urls = [...files.map(f => base + f.split('\\').join('/')), ...[...apis].map(a => origin + a)];

const esc = s => s.replace(/[.+?{}()[\]\\|$]/g, '\\$&');
function compile(rule) {
  let p = rule, start = '', end = '';
  if (p.startsWith('||')) { start = '^[a-z]+://([^/]*\\.)?'; p = p.slice(2); } else if (p.startsWith('|')) { start = '^'; p = p.slice(1); }
  if (p.endsWith('|')) { end = '$'; p = p.slice(0, -1); }
  if (p.replace(/[*^]/g, '').length < 4) return null; // too short to be meant for a path
  const body = p.split('*').map(part => part.split('^').map(esc).join('(?:[^\\w.%-]|$)')).join('.*');
  try { return new RegExp(start + body + end, 'i'); } catch { return null; }
}
const hits = [];
for (const name of Object.keys(LISTS)) {
  for (const raw of readFileSync(join(listdir, name), 'utf8').split('\n')) {
    const r = raw.trim();
    if (!r || r.startsWith('!') || r.startsWith('[') || r.startsWith('@@') || r.includes('#')) continue;
    const i = r.lastIndexOf('$');
    const pat = i > 0 && !r.startsWith('/') ? r.slice(0, i) : r, opts = i > 0 && !r.startsWith('/') ? r.slice(i + 1) : '';
    if (/(^|,)domain=(?!~)/.test(opts) || /(^|,)(3p|third-party)(,|$)/.test(opts) || /(^|,)(image|stylesheet|font|media|popup|document|subdocument|ping|websocket)(,|$)/.test(opts) && !/script|xmlhttprequest|other/.test(opts)) continue;
    if (pat.startsWith('/') && pat.endsWith('/') && pat.length > 2) continue; // regular-expression rules: not matched here
    const rx = compile(pat);
    if (!rx) continue;
    for (const u of urls) if (rx.test(u)) hits.push(name + ': ' + r + '  ->  ' + u);
  }
}
for (const h of hits) console.log('BLOCKED ' + h);
console.log(hits.length ? hits.length + ' block rules match the site' : 'no block rule matches the ' + urls.length + ' site URLs');
process.exit(hits.length ? 1 : 0);
