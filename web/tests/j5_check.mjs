// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/j5_check.mjs - the J5 fallback end to end in Node (node_backend.mjs): the first pass of a folder with every RAW
// reading dropped (MAGPIE_TEST_NORAW=1, as a failed RAW step), so each single-box frame measures its JPEG box in the worker's
// path (engine.js jpegBox) and is scored by J5. The stored rows' JPEG box columns must equal native's first pass with the RAW
// step left out (web/tests/ref_frame.py --noraw on the same files), and every scored single-box frame must carry model J5.
// The score itself is web/tests/score_check.py's (run it on the same REF). Exit 1 on a mismatch.
// usage: node web/tests/j5_check.mjs [--isa-tol R] OUT/web/engine FOLDER REF.jsonl
import { readFileSync } from 'node:fs';
import { basename } from 'node:path';
import { JBOX_KEYS, diffCols } from './frame_keys.mjs';

process.env.MAGPIE_TEST_NORAW = '1';
const { nodeBackend } = await import('./node_backend.mjs');
// --isa-tol R: an engine built with SIMD128 kernels against native's scalar reference (frame_check.mjs --isa-tol)
const argv = process.argv.slice(2), ii = argv.indexOf('--isa-tol'), isaTol = ii >= 0 ? Number(argv.splice(ii, 2)[1]) : 0;
const [engDir, dir, refPath] = argv;
const ref = new Map(readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l)).map(r => [basename(r.path || r.file), r]));
const { call, be, src } = await nodeBackend(engDir, dir);
const D = encodeURIComponent(src.path);
let f;
for (let i = 0; i < 6000; i++) { f = (await call('/api/folder?d=' + D)).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
if (f.state !== 'done') throw new Error('the first pass: ' + JSON.stringify(f).slice(0, 200));
const st = be.folders.get(src.path) || [...be.folders.values()][0];
let bad = 0, n = 0;
const models = {};
for (const fr of f.frames) {
  const row = st.rows.get(fr.file), r = ref.get(fr.file);
  const diff = [];
  if (!r) diff.push('no native row');
  else if (row.af_mode === 'single') {
    n++;
    models[fr.mg_model] = (models[fr.mg_model] || 0) + 1;
    const pick = Object.fromEntries(JBOX_KEYS.filter(k => k in row).map(k => [k, row[k]]));
    diff.push(...diffCols(r, pick, JBOX_KEYS, isaTol, isaTol).filter(t => !/not a compared column/.test(t)));
    if (fr.mg_model !== 'J5') diff.push('model ' + fr.mg_model + ', not J5');
  }
  if (diff.length) bad++;
  console.log(fr.file + ' ' + row.af_mode + ' ' + (diff.length ? 'FAIL\n  ' + diff.join('\n  ') : 'same') + (row.af_mode === 'single' ? ' J5 ' + fr.level + ' p ' + fr.mg_p : ''));
}
console.log(`${f.frames.length - bad}/${f.frames.length} frames as native; ${n} single-box frames, models ${JSON.stringify(models)}`);
process.exit(bad ? 1 : 0);
