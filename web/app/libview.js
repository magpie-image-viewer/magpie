// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/libview.js - the Library View (the Inspector, V) of field/libview.py: which box a frame is measured on, the
// result of the engine's measurement (engine.js libview: the library's debug call on the RAW's grey or the JPEG's luma)
// and its JSON body (info). The image layers and the atlas come in a later step.
import { f as pyf } from './pyfmt.js';

export const MARGIN = 32, CENTRE_SIDE = 1024;
export const LAYERS = ['crop', 'grain', 'edges_c', 'edges_n', 'points', 'band', 'tex2', 'tex3', 'alias'];
export const SIGMA_STOPS = [[0.5, [63, 185, 80]], [1.0, [163, 214, 92]], [1.5, [227, 195, 65]], [2.5, [229, 83, 75]], [4.0, [255, 111, 181]]];
// cppbox.LEVELS: the library's level codes (code 1, its own 'soft', reads as unsure)
export const LEVELS = ['nodata', 'unsure', 'unsure', 'likely', 'sharp', 'noedge', 'wrongpart'];
const WRONGPART = false; // cppmodel.WRONGPART (MAGPIE_WRONGPART, off by default)
export const BAND_BLOCK = 16, TEX_BLOCK = 32, HF_FLOOR = 0.05, TEX_MARGIN = 1.1;
export const GRAIN_K = { band: 0.4, tex2: 0.5, tex3: 1.0 };
export const MAP_LN = [Math.log(HF_FLOOR), Math.log(2000.0)];

export class Unavailable extends Error {}

// Python's float(s) of a text (NaN where it raises)
const pyFloat = s => (/^\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*$/.test(s) ? Number(s) : NaN);
const fin = v => (typeof v === 'number' && Number.isFinite(v) ? v : null); // libview._f on a number
function fnum(v) { // libview._f: float(v) when finite, else None
  if (v === null || v === undefined || v === '' || typeof v === 'boolean') return v === true ? 1 : v === false ? 0 : null;
  const x = Number(v);
  return Number.isFinite(x) ? x : null;
}

// libview.points_box: the bounding box of a multi-point frame's in-focus AF points, or null
export function pointsBox(row) {
  const bs = [];
  for (const v of String(row.focus_pts || '').split(';')) {
    const p = v.split(',');
    if (p.length !== 4) continue;
    const b = p.map(x => Math.trunc(pyFloat(x)));
    if (b.every(Number.isFinite)) bs.push(b);
  }
  if (!bs.length) return null;
  return [Math.min(...bs.map(b => b[0])), Math.min(...bs.map(b => b[1])), Math.max(...bs.map(b => b[2])), Math.max(...bs.map(b => b[3]))];
}

// libview.af_box: the box the library measures for the row (points: a multi-point frame's in-focus points), or throw
export function afBox(row, points = false) {
  const mode = row.af_mode;
  if (mode === 'multi' && points) {
    const b = pointsBox(row);
    if (b) return b;
  }
  if (mode !== 'single') {
    const what = { multi: 'in-focus points, no subject box', none: 'no AF data' }[mode] || 'no AF box';
    throw new Unavailable('the library measures the AF box of single-box frames; this frame has ' + what);
  }
  const s = String(row.af_boxes || '').split(';')[0].split(',');
  const b = s.length === 4 && s.every(x => /^\s*[+-]?\d+\s*$/.test(x)) ? s.map(x => parseInt(x, 10)) : [];
  if (b.length !== 4) throw new Unavailable('the row has no AF box');
  if (b[2] <= b[0] || b[3] <= b[1]) throw new Unavailable('the camera recorded no AF area on this frame (its AF box is 0 x 0 px)');
  return b;
}

export function centreBox(W, H) {
  const a = Math.floor(Math.min(CENTRE_SIDE, W, H) / 2), cx = Math.floor(W / 2), cy = Math.floor(H / 2);
  return [cx - a, cy - a, cx + a, cy + a];
}

// the request of libview.analyse for the engine: {box, abox, centre, points} or throw Unavailable. row: the stored row,
// W x H the full-size JPEG's size
export function plan(row, W, H, centre = false) {
  const box = centre ? centreBox(W, H) : afBox(row, true);
  if ((row.img_w && Number(row.img_w) !== W) || (row.img_h && Number(row.img_h) !== H))
    throw new Unavailable('the JPEG is ' + W + ' x ' + H + ', the row says ' + row.img_w + ' x ' + row.img_h + ': re-analyse');
  const R = [Math.max(0, box[0] - MARGIN) & ~1, Math.max(0, box[1] - MARGIN) & ~1, Math.min(W, box[2] + MARGIN), Math.min(H, box[3] + MARGIN)];
  if (R[2] - R[0] < 2 || R[3] - R[1] < 2) throw new Unavailable('the AF box lies outside the image');
  // rawgate._noise_read reads the row's single AF box (rawgate._box): its shrink plan, else the pruned decode
  let abox = null;
  if (row.af_mode === 'single') {
    try { abox = afBox(row); } catch { abox = null; }
  }
  return { box, abox, centre, points: !centre && row.af_mode === 'multi', R };
}

// the result of libview.analyse from the engine's reply e (engine.js libview) for the plan p
export function result(e, p, { row, W, H, dec, path }) {
  const d = { ...e.dbg, crop: e.crop, block_sigma: e.block_sigma, block_range: e.block_range, block_grey: e.block_grey,
    block_used: e.block_used, grain_sigma: e.grain_sigma, edge_c: e.edge_c, edge_n: e.edge_n, points: e.points, pass: e.pass };
  const feat = { ...e.feat };
  const fb = feat.box, R = e.R;
  feat.box = [fb[0] + R[0], fb[1] + R[1], fb[2] + R[0], fb[3] + R[1]];
  feat.level_name = feat.level >= 0 && feat.level < LEVELS.length ? LEVELS[feat.level] : '?';
  const lower = s => String(s || '').toLowerCase().endsWith('.cr3');
  return { dbg: d, disp: dec === 'raw' ? e.disp : null, rh: R[3] - R[1], rw: R[2] - R[0], feat, af_box: p.box, R, img: [W, H], row,
    points: p.points, centre: p.centre, dec, path, is_cr3: dec === 'raw' || lower(path) || lower(row.file) || lower(row.path) };
}

// af_viewer.map_numbers from a Library View result: the display-map numbers the Info and Inspector rows show (band hf_n,
// tex tx, grain noise_sigma, tiles es_c50, edges es_n50, points ob_med), finite ones only
export function mapNums(res) {
  const f = res.feat, out = {};
  for (const [rid, k] of [['band', 'hf_n'], ['tex', 'tx'], ['grain', 'noise_sigma'], ['tiles', 'es_c50'], ['edges', 'es_n50'], ['points', 'ob_med']]) {
    let v = f[k];
    if ((v === null || v === undefined) && k === 'noise_sigma') v = res.dbg.noise_sigma;
    if (typeof v === 'number' && Number.isFinite(v)) out[rid] = v;
  }
  return out;
}

export function layersFor(res) {
  const isRaw = res.dec === 'raw' || !!res.is_cr3;
  return LAYERS.filter(n => n !== 'alias' || isRaw);
}

// np.quantile(v, q) of a list of Python floats (float64, the linear method)
export function quantile64(v, q) {
  const a = [...v].sort((x, y) => x - y), n = a.length, idx = (n - 1) * q, i = Math.floor(idx), g = idx - i;
  if (i + 1 >= n) return a[n - 1];
  const lo = a[i], hi = a[i + 1], d = hi - lo;
  return g >= 0.5 ? hi - d * (1 - g) : lo + d * g;
}

const round = (x, n) => (Number.isFinite(x) ? Number(pyf(x, n)) : x); // Python's round(float(x), n)
const hex2 = c => '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');
const logit = t => Math.log(t / (1 - t));

// libview._score: the library model's decision with its terms
function score(d, feat) {
  const m = d.model;
  let level = feat.level >= 0 && feat.level < LEVELS.length ? LEVELS[feat.level] : '?';
  if (level === 'wrongpart' && !WRONGPART) {
    const p32 = Math.fround(feat.p_sharp ?? NaN); // cppmodel._level(np.float32(p), m)
    level = p32 >= Math.fround(m.t_sharp) ? 'sharp' : p32 >= Math.fround(m.t_likely) ? 'likely' : 'unsure';
  }
  const p = fin(feat.p_sharp), z = fin(d.z);
  const terms = [{ name: 'intercept', term: fin(d.t_b0) }];
  if (m.b_es) terms.push({ name: 'es_c50', label: 'fine-detail steepness', value: fin(d.es), coef: fin(m.b_es), term: fin(d.t_es) });
  if (m.b_es2) terms.push({ name: 'es_n50', label: 'outline steepness', value: fin(d.es2), coef: fin(m.b_es2), term: fin(d.t_es2) });
  if (m.b_ob)
    terms.push({ name: 'ob_q25', label: 'outline blur sigma, 25th percentile (px)', value: fin(feat.ob_q25), coef: fin(m.b_ob), term: fin(d.t_ob), imputed: !!d.ob_imputed });
  for (const [k, lab, fv] of [['b_hf', 'band-pass detail over grain', 'hf'], ['b_hp', 'high-pass detail over grain', 'hp'], ['b_iso', 'ISO', null]])
    if (m[k]) terms.push({ name: k.slice(2), label: lab, value: fv ? fin(d[fv]) : fin(d.iso), coef: fin(m[k]), term: fin(d['t_' + k.slice(2)]) });
  const thr = { sharp: fin(m.t_sharp), likely: fin(m.t_likely) };
  const zthr = {};
  for (const [k, v] of Object.entries(thr)) if (v !== null && v > 0 && v < 1) zthr[k] = logit(v);
  const out = { kind: m.kind, level, p, z, terms, tex_fallback: !!d.tex_fallback, tx: fin(feat.tx), p_tex: fin(feat.p_tex), thresholds: thr,
    z_thresholds: zthr, wrongpart_rule: { on: WRONGPART, ob_min_n: m.ob_min_n, ob_soft: fin(m.ob_soft), ob_n: feat.ob_n ?? null, ob_med: fin(feat.ob_med) } };
  if (z !== null && m.b_es && fin(d.es) !== null && 'likely' in zthr) out.pass_es_c50 = fin((zthr.likely - (z - (d.t_es ?? NaN))) / m.b_es);
  return out;
}

// cppmodel.LIB_COLS: the library features a row keeps (lib_*), ms a timing
const LIB_COLS = ['noise_sigma', 'es_q50', 'es_q75', 'es_q75_2p', 'tiles', 'tiles_total', 'hf_snr', 'hp_snr', 'ob_med', 'ob_q25', 'ob_q75',
  'ob_n', 'noise_ref', 'es_n50', 'es_n75', 'tiles_n', 'hf_n', 'hp_n', 'es_c50', 'es_c75', 'tiles_c', 'ms', 'tx', 'tx_ok', 'tx_s', 'p_tex'];
// cppmodel.lib_level of a row with its JPEG box measured (the J5 fallback): p is the contrast model on the corrected widths,
// score.cpp's classify (the row's merged_inputs fa_p, _fx.p, set by score.js), the level that of cppmodel._level with the
// model m (the library's, d.model) and the wrong-part rule off; NaN p: noedge (no qualifying tile, a band reading), else nodata
function libLevel(row, m) {
  const p = row._fx ? row._fx.p : NaN, f = Math.fround;
  if (!Number.isFinite(p)) return [NaN, fnum(row.lib_tiles_c) === 0 && fnum(row.lib_hf_n) !== null ? 'noedge' : 'nodata'];
  return [p, f(p) >= f(m.t_sharp) ? 'sharp' : f(p) >= f(m.t_likely) ? 'likely' : 'unsure'];
}

// libview._stored: the stored row next to the library's result; a row with its JPEG box measured (lib_skip 0: no RAW Box)
// also carries the box's own level and the features that differ from the library's result (float32; a missing or
// non-finite value equals another)
function stored(row, feat, m) {
  const out = { backend: row.box_backend || 'numpy', level: row.fa_level ?? null, p: fnum(row.fa_p) };
  if ('lib_es_c50' in row && !fnum(row.lib_skip)) {
    const f32 = v => { const x = fnum(v); return x === null ? null : Math.fround(x); };
    if (row._fx) { // the scored row's p (backend.js lvRow); without it the box level is left out
      const [p, b] = libLevel(row, m);
      Object.assign(out, { box_p: p, box_level: b });
    }
    out.compared = LIB_COLS.length - 1;
    out.differ = LIB_COLS.filter(k => k !== 'ms' && f32(row['lib_' + k]) !== f32(feat[k]));
    // native's first-pass level (fa_level of the cache row) against it; the browser's stored rows keep no first-pass level
    if ('box_level' in out && row.fa_level != null) out.detector_changed = out.box_level !== row.fa_level;
  }
  return out;
}

// libview.info: the JSON body of a result (without the image layers); blind drops the decision and the stored level
export function info(res, blind = false) {
  const d = res.dbg, feat = res.feat, R = res.R;
  const x0 = R[0] + d.x0, y0 = R[1] + d.y0;
  const blocks = [];
  for (let by = 0; by < d.blocks_y; by++)
    for (let bx = 0; bx < d.blocks_x; bx++) {
      const i = by * d.blocks_x + bx;
      if (d.block_used[i] > 0) blocks.push([bx, by, round(d.block_sigma[i], 3), round(d.block_grey[i], 1)]);
    }
  const tl = d.tiles; // [offset, x0, y0, x1, y1, cand_c, cand_n, es_c, es_n] (null: NaN)
  const tiles = tl.map(t => [t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7] === null ? null : fin(round(t[7], 5)), t[8] === null ? null : fin(round(t[8], 5))]);
  const np_ = d.n_points;
  let npass = 0;
  for (let i = 0; i < np_; i++) if (d.pass[i] > 0) npass++;
  const sel = e => { let s = 0; for (const v of e) if (v > 1) s += v - 1; return s; };
  const cand = e => { let s = 0; for (const v of e) if (v > 0) s++; return s; };
  const out = {
    img: [...res.img], af_box: [...res.af_box], region: { x0, y0, w: d.w, h: d.h }, box: [...d.box],
    noise: { noise_ref: d.noise_ref, noise_sigma: d.noise_sigma, grain_energy: d.grain_energy, block: d.block || 16, blocks_x: d.blocks_x,
      blocks_y: d.blocks_y, range_thr: d.block_range_thr, used: blocks, n_used: blocks.length, grain_w: d.grain_w, grain_h: d.grain_h,
      grain_measured: d.grain_measured, grain_limit: d.grain_limit, tex_grain: d.tex_grain, tex_energy: d.tex_energy, tex_fallback: d.tex_fallback },
    steep: { tile: d.tile, cell: d.cell, n_off: d.n_off, offsets: d.offsets, es_c50_off: d.es_c50_off, es_n50_off: d.es_n50_off,
      tiles_c_off: d.tiles_c_off, tiles_n_off: d.tiles_n_off, tiles, n_grid: d.n_grid,
      grids: Array.from({ length: d.n_grid }, (_, g) => [d.grid_x[g], d.grid_y[g], d.grid_es_c50[g], d.grid_es_n50[g], d.grid_tiles_c[g], d.grid_tiles_n[g]]),
      selected_c: sel(d.edge_c), selected_n: sel(d.edge_n), cand_c: cand(d.edge_c), cand_n: cand(d.edge_n) },
    ob: { n_points: np_, n_pass: npass, amin: d.ob_amin, rstep: d.ob_rstep, sigma_stops: SIGMA_STOPS.map(s => s[0]), sigma_colours: SIGMA_STOPS.map(s => hex2(s[1])) },
    features: feat, layers: layersFor(res), dec: res.dec || 'jpeg',
  };
  // per grid, the 75th percentile of its tile values (a tile's offset is its grid's index)
  out.steep.grids.forEach((row, g) => {
    const tc = tl.filter(t => t[0] === g && t[7] !== null).map(t => t[7]), tn = tl.filter(t => t[0] === g && t[8] !== null).map(t => t[8]);
    row.push(tc.length ? quantile64(tc, 0.75) : null, tn.length ? quantile64(tn, 0.75) : null);
  });
  const tgo = d.tex_grain, ge1 = d.grain_energy[1], ref = d.noise_ref;
  const ok = v => v !== null && Number.isFinite(v);
  out.maps = {
    band: { block: BAND_BLOCK, k: GRAIN_K.band, ok: ok(ge1) && ok(ref), floor: HF_FLOOR, ln_lo: MAP_LN[0], ln_hi: MAP_LN[1] },
    tex: { block: TEX_BLOCK, k2: GRAIN_K.tex2, k3: GRAIN_K.tex3, margin: TEX_MARGIN, ok: ok(tgo[0]) && ok(tgo[1]) && ok(ref), ln_lo: MAP_LN[0], ln_hi: MAP_LN[1] },
  };
  let st = stored(res.row, feat, d.model);
  if (res.points) out.points = true;
  if (res.centre) {
    out.centre = true;
    st = { backend: 'cpp', level: null };
  }
  if (blind) {
    out.blind = true;
    out.stored = Object.fromEntries(Object.entries(st).filter(([k]) => ['backend', 'compared', 'differ'].includes(k)));
  } else {
    out.score = score(d, feat);
    out.stored = st;
  }
  return JSON.parse(JSON.stringify(out)); // libview.clean: NaN and infinities to null
}
