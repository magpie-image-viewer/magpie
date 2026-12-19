// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/libview_check.mjs - the browser's Library View measurement (engine.js libview, web/app/libview.js plan,
// result, info) against field/libview.py on the same frames (web/tests/ref_libview.py): per frame and decode, the box
// view (or its reason, then the image-centre view the viewer falls back to) and the centre view; the info replies key
// by key both ways (numbers within 1e-12 relative, the rest exact), the region, image size and box, the SHA-1 of every
// debug buffer and the display grey (the RAW decode: its FFT is pocketfft's in float32, numpy's within a grey level or
// so; counted, max 1 and at most 0.1 % of the pixels off). The edge maps may differ in which of a tile's tied candidates at
// its 10 % cut are marked (the library's debug marks follow std::sort, not stable; native's libstdc++, the browser's
// libc++): passed when every pixel is off by at most 1 and the map's total is native's. Exit 1 on a difference.
// --tol T (the SIMD128 engine against native's scalar path: its reductions round in another order, as native's AVX
// paths do): numbers within T relative (or one unit of info()'s rounding, else 1e-5 absolute) pass and are counted, the
// debug buffers are not compared;
// texts, levels, counts and shapes stay exact.
//   node web/tests/libview_check.mjs [--tol T] ENGDIR REF (REF.jsonl and REF.bin of ref_libview.py) ROWS.jsonl
import { createHash } from 'node:crypto';
import { inflateSync } from 'node:zlib';
import { openSync, readFileSync, readSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { fullJpegSpan, jpegSize, readHead, uprightTag } from '../engine/cr3.js';
import * as LV from '../app/libview.js';
import * as LL from '../app/lvlayers.js';

const argv = process.argv.slice(2), ti = argv.indexOf('--tol'), TOL = ti >= 0 ? Number(argv.splice(ti, 2)[1]) : 0;
const [engDir, ref, rowsFile] = argv;
let worst = 0, loose = 0, units = 0, bufLoose = 0, worstAt = '';
// --tol: the absolute slack of a number: one unit of the rounding info() applies (noise.used: sigma to 3 decimals, grey
// to 1; steep.tiles: 5 decimals), else 1e-5 (a value near 0)
const unit = at => (/noise\.used\.\d+\.2$/.test(at) ? 1.0001e-3 : /noise\.used\.\d+\.3$/.test(at) ? 0.10001 : /steep\.tiles\.\d+\.[78]$/.test(at) ? 1.0001e-5 : 1e-5);
const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const M = await createModule();
M.FS.mkdir('/host');
M.FS.mount(M.NODEFS, { root: '/' }, '/host');
const E = makeEngine(M);
const lines = p => readFileSync(p, 'utf8').trim().split('\n').map(l => JSON.parse(l));
const rows = new Map(lines(rowsFile).map(r => [r.path, r]));
const bin = readFileSync(ref + '.bin');

async function fullJpeg(path) {
  const fd = openSync(path, 'r');
  const read = async (off, n) => { const b = Buffer.alloc(n); const k = readSync(fd, b, 0, n, off); return new Uint8Array(b.buffer, b.byteOffset, k); };
  const { head, moov } = await readHead(read);
  const s = fullJpegSpan(head, moov);
  if (s.why) throw new Error(s.why);
  return uprightTag((await read(s.offset, s.size)).slice());
}
const sha = a => createHash('sha1').update(new Uint8Array(a.buffer, a.byteOffset, a.byteLength)).digest('hex');
function diff(a, b, at, out) {
  if (out.length > 8) return;
  if (a === null || b === null || typeof a !== 'object' || typeof b !== 'object') {
    if (typeof a === 'number' && typeof b === 'number') {
      if (a !== b) {
        const r = Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b));
        if (r <= 1e-12) inexact++;
        else if (TOL && r <= TOL) (loose++, r > worst && ((worst = r), (worstAt = at + ' ' + a + ' / ' + b)));
        else if (TOL && Math.abs(a - b) <= unit(at)) units++; // a rounding unit of info() apart (eagle: kept out of the worst relative)
        else out.push(at + ' ' + a + ' / ' + b);
      }
    } else if (a !== b) out.push(at + ' ' + JSON.stringify(a) + ' / ' + JSON.stringify(b));
    return;
  }
  if (Array.isArray(a) !== Array.isArray(b)) { out.push(at + ' array / object'); return; }
  for (const k of Object.keys(a)) if (!(k in b)) out.push(at + '.' + k + ' missing in the browser\'s');
  for (const k of Object.keys(b)) if (!(k in a)) out.push(at + '.' + k + ' only in the browser\'s');
  for (const k of Object.keys(a)) if (k in b) diff(a[k], b[k], at + '.' + k, out);
}
let tieSwap = 0, tiePx = 0, layN = 0, layOff = {}, pngN = 0;
// the PNG of an atlas decoded back (zlib, filter 0 rows) -> RGBA bytes
function unpng(b, w, h) {
  const dv = new DataView(b.buffer, b.byteOffset, b.byteLength), z = [];
  for (let o = 8; o < b.length; ) {
    const n = dv.getUint32(o), t = String.fromCharCode(...b.subarray(o + 4, o + 8));
    if (t === 'IDAT') z.push(b.subarray(o + 8, o + 8 + n));
    o += 12 + n;
  }
  const raw = inflateSync(Buffer.concat(z)), out = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    if (raw[y * (w * 4 + 1)] !== 0) throw new Error('png filter');
    out.set(raw.subarray(y * (w * 4 + 1) + 1, (y + 1) * (w * 4 + 1)), y * w * 4);
  }
  return out;
}
// a detail-map block one palette step from native's is a tie when its ramp position t x 31 lies within 1e-5 of a step's
// half: numpy's float32 log (SIMD) and the browser's correctly rounded one may differ by an ulp there
const DETAIL = ['band', 'tex2', 'tex3'];
let halfN = 0;
function halfSteps(res, n, nat, mine) {
  const m = n === 'band' ? LL.bandDetailMap(res.dbg) : LL.textureMap(res.dbg, res.feat.tx_s)[n], f = Math.fround, w = res.dbg.w;
  const lo = f(LV.MAP_LN[0]), span = f(LV.MAP_LN[1] - LV.MAP_LN[0]);
  for (let by = 0; by < m.bh; by++)
    for (let bx = 0; bx < m.bw; bx++) {
      const i = (m.y0 + by * m.block) * w + m.x0 + bx * m.block;
      if (nat[i] === mine[i]) continue;
      if (nat[i] < 2 || mine[i] < 2) return false; // the grain test is plain float32, no log
      const t = f(f(f(Math.log(Math.max(m.excess[by * m.bw + bx], f(LV.HF_FLOOR)))) - lo) / span), k = f(t * 31);
      if (Math.abs(k - Math.floor(k) - 0.5) > 1e-5) return false;
      halfN++;
    }
  return true;
}
// every layer's pixels and palette (lvlayers.js layerSrc) against native's (libview._layer_src), the atlas layout, and
// (every 8th view) the atlas PNG decoded back against its RGBA. The crop of a RAW view is the display grey (within 1, as
// above); an edge layer may move tied marks by 1 (as above)
async function layers(x, res, d) {
  for (const [n, L] of Object.entries(x.layers)) {
    const s = LL.layerSrc(res, n), nat = inflateSync(bin.subarray(L.at[0], L.at[0] + L.at[1]));
    layN++;
    if (s.h !== L.shape[0] || (L.shape.length > 1 ? L.shape[1] : 1) !== s.w) { d.push('layer ' + n + ' shape ' + L.shape + ' / ' + [s.h, s.w]); continue; }
    if (JSON.stringify(s.pal) !== JSON.stringify(L.pal)) { d.push('layer ' + n + ' palette'); continue; }
    let o = 0, mx = 0;
    for (let i = 0; i < nat.length; i++) { const e = Math.abs(nat[i] - s.idx[i]); if (e) o++, (mx = Math.max(mx, e)); }
    if (!o) continue;
    const near = mx <= 1 && (n.startsWith('edges') || (n === 'crop' && x.disp) || (DETAIL.includes(n) && halfSteps(res, n, nat, s.idx)));
    if (!near) {
      (layOff[n] ||= [0, 0])[0]++, (layOff[n][1] += o);
      d.push('layer ' + n + ': ' + o + ' px off, max ' + mx); // fails under --tol too: the layers are exact on both engines (eagle, 2026-12-19)
    }
  }
  const names = Object.keys(x.atlas ? x.atlas.rects : {}).filter(n => n !== 'denoise');
  const lay = x.atlas ? LL.atlasLayout(res, names) : null;
  diff(x.atlas, lay, 'atlas', d);
  if (lay && pngN++ % 8 === 0) {
    const rgba = LL.atlasRgba(res, lay), back = unpng(await LL.png(rgba, lay.w, lay.h), lay.w, lay.h);
    if (Buffer.compare(Buffer.from(rgba), Buffer.from(back))) d.push('atlas png round trip');
  }
}
let views = 0, bad = 0, inexact = 0, dispN = 0, dispOff = 0, dispMax = 0, whys = 0, twoTile = 0;
// the one named difference: an older two-tile CRX frame (EOS R, RP, M6 Mark II; owner, 2026-12-19: not ported) has no
// RAW decode here, so its RAW view gives this reason where native shows it
const TWO_TILE = 'RAW decode: a CRX layout crxfast does not decode';
const tally = {};
async function check(name, x, got, what) {
  views++;
  const d = [];
  if (got.why === TWO_TILE && !('why' in x)) twoTile++;
  else if ('why' in x || 'why' in got) {
    if (x.why !== got.why) d.push('why ' + JSON.stringify(x.why) + ' / ' + JSON.stringify(got.why));
    else whys++;
  } else {
    diff(x.info, got.info, 'info', d);
    diff(x.info_blind, got.info_blind, 'blind', d);
    diff({ R: x.R, img: x.img, af_box: x.af_box, shape: x.shape, n_points: x.n_points }, { R: got.R, img: got.img, af_box: got.af_box, shape: got.shape, n_points: got.n_points }, 'res', d);
    for (const [k, v] of Object.entries(x.sha)) {
      if (got.sha[k] === v) continue;
      if (k === 'edge_c' || k === 'edge_n') { // marks of tied candidates at a tile's cut (std::sort is not stable)
        const [off, n] = x[k], nat = inflateSync(bin.subarray(off, off + n)), mine = got[k];
        let o = 0, big = 0, sn = 0, sm = 0;
        for (let i = 0; i < nat.length; i++) {
          const e = nat[i] - mine[i];
          if (e) o++, (big += Math.abs(e) > 1);
          sn += nat[i], sm += mine[i];
        }
        if (nat.length === mine.length && !big && sn === sm) { tieSwap++, tiePx += o; continue; }
      }
      if (TOL) bufLoose++;
      else d.push('buffer ' + k);
    }
    if (x.layers) await layers(x, got.res, d);
    if (x.disp) {
      const [off, n] = x.disp, nat = bin.subarray(off, off + n), mine = got.disp;
      if (!mine || mine.length !== n) d.push('disp length ' + n + ' / ' + (mine && mine.length));
      else {
        let o = 0, mx = 0;
        for (let i = 0; i < n; i++) { const e = Math.abs(nat[i] - mine[i]); if (e) { o++; mx = Math.max(mx, e); } }
        dispN += n, dispOff += o, dispMax = Math.max(dispMax, mx);
        if (mx > 1 || o > 1e-4 * n) d.push('disp ' + o + ' of ' + n + ' px off, max ' + mx);
      }
    }
  }
  tally[what] = (tally[what] || 0) + 1;
  if (d.length) { bad++; if (bad <= 30) console.log(name + ' ' + what + ': ' + d.join('; ')); }
}

async function view(row, jpg, path, dec, centre) {
  const [W, H] = jpegSize(jpg);
  let p;
  try { p = LV.plan(row, W, H, centre); } catch (e) { if (e instanceof LV.Unavailable) return { why: e.message }; throw e; }
  const e = E.libview('/host' + realpathSync(path), jpg, { raw: dec === 'raw', box: p.box, abox: p.abox, iso: row.iso });
  if (e.why) return { why: e.why };
  const res = LV.result(e, p, { row, W, H, dec, path });
  const d = res.dbg, pts = d.points;
  return { res, edge_c: d.edge_c, edge_n: d.edge_n, info: LV.info(res, false), info_blind: LV.info(res, true), R: res.R, img: res.img, af_box: res.af_box, shape: [d.h, d.w], n_points: d.n_points, disp: res.disp,
    sha: { crop: sha(d.crop), block_sigma: sha(d.block_sigma), block_range: sha(d.block_range), block_grey: sha(d.block_grey), block_used: sha(d.block_used),
      grain_sigma: sha(d.grain_sigma), edge_c: sha(d.edge_c), edge_n: sha(d.edge_n), points: sha(pts), passed: sha(d.pass) } };
}

for (const x of lines(ref + '.jsonl')) {
  const row = rows.get(x.path), name = x.path.split('/').pop() + ' ' + x.dec;
  const jpg = await fullJpeg(x.path);
  const b = await view(row, jpg, x.path, x.dec, false);
  await check(name, x.box, b, 'box ' + (x.box.why ? 'why' : row.af_mode));
  const c = await view(row, jpg, x.path, x.dec, true);
  await check(name, x.chain || x.centre, c, 'centre');
}
console.log('views: ' + (views - bad) + '/' + views + ' same (' + Object.entries(tally).map(([k, v]) => k + ' ' + v).join(', ') + '; ' + whys + ' reasons; ' + twoTile + ' two-tile RAW views not ported); edge marks of tied pixels moved in ' + tieSwap + ' maps (' + tiePx + ' px, totals equal); ' +
  inexact + ' numbers within 1e-12 but not equal; display grey: ' + dispOff + ' of ' + dispN + ' px off, max ' + dispMax);
if (layN) console.log('layers: ' + layN + ' compared, ' + (Object.keys(layOff).length ? 'off: ' + Object.entries(layOff).map(([k, [v, p]]) => k + ' ' + v + ' (' + p + ' px)').join(', ') : 'every pixel and palette the same (the crop and edges within the named differences)') + '; ' + halfN + ' detail-map blocks one step apart at a step\'s half (float32 log ties)' + '; atlas PNG round trips: ' + Math.ceil(pngN / 8));
if (TOL) console.log('--tol ' + TOL + ': ' + loose + ' numbers off by at most ' + worst.toExponential(2) + ' relative' + (worstAt ? ' (' + worstAt + ')' : '') + '; ' + units + ' one rounding unit of info() apart (1e-5 absolute elsewhere); ' + bufLoose + ' debug buffers not bit-identical (not compared)');
process.exit(bad ? 1 : 0);
