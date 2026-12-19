// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/librows_check.mjs - the browser's Library View rows (web/app/librows.js, the reply of /api/libview/rows) against
// field/librows.py build() of the same frames (web/tests/ref_librows.py): the stored rows are scored in WebAssembly as the
// page does (web/app/score.js over OUT/web/app/scorewasm.js) for the readings (the fx columns), then each frame is built
// with the reference's frame, geometry and switches and the reply compared key by key both ways: numbers within 1e-9
// relative, texts and states exact. One known difference is allowed by name: the browser's reason for the missing Burst
// Registration (librows.RGD_WHY) where the native viewer says its pass has not reached the frame; and the motion entry of
// the status (librows.MOTION_TXT): the browser has no Blur Meter, so with bm on or off it gives the smear detector's
// verdict, native's bm=0 text with the Blur Meter's part cut (native's bm=1 text is its Blur Meter reading). Prints one line per
// differing reply (the first differences) and a summary with the coverage; exit 1 on a difference.
// --regions REGIONS.jsonl (ref_librows.py --regions N): librows.regions on generated boxes and geometries too.
// --gen GEN.jsonl (ref_librows.py --gen N FRAME.jsonl): the build on generated readings (the paths real frames rarely reach).
//   node web/tests/librows_check.mjs OUT [--regions REGIONS.jsonl] ROWS.jsonl LIBROWS.jsonl [ROWS.jsonl LIBROWS.jsonl ...]
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { makeScorer, scoreRows } from '../app/score.js';
import { build, mapNumbers, mergedOf, MOTION_TXT, rawWhy, regions, RGD_WHY } from '../app/librows.js';

const NATIVE_RGD = 'the registration pass has not reached this frame yet';
const args = process.argv.slice(2), ri = args.indexOf('--regions'), regFile = ri >= 0 ? args.splice(ri, 2)[1] : null;
const gi = args.indexOf('--gen'), genFile = gi >= 0 ? args.splice(gi, 2)[1] : null;
const [out, ...pairs] = args;
const create = (await import(pathToFileURL(resolve(out, 'web/app/scorewasm.js')))).default;
const sc = makeScorer(await create());
const lines = p => readFileSync(p, 'utf8').trim().split('\n').map(l => JSON.parse(l));
let swapped = 0, motion = 0;
// native's motion entry with the Blur Meter off (outs[1]: bm=0), its Blur Meter part cut: what the browser shows with bm on
// or off; the cut text must be one of the browser's three
const BM_CUT = ['Blur Meter off (Settings, Experimental); ', ' (Blur Meter off in Settings, Experimental)'];
function nativeMotion(outs) {
  const m = outs[1].status.motion, detail = BM_CUT.reduce((s, c) => s.replace(c, ''), m.detail);
  if (!Object.values(MOTION_TXT).includes(detail)) throw new Error('native motion text not mapped: ' + m.detail);
  return { short: m.short, detail };
}
function swapMotion(outs) {
  const mo = nativeMotion(outs);
  return outs.map(o => { motion++; return { ...o, status: { ...o.status, motion: mo } }; });
}
function diff(a, b, at, out) {
  if (out.length > 6) return;
  if (typeof a === 'string' && a.includes(NATIVE_RGD) && typeof b === 'string') { swapped++; a = a.replaceAll(NATIVE_RGD, RGD_WHY); }
  if (a === null || b === null || typeof a !== 'object' || typeof b !== 'object') {
    if (typeof a === 'number' && typeof b === 'number') {
      if (!(a === b || Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b)) + 1e-12)) out.push(at + ' ' + a + ' / ' + b);
    } else if (a !== b) out.push(at + ' ' + JSON.stringify(a) + ' / ' + JSON.stringify(b));
    return;
  }
  if (Array.isArray(a) !== Array.isArray(b)) { out.push(at + ' array / object'); return; }
  const ka = Object.keys(a), kb = Object.keys(b);
  for (const k of ka) if (!(k in b)) out.push(at + '.' + k + ' missing in the browser\'s');
  for (const k of kb) if (!(k in a)) out.push(at + '.' + k + ' only in the browser\'s');
  if (Array.isArray(a) && a.length !== b.length) out.push(at + ' length ' + a.length + ' / ' + b.length);
  for (const k of ka) if (k in b) diff(a[k], b[k], at + (Array.isArray(a) ? '[' + (a[k] && a[k].id ? a[k].id : k) + ']' : '.' + k), out);
}
let bad = 0, total = 0, extra = 0; // extra: differing generated replies and regions
const cover = {};
let mergedN = 0, mergedBad = 0;
const tally = t => { cover[t] = (cover[t] || 0) + 1; };
for (let k = 0; k < pairs.length; k += 2) {
  const rows = lines(pairs[k]), ref = lines(pairs[k + 1]);
  const byPath = new Map(rows.map(r => [r.path, r]));
  const tab = ref.map(x => ({ ...byPath.get(x.path), burst: x.burst }));
  scoreRows(sc, tab);
  ref.forEach((x, i) => {
    x.outs = swapMotion(x.outs);
    const fr = x.fr, row = byPath.get(x.path), fx = tab[i]._fx;
    const geom = { img: x.geom.img, crop: x.geom.crop, sensor: x.geom.sensor };
    let burst = null;
    if ('rgd_ok' in fr) {
      const peers = ref.filter(y => y.burst === x.burst).map(y => y.fr), okf = v => typeof v === 'number' && Number.isFinite(v);
      burst = { n: peers.length, reg: peers.filter(f => f.rgd_ok === 1 && okf(f.gd_z)).length, pending: peers.some(f => (f.af_mode === 'single' || f.zone_box) && !okf(f.rgd_ok)) };
    }
    if (x.merged) { // the Inspector's headline (af_viewer.merged_of; ref_librows.py since the Inspector port)
      mergedN++;
      const d = [];
      const want = JSON.parse(JSON.stringify(x.merged));
      if (want[0]) delete want[0].u_one; // the pre-v3 blur, overridden by level v3; needs stage B; not shown by the page: not ported
      diff(want, JSON.parse(JSON.stringify(mergedOf(fr, row, fx, sc))), 'merged', d);
      tally('headline=' + (x.merged[0] ? x.merged[0].model : 'none'));
      if (d.length) { bad++, mergedBad++; if (bad <= 40) console.log(x.path.split('/').pop() + ' headline: ' + d.join('; ')); }
    }
    [[true, false], [false, false], [true, true]].forEach(([bm, blind], v) => {
      total++;
      const got = { ...build({ fr, row, fx, geom, sc, bm, blind, burst, maps: mapNumbers(row, fr), whyRaw: rawWhy(fr, row, fx) }), file: x.path.split('/').pop(), mode: 'box', basis: 'af', header: 'AF box' };
      const d = [];
      diff(x.outs[v], JSON.parse(JSON.stringify(got)), '', d);
      if (v === 0) {
        tally('scorer=' + x.outs[0].scorer);
        tally('geom=' + (x.geom.crop ? 'yes' : 'none'));
        for (const r of x.outs[0].rows) if (r.group === 'term') tally(r.id + '=' + r.state);
        if (x.outs[0].scorer === 'main') tally('main.' + (x.outs[0].blur && x.outs[0].blur.total !== undefined ? 'rated' : 'unrated ' + (x.outs[0].blur || {}).level));
        const rd = x.outs[0].rows.find(r => r.id === 'rawdetail');
        if (rd && rd.weight !== undefined && rd.weight !== null) tally('rawdetail weighted');
      }
      if (d.length) { bad++; if (bad <= 40) console.log(x.path.split('/').pop() + ' bm=' + +bm + ' blind=' + +blind + ': ' + d.join('; ')); }
    });
  });
}
if (genFile) { // generated readings (ref_librows.py --gen): the build on the same features dict
  let gb = 0, gn = 0;
  const gc = {};
  for (const x of lines(genFile)) {
    const feats = { ...x.feats, ew_s: x.feats.ew_s_nan ? NaN : x.feats.ew_s, _smear: !!x.feats._smear, _raw_box: true };
    delete feats.ew_s_nan;
    const geom = { img: x.geom.img, crop: x.geom.crop, sensor: x.geom.sensor };
    x.outs = swapMotion(x.outs);
    const o0 = x.outs[0], rd = o0.rows.find(r => r.id === 'rawdetail');
    const t = (x.feats._smear ? 'smear ' : '') + (o0.scorer || 'none') + (o0.scorer === 'main' ? (o0.blur && o0.blur.total !== undefined ? ' rated' : ' unrated ' + o0.blur.level) : '') + (rd && rd.weight != null ? ' +rd' : '');
    gc[t] = (gc[t] || 0) + 1;
    [[true, false], [false, false], [true, true]].forEach(([bm, blind], v) => {
      gn++;
      const got = { ...build({ fr: x.fr, row: x.row, fx: {}, geom, sc, bm, blind, burst: null, maps: mapNumbers(x.row, x.fr), whyRaw: 'no RAW reading: test', feats }), file: x.path.split('/').pop(), mode: 'box', basis: 'af', header: 'AF box' };
      const d = [];
      diff(x.outs[v], JSON.parse(JSON.stringify(got)), '', d);
      if (d.length) { gb++; if (gb <= 10) console.log('gen ' + t + ' bm=' + +bm + ' blind=' + +blind + ': ' + d.join('; ')); }
    });
  }
  extra += gb;
  console.log('generated: ' + (gn - gb) + '/' + gn + ' replies same (' + Object.entries(gc).sort().map(([k, v]) => k + ' ' + v).join(', ') + ')');
}
if (regFile) {
  let rb = 0, rn = 0;
  const kinds = {};
  for (const c of lines(regFile)) {
    rn++;
    const d = [];
    diff(c.out, JSON.parse(JSON.stringify(regions(c.box, c.geom))), 'regions', d);
    for (const [k, v] of Object.entries(c.out)) if (v) kinds[k] = (kinds[k] || 0) + 1;
    if (d.length) { rb++; if (rb <= 10) console.log('regions ' + JSON.stringify(c.box) + ': ' + d.join('; ')); }
  }
  extra += rb;
  console.log('regions: ' + (rn - rb) + '/' + rn + ' same (areas present: ' + Object.entries(kinds).map(([k, v]) => k + ' ' + v).join(', ') + ')');
}
console.log('coverage: ' + Object.entries(cover).sort().map(([k, v]) => k + ' ' + v).join(', '));
if (mergedN) console.log('Inspector headline (merged_of): ' + (mergedN - mergedBad) + '/' + mergedN + ' same');
console.log((total - bad) + '/' + total + ' replies same' + (swapped ? '; the Burst Registration reason swapped in ' + swapped + ' texts' : '') + '; the motion entry mapped in ' + motion + ' replies');
process.exit(bad || extra ? 1 : 0);
