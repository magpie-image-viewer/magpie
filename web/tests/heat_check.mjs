// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/heat_check.mjs - the browser's heat of the algorithm rows (engine mw_heat + web/app/heat.js) against native
// field/libheat.py (web/tests/ref_heat.py), key by key, timings aside.
//
//   node web/tests/heat_check.mjs [--tol T] OUT/web/engine REF.jsonl ROWS.jsonl
//
// The engine and REF should be the scalar pair (SHARP_WASM_SIMD=OFF, SHARP_ISA=scalar): then every number is equal.
// --tol: a number may differ by T relative or one unit of its rounding (the SIMD128 engine).
import { readFileSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import * as HEAT from '../app/heat.js';

const argv = process.argv.slice(2), ti = argv.indexOf('--tol'), TOL = ti >= 0 ? Number(argv.splice(ti, 2)[1]) : 0;
const [engDir, ref, rowsFile] = argv;
const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const M = await createModule();
M.FS.mkdir('/host');
M.FS.mount(M.NODEFS, { root: '/' }, '/host');
const E = makeEngine(M);
const lines = p => readFileSync(p, 'utf8').trim().split('\n').map(l => JSON.parse(l));
const rows = new Map(lines(rowsFile).map(r => [r.path, r]));
let bad = 0, loose = 0, worst = 0;
const tally = {};
function diff(a, b, at, out) {
  if (out.length > 6) return;
  if (a === null || b === null || typeof a !== 'object' || typeof b !== 'object') {
    if (typeof a === 'number' && typeof b === 'number' && a !== b) {
      const r = Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b));
      if (TOL && (r <= TOL || Math.abs(a - b) <= 1.0001e-3)) (loose++, (worst = Math.max(worst, r)));
      else out.push(at + ' ' + a + ' / ' + b);
    } else if (a !== b) out.push(at + ' ' + JSON.stringify(a) + ' / ' + JSON.stringify(b));
    return;
  }
  if (Array.isArray(a) !== Array.isArray(b)) return out.push(at + ' array / object');
  const ks = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const k of ks) if (!(k in a) || !(k in b)) out.push(at + '.' + k + ' missing on ' + (k in a ? 'mine' : 'native'));
    else diff(a[k], b[k], at + '.' + k, out);
}
for (const x of lines(ref)) {
  const row = rows.get(x.path), t0 = performance.now();
  let got = HEAT.early(x.rid, x.path.split('/').pop());
  if (!got) {
    try {
      const box = HEAT.boxOf(row), j = E.heat('/host' + realpathSync(x.path), x.rid, { box, iso: row.iso, a: x.a ?? NaN });
      got = j.why !== undefined ? { ok: false, why: j.why } : HEAT.shape(x.rid, j);
    } catch (e) { got = { ok: false, why: e.message }; }
  }
  got = HEAT.finish(x.rid, got, t0);
  delete got.ms, delete got.total_ms;
  // a frame native decodes with rawpy (a CRX layout crxfast does not decode): no RAW in the browser, a named difference
  const rawpy = got.ok === false && /^not ported: a CRX layout/.test(got.why);
  const kind = x.rid + ' ' + (rawpy ? 'rawpy frame (not ported)' : x.out.ok ? 'map' : 'reason');
  tally[kind] = (tally[kind] || 0) + 1;
  if (rawpy) continue;
  const d = [];
  diff(got, x.out, x.rid, d);
  if (d.length) { bad++; if (bad <= 20) console.log(x.path.split('/').pop() + ' ' + d.join('; ')); }
}
const n = Object.entries(tally).filter(([k]) => !/rawpy/.test(k)).reduce((a, [, b]) => a + b, 0);
console.log((n - bad) + '/' + n + ' heats same (' + Object.entries(tally).sort().map(([k, v]) => k + ' ' + v).join(', ') + ')' + (TOL ? '; ' + loose + ' numbers within ' + TOL + ' relative or a rounding unit (worst ' + worst.toExponential(2) + ')' : ''));
process.exit(bad ? 1 : 0);
