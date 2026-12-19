// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/debugpkg_check.mjs - the Debug package (/api/debug/package, web/app/debugpkg.js) of every frame of a folder
// in Node (node_backend.mjs: the engine module of a built site, the folder read in place), written as OUTDIR/<file>.zip
// with its headers in OUTDIR/<file>.hdr.json, plus the route's refusals (outside the roots, blind). Node has no JPEG
// encoder, so images/preview.jpg is a gap here (page_check makes one in Chrome). Compare with native's packages with
// web/tests/debugpkg_compare.py.
//   node web/tests/debugpkg_check.mjs OUT/web/engine FOLDER OUTDIR
import { mkdirSync, writeFileSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { nodeBackend } from './node_backend.mjs';

const [engDir, dir, outDir] = process.argv.slice(2);
globalThis.MAGPIE_BUILDINFO = (await import(pathToFileURL(resolve(engDir, '../app/buildinfo.js')))).default;
const { src, call, be, E } = await nodeBackend(engDir, dir);
mkdirSync(outDir, { recursive: true });
let bad = 0;
// the members of a stored zip: {name, off (of the data), size} from its central directory
function members(b) {
  const dv = new DataView(b.buffer, b.byteOffset, b.byteLength), out = [];
  let e = b.length - 22;
  while (e >= 0 && dv.getUint32(e, true) !== 0x06054b50) e--;
  let p = dv.getUint32(e + 16, true), n = dv.getUint16(e + 10, true);
  for (let i = 0; i < n; i++) {
    const nl = dv.getUint16(p + 28, true), xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true), lo = dv.getUint32(p + 42, true);
    const name = Buffer.from(b.subarray(p + 46, p + 46 + nl)).toString('utf8'), size = dv.getUint32(p + 24, true);
    out.push({ name, size, off: lo + 30 + dv.getUint16(lo + 26, true) + dv.getUint16(lo + 28, true) });
    p += 46 + nl + xl + cl;
  }
  return out;
}
const ok = (c, what) => { console.log((c ? 'ok   ' : 'FAIL ') + what); if (!c) bad++; };
const D = encodeURIComponent(src.path);
let f;
for (let i = 0; i < 6000; i++) { f = (await call('/api/folder?d=' + D)).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
ok(f.state === 'done', 'the first pass ends: ' + f.state);
const get = async url => be.handle({ method: 'GET', url });
const outside = await get('/api/debug/package?p=' + encodeURIComponent('/elsewhere/x.CR3'));
ok(outside.status === 403, 'a file outside the roots is refused (403): ' + outside.status);
const first = f.frames[0].file;
const blind = await get('/api/debug/package?p=' + encodeURIComponent(src.path + '/' + first) + '&blind=1');
ok(blind.status === 403 && /blind/.test(blind.body), 'a blind query is refused (403): ' + blind.status + ' ' + blind.body);
for (const fr of f.frames) {
  const t0 = performance.now(), r = await get('/api/debug/package?p=' + encodeURIComponent(src.path + '/' + fr.file));
  if (r.status !== 200) { ok(false, fr.file + ': status ' + r.status + ' ' + r.body); continue; }
  const buf = new Uint8Array(await r.body.arrayBuffer());
  writeFileSync(resolve(outDir, fr.file + '.zip'), buf);
  // privacy by content: no value of the frame's serial, owner or GPS tags in any member but the CR3 (the zip is read
  // from its central directory; every member is stored)
  const m = E.meta('/host' + realpathSync(resolve(dir, fr.file))).meta || {};
  const secrets = Object.entries(m).filter(([k, v]) => /serial|owner|gps|artist|copyright|author/i.test(k) && String(v).trim().length >= 4).map(([, v]) => String(v).trim());
  const leaks = [];
  for (const e of members(buf)) {
    if (e.name.startsWith('raw/')) continue;
    const t = Buffer.from(buf.subarray(e.off, e.off + e.size)).toString('latin1');
    for (const s of secrets) if (t.includes(s)) leaks.push(e.name);
  }
  ok(!leaks.length, `${fr.file}: no serial, owner or GPS value (${secrets.length} of them) outside raw/` + (leaks.length ? ': found in ' + [...new Set(leaks)].join(', ') : ''));
  writeFileSync(resolve(outDir, fr.file + '.hdr.json'), JSON.stringify(r.headers));
  ok(/^magpie-debug-[0-9a-f]{16}\.zip$/.test(r.headers['X-Debug-Name']) && r.headers['Content-Type'] === 'application/zip',
    `${fr.file}: ${r.headers['X-Debug-Name']}, ${(buf.length / 1e6).toFixed(1)} MB, ${r.headers['X-Debug-Gaps']} gaps, ${Math.round(performance.now() - t0)} ms`);
}
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
