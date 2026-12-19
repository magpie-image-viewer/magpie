// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/swatch_check.mjs - the browser's Blur scale swatches (web/app/swatch.js, the engine's RGB decode, the route
// /api/scale/swatch) against the native ones (web/tests/ref_swatch.py). eagle's rules (notes/2026-12-19-browser-port-
// handoff.md): the decode bit-exact, the window the same, clean swatches within max |d| <= 1 and mean |d| <= 0.02 of 255
// each, star and lines patterns pixel for pixel.
//   node web/tests/swatch_check.mjs --tables REF            srgb_to_lin, lin_to_srgb, disc kernels, star, lines
//   node web/tests/swatch_check.mjs --crops ENGDIR REF      region, window, linear crop and swatches of each frame
//   node web/tests/swatch_check.mjs --api ENGDIR DIR REF [TABLES]  the same swatches through the route (the PNG decoded),
//                                                           the route's bad-request answers, the pattern swatches
// REF: the path without .json / .bin. Exit 1 on a failure.
import { readFileSync, openSync, readSync, closeSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
import { inflateSync } from 'node:zlib';
import * as SW from '../app/swatch.js';
import { PAD } from '../app/blurscale.js';

const args = process.argv.slice(2), mode = args.shift();
let fails = 0;
const fail = m => { fails++; if (fails <= 25) console.log('FAIL', m); };
const load = ref => ({ idx: JSON.parse(readFileSync(ref + '.json', 'utf8')), bin: readFileSync(ref + '.bin') });
const view = (bin, [o, n], T) => new T(bin.buffer.slice(bin.byteOffset + o, bin.byteOffset + o + n));
const MAX = 1, MEAN = 0.02;
// float32 distance in units in the last place (numpy's float32 power is not correctly rounded: SIMD code, within 1 ulp)
const ulpU = new Uint32Array(1), ulpF = new Float32Array(ulpU.buffer), ord = x => ((ulpF[0] = x), ulpU[0] & 0x80000000 ? 0x80000000 - ulpU[0] : ulpU[0] + 0x80000000);
const ulps = (a, b) => (Number.isNaN(a) || Number.isNaN(b) ? (Number.isNaN(a) && Number.isNaN(b) ? 0 : Infinity) : Math.abs(ord(a) - ord(b)));
const stats = { swatches: 0, maxd: 0, worstMean: 0, off: 0, px: 0 };
function cmpSwatch(a, b, what) {
  let mx = 0, s = 0, off = 0;
  for (let i = 0; i < a.length; i++) { const d = Math.abs(a[i] - b[i]); mx = Math.max(mx, d); s += d; off += d ? 1 : 0; }
  const mean = s / a.length;
  stats.swatches++, (stats.maxd = Math.max(stats.maxd, mx)), (stats.worstMean = Math.max(stats.worstMean, mean)), (stats.off += off), (stats.px += a.length);
  if (a.length !== b.length || mx > MAX || mean > MEAN) fail(`${what}: max ${mx}, mean ${mean.toFixed(4)}`);
}

if (mode === '--tables') {
  const { idx: t, bin } = load(args[0]);
  const lut = view(bin, t.lut, Float32Array);
  let bad = 0, bu = 0;
  for (let v = 0; v < 256; v++) if (lut[v] !== SW.SRGB_LIN[v]) (bad++), (bu = Math.max(bu, ulps(lut[v], SW.SRGB_LIN[v])));
  if (bu > 1) fail(`srgb_to_lin: ${bad} of 256 values differ, by up to ${bu} ulp`);
  const lin = view(bin, t.lin, Float32Array), sf = view(bin, t.srgb_f, Float32Array), sb = view(bin, t.srgb, Uint8Array);
  let bf = 0, bb = 0, mb = 0;
  for (let i = 0; i < lin.length; i++) {
    const f = SW.linToSrgbF(lin[i]);
    if (f !== sf[i]) bf++;
    const d = Math.abs(SW.toByte(f) - sb[i]);
    if (d) (bb++), (mb = Math.max(mb, d));
  }
  if (mb > 1 || bb > lin.length * 1e-4) fail(`lin_to_srgb: ${bb} of ${lin.length} bytes differ (max ${mb})`);
  console.log(`srgb_to_lin ${256 - bad}/256 exact, the rest within ${bu} ulp; lin_to_srgb_f ${lin.length - bf}/${lin.length} exact floats, bytes ${lin.length - bb}/${lin.length} exact`);
  let kb = 0;
  for (const [d, k] of Object.entries(t.kernels)) {
    const K = SW.discKernel(Number(d)), ref = view(bin, k.k, Float32Array);
    if (2 * K.h + 1 !== k.m || ref.some((v, i) => v !== K.k[i])) (kb++), fail('disc_kernel ' + d);
  }
  console.log(`disc_kernel ${Object.keys(t.kernels).length - kb}/${Object.keys(t.kernels).length} exact`);
  for (const [key, p] of Object.entries(t.patterns)) {
    const [name, size] = key.split(':'), n = Number(size) + 2 * PAD, ref = view(bin, p, Uint8Array);
    const { lin: l } = SW.pattern(name, Number(size)), want = Float32Array.from(ref, v => SW.SRGB_LIN[v]);
    let d = 0;
    for (let i = 0; i < n * n; i++) if (l[3 * i] !== want[i]) d++;
    if (d) fail(`pattern ${key}: ${d} of ${n * n} pixels differ`);
    else console.log(`pattern ${key}: ${n}x${n} identical`);
  }
  for (const [deg, p] of Object.entries(t.rot)) {
    const a = Uint8Array.from({ length: 147 }, (_, i) => i), r = SW.rot90(a, 7, 3, SW.ROT[deg]), ref = view(bin, p, Uint8Array);
    if (ref.some((v, i) => v !== r[i])) fail('rot90 ' + deg);
  }
  console.log(`rot90: ${Object.keys(t.rot).join(', ')} degrees checked`);
  let rb = 0, re = 0;
  for (const c of t.regions) {
    let out;
    try { out = SW.jpegRegion(c.W, c.H, c.box, c.n, c.half_max).slice(0, 2); } catch (e) { out = e.message; }
    if (typeof c.out === 'string') re++;
    if (JSON.stringify(out) !== JSON.stringify(c.out)) { rb++; fail(`region ${JSON.stringify(c)} -> ${JSON.stringify(out)}`); }
  }
  console.log(`_region: ${t.regions.length - rb}/${t.regions.length} identical (${re} too small)`);
  let pb = 0;
  for (const c of t.picks) {
    const out = SW.pickWindow(view(bin, c.rgb, Uint8Array), c.h, c.w, c.n, c.box);
    if (out.join() !== c.out.join()) { pb++; fail(`pick_window ${c.h}x${c.w} n ${c.n} box ${c.box}: ${out} native ${c.out}`); }
  }
  console.log(`pick_window: ${t.picks.length - pb}/${t.picks.length} identical`);
} else if (mode === '--crops' || mode === '--api') {
  const engDir = args.shift(), dir = mode === '--api' ? args.shift() : null, { idx, bin } = load(args[0]);
  let E, call, D;
  if (mode === '--api') {
    const { nodeBackend } = await import('./node_backend.mjs');
    const nb = await nodeBackend(engDir, dir);
    (call = nb.call), (D = nb.src.path); // D: the folder's path in the browser's namespace
    let f;
    for (let i = 0; i < 6000; i++) { f = (await call('/api/folder?d=' + encodeURIComponent(D))).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
    if (f.state !== 'done') fail('folder pass not done: ' + f.state);
    // the route's answers to bad requests, as af_viewer get_scale
    const f0 = encodeURIComponent(D + '/' + idx.frames[0].file), sw = q => call('/api/scale/swatch?' + q);
    const cases = [
      ['ref=pattern:star&s=31&d=1', 400, 'bad size'], ['ref=pattern:star&s=x&d=1', 400, 'bad size'], ['ref=pattern:star&s=257&d=1', 400, 'bad size'],
      ['ref=pattern:nope&d=1', 400, 'unknown pattern'], ['ref=' + encodeURIComponent('/elsewhere/x.CR3') + '&d=1', 403, 'not under a root'],
      ['ref=pattern:star', 400, 'bad blur diameter'], ['ref=pattern:star&d=nan', 400, 'bad blur diameter'], ['ref=pattern:star&d=inf', 400, 'bad blur diameter'],
      ['ref=pattern:star&d=28.0001', 400, 'bad blur diameter'], ['ref=pattern:star&d=-0.1', 400, 'bad blur diameter'], ['ref=pattern:star&d=1__0', 400, 'bad blur diameter'],
      ['ref=pattern:star&d=28', 200], ['ref=pattern:star&d=1_0', 200], ['ref=pattern:star&d=%202%20', 200], ['ref=pattern:star&d=-0', 200], ['ref=pattern:star&d=.5', 200],
      ['ref=pattern:star&d=1&n=' + encodeURIComponent('/elsewhere/x.CR3'), 403, 'not under a root'], ['ref=pattern:star&d=1&n=' + f0, 200],
      ['ref=' + encodeURIComponent('subject:' + D + '/' + idx.frames[0].file) + '&d=1', 404, idx.frames[0].file + ' has no selected subject'],
      ['ref=pattern:texture&d=3&s=64', 200],
    ];
    for (const [q, st, msg] of cases) {
      const r = await sw(q), body = r.j ? r.j.error : typeof r.body === 'string' ? r.body : '';
      if (r.status !== st || (msg && body !== msg)) fail(`${q}: ${r.status} ${body} (native ${st} ${msg || ''})`);
    }
    console.log(`bad requests: ${cases.length} cases checked`);
    const tb = args[1] ? load(args[1]) : null; // the tables: the pattern swatches through the route
    if (tb) for (const [k, p] of Object.entries(tb.idx.pswatch)) {
      const [name, d] = k.split(':'), r = await sw(`ref=pattern:${name}&s=96&d=${d}`);
      cmpSwatch(unpng(r.body, 96), view(tb.bin, p, Uint8Array), 'route pattern ' + k);
    }
  } else {
    const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
    const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
    E = makeEngine(await createModule());
  }
  const { readHead, fullJpegSpan, prvw, uprightTag, jpegSize } = await import(pathToFileURL(resolve(engDir, 'cr3.js')));
  const readerOf = p => async (off, n) => { const b = Buffer.alloc(n), fd = openSync(p, 'r'); try { return new Uint8Array(b.buffer, 0, readSync(fd, b, 0, n, off)); } finally { closeSync(fd); } };
  const counts = { frames: 0, regions: 0, windows: 0, crops: 0, rotated: 0, errors: 0 };
  for (const fr of idx.frames) {
    counts.frames++;
    let jpg = null;
    if (E) {
      const read = readerOf(join(idx.dir, fr.file)), { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
      jpg = s.why ? prvw(head).slice() : uprightTag(await read(s.offset, s.size));
    }
    if (SW.rotation(fr.orientation)) counts.rotated++;
    for (const [size, s] of Object.entries(fr.sizes)) {
      const sz = Number(size), n = sz + 2 * PAD;
      if (s.error) { counts.errors++; continue; }
      if (E) {
        const [W, H] = jpegSize(jpg), reg = SW.jpegRegion(W, H, fr.box, n);
        counts.regions++;
        if (reg.join() !== s.region.join()) { fail(`${fr.file} ${size}: region ${reg} native ${s.region}`); continue; }
        const r = E.jpegRgb(jpg, reg);
        if (createHash('sha1').update(r.rgb).digest('hex') !== s.rgb_sha1) { fail(`${fr.file} ${size}: decoded pixels differ`); continue; }
        const c = SW.cropReference({ ...r, rx0: reg[0], ry0: reg[1] }, fr.box, sz, fr.orientation);
        counts.windows++;
        if (c.window.join() !== s.window.join()) { fail(`${fr.file} ${size}: window ${c.window} native ${s.window}`); continue; }
        const want = view(bin, s.lin, Float32Array);
        counts.crops++;
        let lu = 0;
        for (let i = 0; i < want.length; i++) if (want[i] !== c.lin[i]) lu = Math.max(lu, ulps(want[i], c.lin[i]));
        stats.linUlp = Math.max(stats.linUlp || 0, lu);
        if (lu > 1) { fail(`${fr.file} ${size}: linear crop differs by ${lu} ulp`); continue; }
        for (const [d, sw] of Object.entries(s.swatches)) cmpSwatch(SW.swatchRgb(c.lin, n, Number(d), sz), view(bin, sw, Uint8Array), `${fr.file} s${size} d${d}`);
      } else {
        for (const [d, sw] of Object.entries(s.swatches)) {
          const r = await call(`/api/scale/swatch?ref=${encodeURIComponent(D + '/' + fr.file)}&s=${size}&d=${d}`);
          if (r.status !== 200 || r.headers['Content-Type'] !== 'image/png') { fail(`${fr.file} s${size} d${d}: status ${r.status} ${r.body}`); continue; }
          cmpSwatch(unpng(r.body, sz), view(bin, sw, Uint8Array), `route ${fr.file} s${size} d${d}`);
        }
      }
    }
  }
  console.log(JSON.stringify(counts));
} else {
  console.log('usage: see the head of this file');
  process.exit(2);
}
if (stats.linUlp !== undefined) console.log(`linear crops within ${stats.linUlp} ulp of native (srgb_to_lin)`);
console.log(`swatches ${stats.swatches}: max |d| ${stats.maxd}, worst mean ${stats.worstMean.toFixed(5)}, ${stats.off} of ${stats.px} values off by 1+`);
console.log(fails ? `${fails} failures` : 'all pass');
process.exit(fails ? 1 : 0);

// an 8-bit RGB PNG of swatch.js png() -> its pixels
function unpng(b, size) {
  b = Buffer.from(b);
  let o = 8, idat = [], w = 0, h = 0;
  while (o < b.length) {
    const n = b.readUInt32BE(o), t = b.toString('latin1', o + 4, o + 8), d = b.subarray(o + 8, o + 8 + n);
    if (t === 'IHDR') (w = d.readUInt32BE(0)), (h = d.readUInt32BE(4));
    if (t === 'IDAT') idat.push(d);
    o += 12 + n;
  }
  const raw = inflateSync(Buffer.concat(idat)), out = new Uint8Array(w * h * 3);
  if (w !== size || h !== size) throw new Error('PNG size ' + w + 'x' + h);
  for (let y = 0; y < h; y++) {
    if (raw[y * (w * 3 + 1)] !== 0) throw new Error('PNG filter ' + raw[y * (w * 3 + 1)]);
    out.set(raw.subarray(y * (w * 3 + 1) + 1, (y + 1) * (w * 3 + 1)), y * w * 3);
  }
  return out;
}
