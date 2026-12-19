// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/blurscale.js - the numbers of the Blur scale (rating scale v2) in the browser: field/blurscale.py (limits,
// grades, the diffraction floor, the focus miss of each grade, the ratings snapshot) and af_viewer.BlurScale (the
// settings, your reference per burst, the reference choice, the panel's JSON and SCALE.record). The swatches are not
// ported yet (stage B): the panel stays greyed (unported.js); the rating rows carry the scale columns.
// Differences from native, by design: no subject reference (no tracker in the browser: BlurScale.subject_ref finds
// none), no blur_limits override (config.json only, no control), the pixel pitch from the row's sensor diagonal only
// (native reads the same file tags again when the row has none, which finds none either).

import { f as pyf, g as pyg } from './pyfmt.js';
import { rowRating, sameFile, pyStr } from './ratings.js';
import { fl, sensor, pitchFromDiag, cocMm, magnification, nEff, dofMm } from './optics.js';

export const SCALE_V = 'v2';
export const LIMITS_PX = [1.5, 3.0, 6.0]; // upper limits of Sharp, Slight, Soft: blur disc diameter in px at 100 %
export const GRADES = [['sharp', 'Sharp'], ['slight', 'Slight'], ['soft', 'Soft'], ['verysoft', 'Very soft']];
export const CATEGORIES = [['motion', 'Motion'], ['wrongpart', 'Wrong part in focus'], ['nosubject', 'No subject']];
export const PAD = 16;
export const PATTERNS = [['star', 'Siemens star'], ['text', 'Small print'], ['lines', 'Line pairs / fine checker'], ['texture', 'Natural texture']];
export const PATTERN_NAMES = Object.fromEntries(PATTERNS);
const GAUSS_K = 0.42, LAMBDA_MID_UM = 0.55; // field/diffraction.py
export const SETTINGS_KEY = 'magpie-web-blurscale'; // localStorage: {source, pattern, noise, override}

const fin = x => typeof x === 'number' && Number.isFinite(x);
// Python's round(x, n): the exact decimal value rounded half to even (pyfmt), read back as a double
export const roundN = (x, n) => Number(pyf(x, n));
// Python's repr of a float (round() returns a float: 400.0, not 400)
export const floatRepr = x => (Number.isInteger(x) && Math.abs(x) < 1e16 ? x.toFixed(1) : pyStr(x));

export const repSizes = ([a, b, c]) => [a / 2, (a + b) / 2, (b + c) / 2, c];
export const gradeRanges = ([a, b, c]) => [[0.0, a], [a, b], [b, c], [c, Infinity]];

// blurscale.airy_px: the disc diameter (px) with the Airy pattern's Gaussian sigma, 4 * 0.42 * 0.55 um * N / pitch
export function airyPx(fnum, pitchUm) {
  if (!(fnum && pitchUm) || !fin(fnum) || !fin(pitchUm)) return NaN;
  return 4.0 * ((GAUSS_K * LAMBDA_MID_UM * fnum) / pitchUm);
}
// blurscale.eff_limits: sqrt(limit^2 + airy^2); the limits when airy is NaN
export const effLimits = (lim, airy) => (fin(airy) ? lim.map(x => hypot(x, airy)) : [...lim]);
// CPython's math.hypot of two finite values (correctly rounded; Math.hypot and sqrt(x^2 + y^2) are off by an ulp at
// times): x^2 + y^2 exactly as a double-double (Dekker's products), its square root, and one Newton correction from the
// exact residual
const SPLIT = 134217729; // 2^27 + 1
function twoProd(a, b) {
  const p = a * b, ca = SPLIT * a, ah = ca - (ca - a), al = a - ah, cb = SPLIT * b, bh = cb - (cb - b), bl = b - bh;
  return [p, ah * bh - p + ah * bl + al * bh + al * bl];
}
export function hypot(x, y) {
  x = Math.abs(x); y = Math.abs(y);
  if (x === 0 || y === 0) return x + y;
  const [p1, e1] = twoProd(x, x), [p2, e2] = twoProd(y, y);
  const s = p1 + p2, bb = s - p1, se = p1 - (s - bb) + (p2 - bb) + e1 + e2;
  const r = Math.sqrt(s + se), [q, qe] = twoProd(r, r);
  return r + (s - q - qe + se) / (2 * r);
}

// blurscale.focus_miss: [front, back] in mm for blur circle c (mm), thin lens f (mm) at N focused at s (mm)
export function focusMiss(f, N, s, c) {
  if (![f, N, s, c].every(x => fin(x) && x > 0) || s <= f) return [NaN, NaN];
  const k = c * N * (s - f);
  return [(k * s) / (f * f + k), f * f > k ? (k * s) / (f * f - k) : Infinity];
}

// blurscale.optics: the focus miss of each grade limit for frame row fr
export function optics(fr, lim, pitchUm) {
  const f = fl(fr.fl), N = fl(fr.fnum), mo = magnification(fr), m = mo.m, ne = nEff(N, m);
  const airy = ne !== null ? airyPx(ne, pitchUm) : NaN;
  const out = {
    fl: f, fnum: N, airy_px: airy, diffraction: fin(airy) && airy > lim[0], eff_px: effLimits(lim, airy),
    fd_mm: NaN, fd_src: '', miss: null, reason: '', mag: m, mag_src: mo.src, n_eff: ne,
  };
  let s = fl(fr.fd_img), src = 'lag-corrected';
  if (!fin(s)) (s = fl(fr.fd_mm)), (src = 'focus-distance tag (not lag-corrected)');
  if (!(fin(f) && f > 0 && fin(N) && N > 0)) return { ...out, reason: 'no focal length or f-number in the metadata' };
  if (!fin(s)) return { ...out, reason: 'no focus distance in the metadata (lens without distance data, or manual focus)' };
  if (m === null) return { ...out, reason: mo.src };
  if (!(pitchUm && fin(pitchUm))) return { ...out, reason: 'no pixel pitch (the file has no sensor size)' };
  Object.assign(out, { fd_mm: s, fd_src: src });
  // the defocus disc at a grade edge is the plain limit (the total blur sqrt(defocus^2 + airy^2) is then eff_px)
  out.miss = lim.map(x => focusMiss(mo.f_eff, N, mo.s_obj, (x * pitchUm) / 1000));
  return out;
}

// BlurScale.pitch: [pixel pitch in um of the opened image, source text] from the row's sensor diagonal
export function pitchOf(fr) {
  const w = (fr && fr.img_w) || 0, h = (fr && fr.img_h) || 0, diag = sensor(fr)[0];
  const p = diag ? pitchFromDiag(diag, w, h) : NaN;
  return fin(p) ? [p, 'sensor diagonal ' + pyf(diag, 3) + ' mm from the file tags over ' + w + ' x ' + h + ' px'] : [NaN, 'unknown (no sensor size in the file)'];
}

// blurscale.snapshot: the ratings CSV columns (af_viewer.SCALE_COLS) of what the panel shows, as the csv module
// writes them (str() of Python's round())
export function snapshot(lim, pitchUm, pitchSrc, op, ref) {
  const g = (v, d = 3) => (v === Infinity ? 'inf' : v === null || v === undefined || !fin(v) ? '' : floatRepr(roundN(v, d)));
  const row = {
    scale: SCALE_V, bs_limits: lim.map(x => pyg(x)).join(';'), bs_pitch_um: g(pitchUm, 4), bs_pitch_src: pitchSrc,
    bs_airy_px: g(op.airy_px), bs_sharp_eff: g(op.eff_px[0]), bs_fl: g(op.fl, 1), bs_fnum: g(op.fnum, 1),
    bs_fd_m: g(op.fd_mm / 1000, 4), bs_fd_src: op.fd_src || op.reason, bs_ref: ref,
  };
  const miss = op.miss || [[NaN, NaN], [NaN, NaN], [NaN, NaN]];
  GRADES.slice(0, 3).forEach(([k], i) => { row['miss_' + k + '_front_mm'] = g(miss[i][0], 1); row['miss_' + k + '_back_mm'] = g(miss[i][1], 1); });
  return row;
}

// ---- af_viewer.BlurScale ----

// BlurScale.settings from the stored settings object (localStorage here, config.json natively)
export function settings(c) {
  c = c && typeof c === 'object' ? c : {};
  const ov = c.override && typeof c.override === 'object' && !Array.isArray(c.override) ? c.override : {};
  return {
    limits: [...LIMITS_PX], source: c.source === 'pattern' ? 'pattern' : 'auto',
    pattern: Object.hasOwn(PATTERN_NAMES, c.pattern) ? c.pattern : 'star', override: ov, noise: c.noise === 'clean' ? 'clean' : 'matched',
  };
}
// BlurScale.pins: the reference frames you chose in folder d (paths)
export function pins(ov, d) {
  const v = ov[d];
  return typeof v === 'string' ? [v] : Array.isArray(v) ? v.filter(x => typeof x === 'string') : [];
}
const base = p => p.slice(p.lastIndexOf('/') + 1), dirOf = p => p.slice(0, Math.max(0, p.lastIndexOf('/')));
// BlurScale.pin_for: your reference for the burst of frame name, or null
export function pinFor(ov, d, fmap, name) {
  const b = (fmap.get(name) || {}).burst;
  for (const p of pins(ov, d)) {
    const f = fmap.get(base(p));
    if (dirOf(p) === d && f && b !== null && b !== undefined && f.burst === b) return p;
  }
  return null;
}

const fnum = v => { // af_viewer.fnum: float(v), NaN when it cannot be read
  if (v === null || v === undefined || Array.isArray(v) || typeof v === 'object') return NaN;
  if (typeof v === 'boolean') return v ? 1 : 0;
  const x = typeof v === 'string' ? (v.trim() === '' ? NaN : Number(v)) : v;
  return typeof x === 'number' ? x : NaN;
};
const usable = f => f && f.af_mode === 'single' && f.af_boxes && !f.error;
// Python tuple order of the choose key [same burst, rated, similar fl, p]
const keyGt = (a, b) => { for (let i = 0; i < a.length; i++) { const x = +a[i], y = +b[i]; if (x !== y) return x > y; } return false; };

// BlurScale.choose: the reference for frame name of folder d. frames: the folder rows in folder order; rated: Set of
// the file names rated Sharp (sharpRated). blind: the frame being rated is never its own reference
export function choose(d, frames, fmap, name, blind, cfg, rated) {
  const pat = { kind: 'pattern', pattern: cfg.pattern };
  if (cfg.source === 'pattern') return { ...pat, why: 'pattern chosen in the settings' };
  const ov = pinFor(cfg.override, d, fmap, name);
  if (ov && usable(fmap.get(base(ov))) && !(blind && base(ov) === name)) return { kind: 'crop', path: ov, file: base(ov), why: 'your choice for this burst' };
  // subject_ref: no selected subject in the browser (no tracker)
  const cur = fmap.get(name) || {}, fl0 = fnum(cur.fl);
  let best = null, bkey = null;
  for (const f of frames) {
    const fn = f.file, rs = rated.has(fn);
    if (!usable(f) || !(rs || f.level === 'sharp') || (blind && fn === name)) continue;
    const fv = fnum(f.fl), sim = fin(fl0) && fl0 > 0 && fin(fv) && fv > 0 && Math.abs(Math.log(fv / fl0)) < 0.2;
    const p = fnum(f.fa_p), key = [(f.burst ?? null) === (cur.burst ?? null), rs, sim, fin(p) ? p : 0];
    if (bkey === null || keyGt(key, bkey)) (best = f), (bkey = key);
  }
  if (best === null) return { ...pat, why: 'no frame in this folder is rated Sharp or in level sharp yet' };
  const why = (bkey[1] ? 'rated Sharp by you' : blind ? 'in level sharp' : 'sharpest in level sharp (p ' + pyf(bkey[3], 2) + ')') +
    (bkey[0] ? ', this burst' : ', another burst (none in this one)') + (bkey[2] ? ', similar focal length' : '');
  return { kind: 'crop', path: d + '/' + best.file, file: best.file, why };
}

// the frames of a folder rated Sharp with no situation tag (v1 rows: 'sharp'), on the file they were made on.
// last: Map path -> row (Ratings.last); folder: the folder's path in the path column; files: Map name -> File
export function sharpRated(last, folder, files) {
  const out = new Set();
  for (const [p, r] of last) {
    if (dirOf(p) !== folder || r.rating !== 'sharp') continue;
    if ((r.scale || 'v1') !== 'v1') { const [g, t] = rowRating(r); if (!(g === 'sharp' && !t.length)) continue; }
    const n = base(p);
    if (files.has(n) && sameFile(r, files.get(n))) out.add(n);
  }
  return out;
}

const refKey = ref => (ref.kind === 'pattern' ? 'pattern:' + ref.pattern : ref.path);
const num = v => (v === null || v === undefined || Number.isNaN(v) ? null : v === Infinity ? 'inf' : roundN(v, 3));

// BlurScale.info: the panel's JSON for frame name of folder d (size: the swatch size in px)
export function info(d, frames, fmap, name, blind, size, cfg, rated) {
  const fr = fmap.get(name) || {}, lim = cfg.limits, [pitch, psrc] = pitchOf(fr), op = optics(fr, lim, pitch);
  const [sd, ssrc] = sensor(fr), coc = cocMm(sd);
  let ref = choose(d, frames, fmap, name, blind, cfg, rated);
  const key = refKey(ref), nz = cfg.noise === 'matched', reps = repSizes(lim);
  const tq = nz ? '&n=' + encodeURIComponent(d + '/' + name) : '';
  const grades = GRADES.map(([k, n], i) => {
    const [lo, hi] = gradeRanges(lim)[i], r = reps[i];
    return { key: k, name: n, lo, hi: hi === Infinity ? null : hi, rep: roundN(r, 3), swatch: '/api/scale/swatch?ref=' + encodeURIComponent(key) + '&s=' + size + '&d=' + pyf(r, 3) + tq };
  });
  if (ref.kind === 'pattern') ref = { ...ref, name: PATTERN_NAMES[ref.pattern] };
  else if (blind && !/^(your|rated)/.test(ref.why)) ref = { ...ref, file: null, path: null }; // rating blind: no frame named by its level
  const ovr = pinFor(cfg.override, d, fmap, name);
  return {
    scale: SCALE_V, limits: [...lim], grades, size, categories: CATEGORIES.map(([k, n]) => ({ key: k, name: n })),
    pitch_um: num(pitch), pitch_src: psrc,
    optics: {
      fl: num(op.fl), fnum: num(op.fnum), fd_m: num(op.fd_mm / 1000), fd_src: op.fd_src, airy_px: num(op.airy_px), diffraction: op.diffraction,
      sharp_eff: num(op.eff_px[0]), eff_px: op.eff_px.map(num), miss: op.miss ? op.miss.map(([a, b]) => [num(a), num(b)]) : null, reason: op.reason,
      mag: op.mag === null ? null : roundN(op.mag, 4), mag_src: op.mag_src, n_eff: num(op.n_eff),
      sensor_diag_mm: sd === null ? null : roundN(sd, 3), sensor_src: ssrc, coc_mm: coc === null ? null : roundN(coc, 5),
      dof_mm: num(dofMm(op.fnum, coc, op.mag)),
    },
    ref, source: cfg.source, pattern: cfg.pattern, noise: cfg.noise, patterns: PATTERNS.map(p => [...p]), override: ovr && base(ovr),
  };
}

// BlurScale.record: the ratings CSV columns (SCALE_COLS) of what the panel shows for frame name (blind: not shown)
export function record(d, frames, fmap, name, blind, cfg, rated) {
  const fr = fmap.get(name) || {}, [pitch, psrc] = pitchOf(fr), op = optics(fr, cfg.limits, pitch);
  const ref = choose(d, frames, fmap, name, blind, cfg, rated);
  return snapshot(cfg.limits, pitch, psrc, op, ref.kind === 'pattern' ? 'pattern:' + ref.pattern : 'crop:' + ref.file);
}

// POST /api/scale/ref: the new override after choosing p (a path, or null: back to automatic for the burst of cur)
export function setPin(ov, d, fmap, p, cur) {
  ov = { ...ov };
  const old = pinFor(ov, d, fmap, base(p || cur)), list = pins(ov, d).filter(x => x !== old && x !== p).concat(p ? [p] : []);
  if (list.length) ov[d] = list;
  else delete ov[d];
  return ov;
}
