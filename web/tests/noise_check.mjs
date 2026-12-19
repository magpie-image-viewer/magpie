// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/noise_check.mjs - the browser's matched noise (web/app/noise.js) against the native one (field/blurscale.py,
// web/tests/ref_noise.py).
//
//   node web/tests/noise_check.mjs ENGDIR REF            the noise model of every reference frame, fed two ways:
//                                                         native's RGB region (rgb) and native's YCbCr planes (y); the
//                                                         noisy swatches with native's white noise, crop and models fed
//                                                         in (and with this port's models); the generator's statistics
//   node web/tests/noise_check.mjs --api ENGDIR DIR REF FOLDER_JSON
//                                                         the backend (node_backend.mjs) on folder DIR: each frame's
//                                                         fa_sn and level against native's row (FOLDER_JSON), its noise model (the engine's
//                                                         decode and kernels) against native's, and /api/scale/swatch
//                                                         with n= against native's lin and models with this port's
//                                                         white noise of the frame's signature
//
// ENGDIR: a built web/engine (crxweb.js, engine.js) for the C kernels. Pass rules (eagle, 2026-12-19): with Y fed the
// kernels, block values, quantiles, masks, own, xs and the picked tiles are exact; with RGB fed a mask may differ only
// through a counted 1-ulp YCbCr difference (this port's YCbCr is numpy's to the bit, so none is allowed: a difference
// fails); sig, c and psd within 1e-4 relative; noisy swatches max 1, mean 0.02.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import * as NZ from '../app/noise.js';
import * as SW from '../app/swatch.js';

const argv = process.argv.slice(2), api = argv[0] === '--api' ? argv.shift() : null;
const engDir = argv[0], dir = api ? argv[1] : null, ref = api ? argv[2] : argv[1];
if (!engDir || !ref || (api && !argv[3])) throw new Error('usage: noise_check.mjs ENGDIR REF | --api ENGDIR DIR REF FOLDER_JSON');
const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const E = makeEngine(await createModule());
const K = { localRange: E.localRange, gblur: E.gblur };
const idx = JSON.parse(readFileSync(ref + '.json', 'utf8')), bin = readFileSync(ref + '.bin');
const get = ([o, n], T = Uint8Array) => new T(bin.buffer.slice(bin.byteOffset + o, bin.byteOffset + o + n));
let fails = 0;
const fail = (...a) => { fails++; if (fails < 60) console.log('FAIL', ...a); };
const diffCount = (a, b) => { let n = 0; for (let i = 0; i < a.length; i++) if (a[i] !== b[i] && !(Number.isNaN(a[i]) && Number.isNaN(b[i]))) n++; return a.length === b.length ? n : -1; };
const maxRel = (a, b, floor = 0) => { let m = 0; for (let i = 0; i < a.length; i++) m = Math.max(m, Math.abs(a[i] - b[i]) / Math.max(Math.abs(b[i]), floor, 1e-300)); return m; };
const relOf = (m, nm) => {
  const np_ = get(nm.psd, Float32Array), mp = m.psd.reduce((a, b) => a + b, 0) / m.psd.length;
  return Math.max(maxRel(m.sig, nm.sig), Math.abs(m.c - nm.c) / nm.c, maxRel(m.psd, np_, 1e-3 * mp));
};
const snOf = v => { const x = v == null || v === '' ? NaN : Number(v); return Number.isFinite(x) && x > 0 ? x : null; };

if (api) {
  const { nodeBackend } = await import('./node_backend.mjs');
  const { inflateSync } = await import('node:zlib');
  const nb = await nodeBackend(engDir, dir), call = nb.call, D = nb.src.path;
  let f;
  for (let i = 0; i < 12000; i++) { f = (await call('/api/folder?d=' + encodeURIComponent(D))).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
  if (f.state !== 'done') fail('folder pass not done: ' + f.state);
  const rows = Object.fromEntries(f.frames.map(r => [r.file, r]));
  const nf = JSON.parse(readFileSync(argv[3], 'utf8')), nrows = Object.fromEntries((nf.frames || nf).map(r => [r.file, r]));
  const cnt = { frames: 0, fa_sn_same: 0, two_tile: [], models: 0, none: 0, swatches: 0, max: 0, mean: 0, grain: 0 };
  let worst = 0;
  const nat = {};
  for (const e of idx.frames) {
    if (e.error) continue;
    cnt.frames++;
    const r = rows[e.file];
    if (!r) { fail(e.file, 'not in the folder reply'); continue; }
    const a = snOf(r.fa_sn), b = snOf(e.fa_sn), nr = nrows[e.file] || {};
    // a two-tile frame (EOS R, RP, M6 Mark II) the browser leaves unrated (owner, 2026-12-19): no fa_sn, so its model
    // takes the own estimate, as native does for a frame without one; counted apart, checked against that
    const tt = a === null && b !== null && r.level !== nr.level;
    if (a === b) cnt.fa_sn_same++;
    else if (tt) cnt.two_tile.push(e.file);
    else fail(e.file, 'fa_sn', r.fa_sn, 'native', e.fa_sn);
    const m = await nb.be.noiseOf(await nb.be.scaleOf(D + '/' + e.file));
    if (e.none) { if (m) fail(e.file, 'native has no model, the backend has one'); else cnt.none++; continue; }
    if (!m) { fail(e.file, 'no model from the backend'); continue; }
    nat[e.file] = { ...e.model, psd: get(e.model.psd, Float32Array) };
    if (tt) nat[e.file] = { ...nat[e.file], sn: e.own, sig: e.model.sig.map(v => (v * e.own) / e.model.sn) };
    if (diffCount(m.xs, e.model.xs) || m.sn !== nat[e.file].sn) fail(e.file, 'xs or sn', m.xs, e.model.xs, m.sn, nat[e.file].sn);
    const rr = relOf(m, { ...e.model, sig: nat[e.file].sig });
    worst = Math.max(worst, rr);
    if (rr > 1e-4) fail(e.file, 'sig/c/psd rel', rr);
    cnt.models++;
  }
  const unpng = (b, size) => {
    b = Buffer.from(b);
    let o = 8; const idat = [];
    while (o < b.length) { const n = b.readUInt32BE(o), t = b.toString('latin1', o + 4, o + 8); if (t === 'IDAT') idat.push(b.subarray(o + 8, o + 8 + n)); o += 12 + n; }
    const raw = inflateSync(Buffer.concat(idat)), out = new Uint8Array(size * size * 3);
    for (let y = 0; y < size; y++) out.set(raw.subarray(y * (size * 3 + 1) + 1, (y + 1) * (size * 3 + 1)), y * size * 3);
    return out;
  };
  for (const s of idx.swatches.filter(s => s.size !== 256 && s.lin)) {
    const t = nat[s.target], rm = s.ref_has_model ? nat[s.ref] : null;
    if (!t) continue;
    const ts = D + '/' + s.target + ':' + f.fv[s.target], white = NZ.whiteNoise(s.size, await NZ.seedOf(ts)), lin = get(s.lin, Float32Array), n = s.size + 32;
    for (const d of Object.keys(s.crop).slice(0, 4).concat(['pattern'])) {
      const pat = d === 'pattern', dd = pat ? 2.25 : Number(d), ref = pat ? 'pattern:star' : D + '/' + s.ref;
      const q = `/api/scale/swatch?ref=${encodeURIComponent(ref)}&s=${s.size}&d=${dd}&n=${encodeURIComponent(D + '/' + s.target)}`, r = await call(q);
      if (r.status !== 200) { fail(q, r.status, r.body); continue; }
      const got = unpng(r.body, s.size), l = pat ? SW.pattern('star', s.size).lin : lin;
      const want = NZ.addNoise(SW.swatchRgb(l, n, dd, s.size, { float: true }), s.size, dd, { white, target: t, ref: pat ? null : rm });
      const clean = SW.swatchRgb(l, n, dd, s.size);
      let mx = 0, sum = 0, g = 0;
      for (let i = 0; i < got.length; i++) { const e2 = Math.abs(got[i] - want[i]); mx = Math.max(mx, e2); sum += e2; g += Math.abs(got[i] - clean[i]); }
      cnt.swatches++, (cnt.max = Math.max(cnt.max, mx)), (cnt.mean = Math.max(cnt.mean, sum / got.length)), (cnt.grain += g / got.length);
      if (mx > 1 || sum / got.length > 0.02) fail('route', s.target, ref, 's' + s.size, 'd' + dd, 'max', mx, 'mean', (sum / got.length).toFixed(5));
    }
  }
  cnt.grain = +(cnt.grain / Math.max(1, cnt.swatches)).toFixed(3);
  console.log('api:', JSON.stringify(cnt), 'worst rel sig/c/psd', worst.toExponential(2));
  console.log(fails ? fails + ' FAILED' : 'all pass');
  process.exit(fails ? 1 : 0);
}

// constants (in the frame references)
if (idx.gk) {
  const gk = [-3, -2, -1, 0, 1, 2, 3].map(x => Math.exp(-0.5 * x * x)), s = gk.reduce((a, b) => a + b, 0);
  const mine = gk.map(v => v / s);
  console.log('gkernel: Math.exp gives', diffCount(mine, idx.gk), 'of 7 different (noise.js holds numpy\'s values)');
  if (diffCount(Array.from(NZ.GK), idx.gk)) fail('GK');
  if (diffCount(NZ.YCC_INV, idx.ycc_inv)) fail('YCC_INV');
  const gh = get(idx.gain_hp, Float64Array);
  console.log('gain_hp max rel', maxRel(NZ.GAIN_HP, gh, 1e-3).toExponential(2));
  if (maxRel(NZ.GAIN_HP, gh, 1e-3) > 1e-12) fail('gain_hp');
}

const stats = { rgb: { frames: 0, ycc_diff: 0, mask_diff: 0 }, y: { frames: 0 } };
let worstSig = 0, worstC = 0, worstPsd = 0, ties = 0;
const models = {}, paths = { tiles: 0, no_tiles: 0, xs_128: 0 }, tied = new Set();
for (const f of idx.frames) {
  if (f.error) { console.log('  ', f.file, 'region error (native too):', f.error); continue; }
  const [h, w] = f.shape, rgb = get(f.rgb), nyc = get(f.ycc, Float32Array), sn = snOf(f.fa_sn);
  for (const mode of ['y', 'rgb']) {
    const out = NZ.noiseModel(mode === 'y' ? { yc: nyc, h, w } : { rgb, h, w }, f.rbox, sn, f.orientation, K, true);
    const tag = f.file + ' [' + mode + ']';
    if (f.none) {
      if (out && out.model) fail(tag, 'native has no model (' + f.none + '), this port has one');
      else if (mode === 'y') paths['none_' + f.none] = (paths['none_' + f.none] || 0) + 1;
      continue;
    }
    if (!out || !out.model) { fail(tag, 'no model'); continue; }
    const s = out.steps, m = out.model, nm = f.model;
    if (mode === 'rgb') {
      const d = diffCount(s.yc, nyc);
      stats.rgb.ycc_diff += d;
      if (d) fail(tag, d, 'YCbCr values differ');
    }
    const exact = { lr: [s.lr, get(f.lr, Float32Array)], gb: [s.gb, get(f.gb, Float64Array)], ok: [s.ok, get(f.ok)], rb: [s.rb, get(f.rb, Float32Array)],
      hb: [s.hb, get(f.hb, Float64Array)], mb: [s.mb, get(f.mb, Float32Array)], gflat: [s.gflat, get(f.gflat)], bm: [s.bm, get(f.bm)], fm: [s.fm, get(f.fm)],
      rt: [s.rt, get(f.rt, Float32Array)] };
    let md = 0;
    for (const [k, [a, b]] of Object.entries(exact)) {
      const d = diffCount(a, b);
      if (d) {
        if (mode === 'rgb' && ['gflat', 'fm', 'ok'].includes(k)) md += d;
        fail(tag, k, d, 'of', a.length, 'differ');
      }
    }
    if (mode === 'rgb') stats.rgb.mask_diff += md;
    for (const k of ['q_gflat', 'q_own', 'own', 'sn']) {
      const a = k === 'sn' ? s.sn : s[k], b = f[k];
      if (a !== b) fail(tag, k, a, b);
    }
    // equal tile ranges at the cut: numpy's argsort is not stable (and its order of ties depends on the CPU's sort
    // kernel), this port's is: other tiles may be picked, so the spectrum is not compared; counted
    if (f.pick && diffCount(s.pick, f.pick)) {
      // the picks may differ only in tiles whose range equals the cut value, in number not at all; the spectrum is then
      // compared with native's tiles fed in
      const nrt = get(f.rt, Float32Array), cutv = Math.max(...f.pick.map(i => nrt[i])), A = new Set(s.pick), B = new Set(f.pick);
      const sym = [...A].filter(i => !B.has(i)).concat([...B].filter(i => !A.has(i)));
      if (!f.cut_tie || s.pick.length !== f.pick.length || !sym.every(i => nrt[i] === cutv)) fail(tag, 'picked tiles differ beyond the ties at the cut');
      else {
        ties++, tied.add(f.file);
        const o2 = NZ.noiseModel(mode === 'y' ? { yc: nyc, h, w } : { rgb, h, w }, f.rbox, sn, f.orientation, K, true, f.pick);
        const r2 = relOf(o2.model, nm);
        worstPsd = Math.max(worstPsd, r2);
        if (r2 > 1e-4 || diffCount(o2.model.xs, nm.xs)) fail(tag, 'with native tiles fed: sig/c/psd rel', r2);
        if (mode === 'rgb') models[f.file] = o2.model;
        stats[mode].frames++;
        continue;
      }
    }
    if (mode === 'y') paths[!f.pick ? 'no_tiles' : nm.xs.length === 1 && nm.xs[0] === 128 ? 'xs_128' : 'tiles']++;
    if (diffCount(m.xs, nm.xs)) fail(tag, 'xs', m.xs, nm.xs);
    const rs = maxRel(m.sig, nm.sig), rc = Math.abs(m.c - nm.c) / nm.c, np_ = get(nm.psd, Float32Array), mp = m.psd.reduce((a, b) => a + b, 0) / m.psd.length;
    const rp = maxRel(m.psd, np_, 1e-3 * mp);
    worstSig = Math.max(worstSig, rs), worstC = Math.max(worstC, rc), worstPsd = Math.max(worstPsd, rp);
    if (rs > 1e-4 || rc > 1e-4 || rp > 1e-4) fail(tag, 'sig/c/psd rel', rs, rc, rp);
    if (m.sn !== nm.sn) fail(tag, 'model sn', m.sn, nm.sn);
    stats[mode].frames++;
    if (mode === 'rgb') models[f.file] = m;
  }
}
console.log('models: y fed', stats.y.frames, 'frames, rgb fed', stats.rgb.frames, 'frames; YCbCr values differing', stats.rgb.ycc_diff,
  '; mask entries differing with rgb fed', stats.rgb.mask_diff, '; worst rel sig', worstSig.toExponential(2), 'c', worstC.toExponential(2),
  'psd', worstPsd.toExponential(2), '; pick ties at the cut', ties);
console.log('paths (y fed):', JSON.stringify(paths));

// noisy swatches: native's lin and white fed in; native's models, then this port's
const nmodel = f => f && f.model ? { ...f.model, psd: get(f.model.psd, Float32Array) } : null;
const byName = Object.fromEntries(idx.frames.map(f => [f.file, f]));
const sw = { native: { n: 0, max: 0, mean: 0, worst: '' }, port: { n: 0, max: 0, mean: 0, worst: '' } };
let grain = 0, grainN = 0; // the native noisy swatch against the clean one: the noise is there to be seen
for (const s of idx.swatches) {
  const white = get(s.white, Float32Array), n = s.size + 2 * 16;
  const lin = s.lin ? get(s.lin, Float32Array) : null;
  const star = SW.pattern('star', s.size).lin;
  for (const [which, M] of [['native', nmodel], ['port', f => models[f.file] || null]]) {
    const t = M(byName[s.target]), r = s.ref_has_model ? M(byName[s.ref]) : null;
    if (!t) { fail(s.target, 'no target model', which); continue; }
    const jobs = [];
    if (lin) for (const [d, o] of Object.entries(s.crop)) jobs.push(['crop', Number(d), o, lin, r]);
    for (const [d, o] of Object.entries(s.star)) jobs.push(['star', Number(d), o, star, null]);
    for (const [kind, d, o, l, rr] of jobs) {
      const sf = SW.swatchRgb(l, n, d, s.size, { float: true }), mine = NZ.addNoise(sf, s.size, d, { white, target: t, ref: rr }), nat = get(o);
      let mx = 0, sum = 0;
      for (let i = 0; i < nat.length; i++) { const e = Math.abs(mine[i] - nat[i]); mx = Math.max(mx, e); sum += e; }
      if (which === 'native') {
        const clean = SW.swatchRgb(l, n, d, s.size);
        let g = 0;
        for (let i = 0; i < nat.length; i++) g += Math.abs(nat[i] - clean[i]);
        grain += g / nat.length, grainN++;
      }
      const st = sw[which], mean = sum / nat.length;
      st.n++;
      if (mx > st.max || mean > st.mean) st.worst = s.target + ' ' + kind + ' s' + s.size + ' d' + d;
      st.max = Math.max(st.max, mx), st.mean = Math.max(st.mean, mean);
      if (mx > 1 || mean > 0.02) fail(which, s.target, kind, 's' + s.size, 'd' + d, 'max', mx, 'mean', mean.toFixed(5));
    }
  }
}
console.log('the grain: mean |noisy - clean| of the native swatches', (grain / grainN).toFixed(3), 'of 255 over', grainN);
for (const [k, v] of Object.entries(sw)) console.log('noisy swatches (' + k + ' models):', v.n, 'max', v.max, 'worst mean', v.mean.toFixed(5), v.worst);

// the generator (rule 5): mean, sd, lag-1 correlation, kurtosis; seeds differ; the ends of the seed range
{
  const seeds = [0, 1, 2 ** 32 - 1, await NZ.seedOf('a'), await NZ.seedOf('b')], n = 256, firsts = new Set();
  for (const sd of seeds) {
    const a = NZ.whiteNoise(n, sd), N = a.length;
    let m = 0;
    for (const v of a) m += v;
    m /= N;
    let v2 = 0, v4 = 0, c1 = 0;
    for (let i = 0; i < N; i++) { const d = a[i] - m; v2 += d * d; v4 += d ** 4; if (i) c1 += d * (a[i - 1] - m); }
    const sdv = Math.sqrt(v2 / N), kurt = v4 / N / (v2 / N) ** 2, r1 = c1 / v2;
    // the three channel pairs (eagle: cross-channel independence)
    const rc = [[0, 1], [0, 2], [1, 2]].map(([p, q]) => { let s = 0, sp = 0, sq = 0; for (let i = 0; i < N / 3; i++) { const x = a[3 * i + p] - m, y = a[3 * i + q] - m; s += x * y, sp += x * x, sq += y * y; } return s / Math.sqrt(sp * sq); });
    const okk = Math.abs(m) < 0.01 && Math.abs(sdv - 1) < 0.01 && Math.abs(r1) < 0.01 && Math.abs(kurt - 3) < 0.1 && rc.every(r => Math.abs(r) < 0.01) && a.every(Number.isFinite);
    console.log('white seed', sd, 'mean', m.toFixed(4), 'sd', sdv.toFixed(4), 'lag-1 r', r1.toFixed(4), 'channel r', rc.map(r => r.toFixed(4)).join('/'), 'kurtosis', kurt.toFixed(3), okk ? 'ok' : 'FAIL');
    if (!okk) fail('white noise statistics, seed', sd);
    firsts.add(Array.from(a.subarray(0, 8)).join());
    const b = NZ.whiteNoise(n, sd);
    if (diffCount(a, b)) fail('white noise not repeatable, seed', sd);
  }
  if (firsts.size !== seeds.length) fail('two seeds give the same noise');
  if ((await NZ.seedOf('abc')) !== 0xa9993e36) fail('seedOf: sha1 prefix');
}
console.log(fails ? fails + ' FAILED' : 'all pass');
process.exit(fails ? 1 : 0);
