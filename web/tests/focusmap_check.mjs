// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/focusmap_check.mjs - GET /api/focusmap of the browser backend (web/app/focusmap.js and the engine's
// mw_focusmap, the frame shared by bands over the engine pool) against the native replies ref_focusmap.py recorded, key
// by key: the grid, every chunk's p, es_c and tiles, the summary features, the AF box, and on a frame without an AF box
// the Stack Map. Not compared (named): reason (the library's path natively), decode_ms and measure_ms (timings).
//   node web/tests/focusmap_check.mjs OUT/web/engine FOCUSMAP.jsonl DIR [--tol T] [--size N] [--chunk-off PX]
// --tol: relative tolerance of the measured numbers (0, exact, for a SHARP_WASM_SIMD=OFF build against native
// SHARP_ISA=scalar; 2e-4 for a SIMD128 build); --size: the engine pool size the bands are cut for (default 3);
// --chunk-off: a negative control, ask every map with the native chunk plus PX (must fail).
import { readFileSync } from 'node:fs';
import { nodeBackend } from './node_backend.mjs';
import { stackOf, burstRows } from '../app/focusmap.js';

const args = process.argv.slice(2), opt = (k, d) => { const i = args.indexOf(k); return i < 0 ? d : Number(args[i + 1]); };
const tol = opt('--tol', 0), size = opt('--size', 3), off = opt('--chunk-off', 0);
const SKIP = new Set(['reason', 'decode_ms', 'measure_ms']);
// --gen STACKGEN.jsonl (ref_focusmap.py --gen): af_viewer.stack_of on generated bursts and maps against stackOf, exact
if (args[0] === '--gen') {
  const lines = readFileSync(args[1], 'utf8').trim().split('\n').map(l => JSON.parse(l));
  let same = 0, n = { ok: 0, none: 0, error: 0 };
  const bad = [];
  for (const c of lines) {
    const me = c.frames.find(f => f.file === c.file), rows = burstRows(c.frames, me), maps = rows.map(f => c.maps[f.file]);
    let st;
    try { st = stackOf(rows, maps, rows.indexOf(me)); } catch (e) { st = { error: e.name + ': ' + e.message }; }
    const want = c.stack;
    n[want === null ? 'none' : want.error ? 'error' : 'ok']++;
    const out = [];
    if (want === null || st === null) { if (want !== st) out.push(JSON.stringify(st).slice(0, 80) + ' / ' + JSON.stringify(want).slice(0, 80)); }
    else cmp(st, want, '', out, (a, b) => a === b || (a === null && b === null));
    if (out.length) bad.push(c.file + ': ' + out.slice(0, 3).join('; '));
    else same++;
  }
  console.log(`${same}/${lines.length} generated Stack Maps as af_viewer.stack_of (${n.ok} maps, ${n.none} none, ${n.error} errors)`);
  for (const b of bad.slice(0, 10)) console.log('FAIL ' + b);
  process.exit(bad.length ? 1 : 0);
}
const [engDir, refPath, dir] = args;
const { src, call } = await nodeBackend(engDir, dir, { size });
const D = encodeURIComponent(src.path);
let f;
for (let i = 0; i < 12000; i++) { f = (await call('/api/folder?d=' + D)).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
if (f.state !== 'done') { console.log('FAIL folder pass: ' + f.state); process.exit(1); }

const near = (a, b) => a === b || (a === null && b === null) || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= tol * Math.max(Math.abs(a), Math.abs(b)));
// stack numbers are rounded to 4 decimals natively: with a tolerance a rounding step may differ by one unit
const nearStack = (a, b) => near(a, b) || (tol > 0 && typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= 1.0001e-4);
function cmp(a, b, path, out, eq) {
  if (Array.isArray(b)) {
    if (!Array.isArray(a) || a.length !== b.length) return out.push(path + ' length ' + (a && a.length) + ' / ' + b.length);
    b.forEach((v, i) => cmp(a[i], v, path + '[' + i + ']', out, eq));
  } else if (b && typeof b === 'object') {
    if (!a || typeof a !== 'object') return out.push(path + ' ' + JSON.stringify(a) + ' / object');
    const ka = Object.keys(a).filter(k => !SKIP.has(k)).sort().join(','), kb = Object.keys(b).filter(k => !SKIP.has(k)).sort().join(',');
    if (ka !== kb) out.push(path + ' keys ' + ka + ' / ' + kb);
    for (const k of Object.keys(b)) if (!SKIP.has(k)) cmp(a[k], b[k], path ? path + '.' + k : k, out, k === 'stack' || path.startsWith('stack') ? nearStack : eq);
  } else if (!eq(a, b)) out.push(path + ' ' + JSON.stringify(a) + ' / ' + JSON.stringify(b));
}

const lines = readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l));
let same = 0, stacks = 0, chunks = 0, ms = 0;
const bad = [];
for (const { file, reply } of lines) {
  const q = '/api/focusmap?p=' + encodeURIComponent(src.path + '/' + file) + (off ? '&chunk=' + (reply.chunk + off) : '');
  const t0 = performance.now(), r = await call(q);
  ms += performance.now() - t0;
  const out = [];
  if (r.status !== 200 || !r.j) out.push('status ' + r.status);
  else cmp(r.j, reply, '', out, near);
  if (reply.stack) stacks++;
  chunks += (reply.p || []).length;
  if (out.length) bad.push(file + ': ' + out.slice(0, 4).join('; ') + (out.length > 4 ? ' (+' + (out.length - 4) + ')' : ''));
  else same++;
  console.log(file + (out.length ? ' DIFFER ' + out.slice(0, 3).join('; ') : ' same') + (reply.stack ? ' (Stack Map)' : ''));
}
console.log(`${same}/${lines.length} focus maps as native (${chunks} chunks, ${stacks} with a Stack Map, tolerance ${tol}, ${size} bands), ${Math.round(ms / Math.max(1, lines.length))} ms a frame on one thread`);
for (const b of bad.slice(0, 10)) console.log('FAIL ' + b);
process.exit(bad.length ? 1 : 0);
