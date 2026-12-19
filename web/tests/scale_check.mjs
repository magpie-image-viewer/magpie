// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/scale_check.mjs - the Blur scale numbers of the browser (web/app/blurscale.js, optics.js) against native
// (web/tests/ref_scale.py): the panel's JSON (swatch URLs aside) and the ratings columns of every frame of the fixture
// folders under five settings, blind and not; the optics of 4000 generated rows (every double exact); the reference
// choice, your reference per burst and the pins rule of 3000 generated folders. Prints the branches it saw.
//   node web/tests/scale_check.mjs --real REF.json FOLDER_JSON [...REF.json FOLDER_JSON]
//   node web/tests/scale_check.mjs --gen GEN.json
//   node web/tests/scale_check.mjs --api OUT/web/engine DIR REF.json FOLDER_JSON   # the routes through backend.js on DIR
import { readFileSync } from 'node:fs';
import * as B from '../app/blurscale.js';
import { nodeBackend } from './node_backend.mjs';

let bad = 0;
const ok = (cond, what) => { if (!cond) { bad++; console.log('FAIL ' + what); } else console.log('ok   ' + what); };
const canon = v => (Array.isArray(v) ? v.map(canon) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map(k => [k, canon(v[k])])) : v);
const J = v => JSON.stringify(canon(v));
const count = (m, k) => m.set(k, (m.get(k) || 0) + 1);
const show = m => [...m].sort((a, b) => b[1] - a[1]).map(([k, n]) => k + ' ' + n).join('; ');
const fromJ = v => (v === 'inf' ? Infinity : v === '-inf' ? -Infinity : v === null ? NaN : v);
const filesOf = o => new Map(Object.entries(o).map(([n, [size, mt]]) => [n, { size, lastModified: mt * 1000 }]));

const [mode, ...args] = process.argv.slice(2);
if (mode === '--real') {
  for (let a = 0; a < args.length; a += 2) {
    const ref = JSON.parse(readFileSync(args[a], 'utf8')), frames = JSON.parse(readFileSync(args[a + 1], 'utf8')).frames;
    const d = ref.d, fmap = new Map(frames.map(f => [f.file, f])), files = filesOf(ref.files);
    const br = new Map();
    for (const sc of ref.scenarios) {
      const cfg = B.settings(sc.cfg), rated = B.sharpRated(new Map(Object.entries(sc.rows)), d, files);
      const diffs = [];
      let n = 0;
      for (const f of frames) {
        const want = sc.out[f.file];
        for (const b of [0, 1]) {
          const size = want['info' + b].size, inf = B.info(d, frames, fmap, f.file, !!b, size, cfg, rated);
          for (const g of inf.grades) delete g.swatch;
          const rec = B.record(d, frames, fmap, f.file, !!b, cfg, rated);
          n++;
          if (J(inf) !== J(want['info' + b])) diffs.push(f.file + ' info' + b + ': ' + firstDiff(inf, want['info' + b]));
          if (J(rec) !== J(want['rec' + b])) diffs.push(f.file + ' rec' + b + ': ' + firstDiff(rec, want['rec' + b]));
          const o = inf.optics;
          count(br, 'reason ' + (o.reason || '(miss shown)'));
          count(br, 'ref ' + inf.ref.kind + ' ' + inf.ref.why.replace(/\(p [\d.]+\)/, '(p ..)') + (inf.ref.kind === 'crop' && inf.ref.file === null ? ' [masked]' : ''));
          if (o.miss && o.miss.some(x => x[1] === 'inf')) count(br, 'back inf');
          if (o.diffraction) count(br, 'diffraction');
          count(br, 'fd_src ' + (o.fd_src || '-'));
          count(br, 'pitch ' + (inf.pitch_um === null ? 'none' : 'yes'));
        }
      }
      ok(!diffs.length, args[a].split('/').pop() + ' ' + sc.name + ': ' + n + ' panels and rating columns as native (' + rated.size + ' rated Sharp)' + (diffs.length ? ': ' + diffs.length + ' differ, ' + diffs.slice(0, 4).join(' | ') : ''));
    }
    console.log('     branches: ' + show(br));
  }
} else if (mode === '--gen') {
  const ref = JSON.parse(readFileSync(args[0], 'utf8'));
  {
    const diffs = [], br = new Map();
    for (const c of ref.optics) {
      const [pitch, psrc] = B.pitchOf(c.fr), op = B.optics(c.fr, B.LIMITS_PX, pitch);
      const snap = B.snapshot(B.LIMITS_PX, pitch, psrc, op, 'pattern:star');
      const raw = {
        pitch, psrc, airy: op.airy_px, eff: op.eff_px, fd_mm: op.fd_mm, miss: op.miss, reason: op.reason, fd_src: op.fd_src,
        mag: op.mag === null ? NaN : op.mag, n_eff: op.n_eff === null ? NaN : op.n_eff, diffraction: op.diffraction,
      };
      const w = c.raw, eq = (x, y) => Object.is(x, fromJ(y)) || (Number.isNaN(x) && Number.isNaN(fromJ(y)));
      const same = eq(raw.pitch, w.pitch) && raw.psrc === w.psrc && eq(raw.airy, w.airy) && raw.eff.every((x, i) => eq(x, w.eff[i])) &&
        eq(raw.fd_mm, w.fd_mm) && raw.reason === w.reason && raw.fd_src === w.fd_src && eq(raw.mag, w.mag) && eq(raw.n_eff, w.n_eff) &&
        raw.diffraction === w.diffraction && (raw.miss === null ? w.miss === null : !!w.miss && raw.miss.every((m, i) => eq(m[0], w.miss[i][0]) && eq(m[1], w.miss[i][1])));
      if (!same) diffs.push(J(c.fr) + ' -> ' + J({ ...raw, miss: raw.miss && raw.miss.map(m => m.map(String)) }) + ' / ' + J(w));
      if (J(snap) !== J(c.snap)) diffs.push('snapshot ' + J(c.fr) + ': ' + firstDiff(snap, c.snap));
      count(br, op.reason || 'miss');
      if (op.miss && op.miss.some(m => m[1] === Infinity)) count(br, 'back inf');
      if (op.diffraction) count(br, 'diffraction');
    }
    ok(!diffs.length, ref.optics.length + ' generated rows: pitch, Airy, limits, focus miss (every double) and the rating columns as native' + (diffs.length ? ': ' + diffs.length + ' differ, ' + diffs.slice(0, 3).join(' | ') : ''));
    console.log('     branches: ' + show(br));
  }
  {
    const diffs = [], br = new Map();
    for (const c of ref.choose) {
      const fmap = new Map(c.frames.map(f => [f.file, f])), cfg = B.settings(c.cfg);
      const files = new Map(Object.entries(c.sizes).map(([n, s]) => [n, { size: s, lastModified: 100000 }]));
      const rated = B.sharpRated(new Map(Object.entries(c.rows)), c.d, files);
      const r = B.choose(c.d, c.frames, fmap, c.name, c.blind, cfg, rated), pin = B.pinFor(cfg.override, c.d, fmap, c.name);
      const nov = B.setPin(cfg.override, c.d, fmap, c.post.p, c.post.cur);
      if (J(r) !== J(c.ref)) diffs.push('choose ' + c.name + ': ' + J(r) + ' / ' + J(c.ref));
      if (pin !== c.pin) diffs.push('pin_for ' + c.name + ': ' + pin + ' / ' + c.pin);
      if (J(nov) !== J(c.post.override)) diffs.push('pins rule: ' + J(nov) + ' / ' + J(c.post.override));
      count(br, r.why.replace(/\(p [\d.]+\)/, '(p ..)'));
    }
    ok(!diffs.length, ref.choose.length + ' generated folders: the reference choice, your reference per burst and the pins rule as native' + (diffs.length ? ': ' + diffs.length + ' differ, ' + diffs.slice(0, 3).join(' | ') : ''));
    console.log('     branches: ' + show(br));
  }
} else if (mode === '--api') {
  const [engDir, dir, refPath, fxPath] = args, ref = JSON.parse(readFileSync(refPath, 'utf8')), frames = JSON.parse(readFileSync(fxPath, 'utf8')).frames;
  const { src, be, call } = await nodeBackend(engDir, dir), D = src.path, nd = ref.d, enc = encodeURIComponent;
  let f;
  for (let i = 0; i < 6000; i++) { f = (await call('/api/folder?d=' + enc(D))).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
  ok(f.state === 'done', 'folder pass done');
  const fmap0 = new Map(frames.map(x => [x.file, x]));
  const mapP = s => (typeof s === 'string' && (s === nd || s.startsWith(nd + '/') || s.startsWith(nd + '-other/')) ? D + s.slice(nd.length) : s);
  const mapAll = v => (Array.isArray(v) ? v.map(mapAll) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [mapP(k), mapAll(x)])) : mapP(v));
  const bucket = be.bucket(D);
  // frames whose browser row has another level than native: the two-tile frames (EOS R, RP, M6 Mark II) the browser
  // leaves unrated (owner, 2026-12-19). A reply that differs only because one of them is or would be the reference is
  // counted apart
  const st = be.folders.get(D), web = new Map(be.grouped(st, await be.scorer).frames.map(x => [x.file, x]));
  const X = new Set(frames.filter(x => (web.get(x.file) || {}).level !== x.level).map(x => x.file));
  const XB = new Set(frames.filter(x => X.has(x.file)).map(x => x.burst ?? null)); // a masked reference (blind) names no file: its burst
  console.log('     rows with another level than native: ' + ([...X].join(', ') || 'none'));
  for (const sc of ref.scenarios) {
    await be.ratings.cur.clear?.();
    for (const r of Object.values(sc.rows)) await be.ratings.add({ ...r, path: bucket + '/' + r.path.slice(r.path.lastIndexOf('/') + 1) });
    be.scalePrefs.set(mapAll(sc.cfg));
    const diffs = [], viaX = [];
    let n = 0;
    for (const fr of frames) for (const b of [0, 1]) {
      const want = mapAll(sc.out[fr.file]['info' + b]), r = await call('/api/scale?p=' + enc(D + '/' + fr.file) + '&s=' + want.size + '&blind=' + b);
      if (r.status !== 200) { diffs.push(fr.file + ' ' + r.status); continue; }
      for (const g of r.j.grades) delete g.swatch;
      n++;
      if (J(r.j) === J(want)) continue;
      const only = J({ ...r.j, ref: null }) === J({ ...want, ref: null }), base = p => (p || '').split('/').pop();
      if (only && (X.has(fr.file) || X.has(r.j.ref.file || base(r.j.ref.path)) || X.has(want.ref.file || base(want.ref.path)) || XB.has(fr.burst ?? null))) viaX.push(fr.file);
      else diffs.push(fr.file + ' blind ' + b + ': ' + firstDiff(r.j, want));
    }
    ok(!diffs.length, 'GET /api/scale, ' + sc.name + ': ' + (n - viaX.length) + ' replies as native' + (viaX.length ? ', ' + viaX.length + ' differ only in the reference, through the rows above' : '') + (diffs.length ? '; ' + diffs.length + ' differ otherwise: ' + diffs.slice(0, 3).join(' | ') : ''));
  }
  // the routes
  await be.ratings.cur.clear?.();
  be.scalePrefs.set(null);
  const P = n => D + '/' + n, use = frames.filter(x => x.af_mode === 'single' && x.af_boxes && !x.error && x.burst !== null && x.burst !== undefined);
  ok(J((await call('/api/scale/config')).j) === J({ source: 'auto', pattern: 'star', noise: 'matched' }), 'GET /api/scale/config: the defaults');
  let r = await call('/api/scale/config', { source: 'pattern', pattern: 'text', noise: 'clean' });
  ok(r.status === 200 && J(r.j) === J({ ok: true, source: 'pattern', pattern: 'text', noise: 'clean' }) && J((await call('/api/scale/config')).j) === J({ source: 'pattern', pattern: 'text', noise: 'clean' }), 'POST /api/scale/config keeps source, pattern and noise');
  ok((await call('/api/scale/config', { pattern: 'nope' })).status === 400 && (await call('/api/scale/config', { source: '' })).status === 400 && (await call('/api/scale/config', { noise: 'loud' })).status === 400, 'a bad source, pattern or noise: 400');
  await call('/api/scale/config', { source: 'auto' });
  const a = use[0], same = use.find(x => x !== a && x.burst === a.burst);
  r = await call('/api/scale/ref', { d: D, p: P(a.file) });
  const i1 = (await call('/api/scale?p=' + enc(P(a.file)) + '&s=96&blind=0')).j;
  ok(r.status === 200 && J(r.j) === J({ ok: true, ref: a.file }) && i1.override === a.file && i1.ref.why === 'your choice for this burst' && i1.source === 'auto', 'POST /api/scale/ref: ' + a.file + ' is the reference of its burst (' + i1.ref.why + ')');
  if (same) {
    await call('/api/scale/ref', { d: D, p: P(same.file) });
    const ov = be.scalePrefs.get().override[D];
    ok(J(ov) === J([P(same.file)]), 'a second choice in the same burst replaces the first (' + J(ov && ov.map(x => x.split('/').pop())) + ')');
  }
  r = await call('/api/scale/ref', { d: D, p: '', cur: P(a.file) });
  ok(r.status === 200 && J(r.j) === J({ ok: true, ref: null }) && !(D in be.scalePrefs.get().override) && (await call('/api/scale?p=' + enc(P(a.file)) + '&s=96&blind=0')).j.override === null, 'p empty with cur: back to automatic, the folder leaves the settings');
  ok((await call('/api/scale/ref', { d: D + '-x', p: P(a.file) })).status === 400 && (await call('/api/scale/ref', { d: D, p: '/elsewhere/x.CR3' })).status === 400 && (await call('/api/scale/ref', { d: D })).status === 400 && (await be.handle({ method: 'POST', url: '/api/scale/ref', body: '{' })).status === 400, 'POST /api/scale/ref: another folder, a file not here, no frame, bad JSON: 400');
  const sz = async s => (await call('/api/scale?p=' + enc(P(a.file)) + '&s=' + s)).status;
  ok((await sz(31)) === 400 && (await sz(257)) === 400 && (await sz('x')) === 400 && (await sz(32)) === 200 && (await sz(256)) === 200 && (await call('/api/scale?p=' + enc(P(a.file)))).j.size === 96, 'size: 32 to 256, 96 by default, else 400');
  ok((await call('/api/scale?p=' + enc('/elsewhere/x.CR3'))).status === 403 && (await call('/api/scale?p=' + enc(P('nope.CR3')))).status === 403, 'a frame not in an open folder: 403');
  { const r = await call('/api/scale/swatch?ref=pattern:star&s=96&d=1'); ok(r.status === 200 && r.headers['Content-Type'] === 'image/png', 'the swatches are served (PNG; their pixels: swatch_check.mjs)'); }
} else {
  console.log('usage: --real REF.json FOLDER_JSON ... | --gen GEN.json');
  process.exit(2);
}

function firstDiff(a, b, path = '') {
  if (J(a) === J(b)) return '';
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) if (J(a[k]) !== J(b[k])) return firstDiff(a[k], b[k], path + '.' + k);
  }
  return (path || '.') + ' ' + JSON.stringify(a) + ' / ' + JSON.stringify(b);
}

console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
