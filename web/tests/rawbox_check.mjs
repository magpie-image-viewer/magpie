// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/rawbox_check.mjs - the RAW Box stages of the engine (frame_check.mjs --debug --dump WEB.jsonl) against the
// native ones (ref_rawbox.py): tone gain, scoring grey, the Noise Range Floor's synthetic mosaic, its luma and toned grey,
// and the floor table, bit for bit. Exit 1 on a difference.
//   node web/tests/rawbox_check.mjs RAWBOX.jsonl WEB.jsonl
import { readFileSync } from 'node:fs';
const rd = p => readFileSync(p, 'utf8').trim().split('\n').map(l => JSON.parse(l));
const nat = rd(process.argv[2]), web = new Map(rd(process.argv[3]).map(r => [r.path, r]));
const keys = ['dbg_gain', 'dbg_grey', 'dbg_mos', 'dbg_lum', 'dbg_g', 'dbg_lut'];
const c = Object.fromEntries(keys.map(k => [k, [0, 0]]));
let over = 0, n = 0;
for (const r of nat) {
  const w = web.get(r.path);
  if (!w || r.error) { console.log('skip', r.path, r.error || 'no web row'); continue; }
  n++;
  over += r.lut_over40 > 0;
  for (const k of keys) if (k in r) { c[k][0]++; if (r[k] === w[k]) c[k][1]++; else console.log('DIFF', k, r.path.split('/').slice(-1)[0], 'iso', r.iso, String(r[k]).slice(0, 24), String(w[k]).slice(0, 24)); }
}
console.log(n, 'frames;', over, 'with a LUT entry above 40;', JSON.stringify(c));
process.exit(n && keys.every(k => c[k][0] === c[k][1]) ? 0 : 1);
