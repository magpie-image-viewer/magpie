// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/score_js_check.mjs - the browser's Fusion Score (web/app/score.js over OUT/web/app/scorewasm.js, the
// WebAssembly build of web/engine/score.cpp) against the native scoring of the same rows (web/tests/ref_score.py): the
// rows are marshalled as the page does, scored in wasm (musl's libm) and the columns compared. Continuous columns within
// 1e-9 relative (libm), levels, ranks, steps, states and texts exact. One line per differing row and a summary; exit 1 on
// a difference.
//   node web/tests/score_js_check.mjs OUT ROWS.jsonl SCORE.jsonl [ROWS.jsonl SCORE.jsonl ...]
// ROWS and SCORE: ref_score.py FRAME.jsonl ROWS.jsonl > SCORE.jsonl (with --mutate for the paths no test frame reaches)
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { makeScorer, scoreRows } from '../app/score.js';

const [out, ...pairs] = process.argv.slice(2);
const create = (await import(pathToFileURL(resolve(out, 'web/app/scorewasm.js')))).default;
const sc = makeScorer(await create());
const NUM = ['mg_p', 'mg_rank', 'mg_p_lvl', 'mg_e', 'mg_uabs', 'mg_airy', 'mg_tile75', 'tg_l', 'tg_u', 'raw_a_used', 'raw_step', 'rb_sn_ref',
  'diff_neff', 'diff_sa', 'diff_dr2'];
const EXACT = ['mg_rank', 'raw_step'];
const STR = ['mg_model', 'mg_level', 'mg_box_src', 'tg_state', 'mg_why', 'mg_cap', 'diff'];
const lines = p => readFileSync(p, 'utf8').trim().split('\n').map(l => JSON.parse(l));
const close = (a, b) => (a ?? null) === (b ?? null) || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b)));
let bad = 0, total = 0, ms = [];
for (let k = 0; k < pairs.length; k += 2) {
  const rows = lines(pairs[k]), ref = lines(pairs[k + 1]).filter(r => r.kind !== 'lv');
  const byPath = new Map(rows.map(r => [r.path, r]));
  // the table in the native order (burst.analyse), with its burst ids: the scoring is what is checked, not the grouping
  const tab = ref.map(x => ({ ...byPath.get(x.path), burst: x.burst }));
  const t0 = performance.now();
  scoreRows(sc, tab);
  ms.push(performance.now() - t0);
  let nb = 0;
  ref.forEach((x, i) => {
    const r = tab[i], d = [];
    for (const c of NUM) {
      const a = x[c] ?? null, b = Number.isFinite(r[c]) ? r[c] : null;
      if (EXACT.includes(c) ? a !== b : !close(a, b)) d.push(c + ' ' + a + ' / ' + b);
    }
    for (const c of STR) if ((x[c] ?? '') !== (r[c] ?? '')) d.push(c + ' ' + JSON.stringify(x[c]) + ' / ' + JSON.stringify(r[c]));
    if (d.length) { nb++; console.log(x.path.split('/').pop() + ': ' + d.join('; ')); }
  });
  console.log(pairs[k + 1].split('/').pop() + ': ' + (ref.length - nb) + '/' + ref.length + ' rows same');
  bad += nb; total += ref.length;
}
console.log((total - bad) + '/' + total + ' rows same; scoring ' + ms.map(x => x.toFixed(1)).join(', ') + ' ms a table');
process.exit(bad ? 1 : 0);
