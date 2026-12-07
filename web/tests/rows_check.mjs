// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/rows_check.mjs - frame rows and burst summaries of web/app (rows.js, bursts.js) against a native
// /api/folder reply of the same folder. usage: node web/tests/rows_check.mjs FOLDER.json REF.jsonl DIR
// REF.jsonl: web/tests/ref_engine.py on the folder's files (the metadata the rows are built from).
import { readFileSync, openSync, readSync, closeSync } from 'node:fs';
import { basename } from 'node:path';
import { frameRow } from '../app/rows.js';
import { group, summarise } from '../app/bursts.js';
import { readHead, fullJpegSpan, jpegSize } from '../engine/cr3.js';

const [folderPath, refPath, dir] = process.argv.slice(2);
const native = JSON.parse(readFileSync(folderPath, 'utf8'));
const refs = readFileSync(refPath, 'utf8').trim().split('\n').slice(1).map(l => JSON.parse(l.replace(/\bNaN\b/g, 'null')));
const reader = p => async (off, n) => { const fd = openSync(p, 'r'), b = Buffer.alloc(n); const k = readSync(fd, b, 0, n, off); closeSync(fd); return new Uint8Array(b.buffer, b.byteOffset, k); };
const rows = [];
for (const r of refs.filter(r => r.file.startsWith(dir + '/'))) {
  const rd = reader(r.file), { head, moov } = await readHead(rd), s = fullJpegSpan(head, moov);
  const [W, H] = jpegSize(await rd(s.offset, Math.min(s.size, 262144)));
  rows.push(frameRow(basename(r.file), r.meta, W, H));
}
const web = group(rows, dir), sums = summarise(web);
const norm = v => (typeof v === 'number' && !isFinite(v) ? null : v);
const eq = (a, b) => JSON.stringify(norm(a)) === JSON.stringify(norm(b)) || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b)));
let bad = 0, checked = new Set();
for (const w of web) {
  const n = native.frames.find(f => f.file === w.file);
  if (!n) { console.log(w.file, 'FAIL not in the native reply'); bad++; continue; }
  const diff = Object.keys(w).filter(k => !k.startsWith('_') && k in n && (checked.add(k), !eq(w[k], n[k])));
  const extra = Object.keys(w).filter(k => !k.startsWith('_') && !(k in n));
  if (diff.length || extra.length) bad++, console.log(w.file, 'FAIL', diff.map(k => `${k}: web ${JSON.stringify(w[k])} native ${JSON.stringify(n[k])}`).join('; '), extra.length ? 'not native keys: ' + extra : '');
}
const order = JSON.stringify(web.map(w => w.file)) === JSON.stringify(native.frames.map(f => f.file));
if (!order) bad++, console.log('FAIL frame order differs');
for (const s of sums) {
  const n = native.bursts.find(b => b.burst === s.burst);
  const diff = Object.keys(s).filter(k => !eq(s[k], n?.[k]));
  if (diff.length) bad++, console.log('burst', s.burst, 'FAIL', diff.map(k => `${k}: web ${JSON.stringify(s[k])} native ${JSON.stringify(n?.[k])}`).join('; '));
}
const missing = Object.keys(native.frames[0]).filter(k => !checked.has(k));
console.log(`${web.length} frames, ${sums.length} bursts (native ${native.bursts.length}), ${checked.size} row keys compared, ${bad} mismatches`);
console.log('native row keys the browser does not produce yet:', missing.length);
process.exit(bad ? 1 : 0);
