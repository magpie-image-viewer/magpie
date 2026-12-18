// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/focusmap.js - the whole-frame focus map (G) and the Stack Map of a frame without an AF box, as GET
// /api/focusmap serves them natively: field/focusmap.py (compute's reply, features, as_json), field/stackmap.py
// (chunk_for, shots, steps, fit_step, shot_p, evidence, summary), af_viewer.stack_of and the parts of field/optics.py
// they read. The chunk measures come from the engine workers (web/engine/frame.cpp mw_focusmap), one band of grid rows
// each. Display only: nothing here reaches a row, a level or a score.

import { f as pyf } from './pyfmt.js';

export const CHUNK = 512; // focusmap.CHUNK, px of the full-size frame
export const MIN_TILES = 1; // focusmap.MIN_TILES
export const SHARP_P = 0.5; // focusmap.SHARP_P
const MIN_CHUNK = 128, REF_W = 8192; // stackmap.MIN_CHUNK, REF_W
const SHOT_TOL_MM = 0.5; // stackmap.SHOT_TOL_MM
const FF_DIAG = Math.sqrt(36 * 36 + 24 * 24), COC_FF_MM = 0.03, COC_SNAP = 0.01; // optics

const fl = v => { // Python float() of a row value, NaN when missing (stackmap._f / optics._f)
  if (v === null || v === undefined || v === '' || typeof v === 'boolean') return NaN;
  const x = Number(v);
  return Number.isFinite(x) ? x : NaN;
};
const isNum = v => typeof v === 'number' && Number.isFinite(v);

// Python's round(x) (half to even) for the chunk size
function roundHalfEven(x) {
  const r = Math.round(x);
  return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

// stackmap.chunk_for: focusmap.CHUNK at 8192 px, scaled with the width, in steps of 16
export function chunkFor(w) {
  const x = fl(w);
  if (!(x > 0)) return CHUNK;
  return Math.max(MIN_CHUNK, roundHalfEven((CHUNK * x) / REF_W / 16.0) * 16);
}

// af_viewer.get_focusmap: the chunk asked for (q.chunk, else chunk_for the row's img_w), clamped to [MIN_CHUNK, 2048]
export function chunkOf(q, w) {
  let c = chunkFor(w);
  if (q != null && q !== '') {
    const s = String(q).trim();
    if (/^[+-]?\d+$/.test(s)) c = parseInt(s, 10);
    else if (s) c = chunkFor(w);
  }
  return Math.min(2048, Math.max(MIN_CHUNK, c));
}

// focusmap.grid's axis: chunk starts, a thin remainder joined to its neighbour
function axis(n, chunk) {
  const s = [];
  for (let v = 0; v < n; v += chunk) s.push(v);
  if (s.length > 1 && n - s[s.length - 1] < Math.floor(chunk / 2)) s.pop();
  return s;
}

// focusmap.grid: the chunk boxes row by row and (cols, rows)
export function grid(W, H, chunk) {
  const xs = axis(W, chunk), ys = axis(H, chunk), xe = [...xs.slice(1), W], ye = [...ys.slice(1), H], boxes = [];
  for (let j = 0; j < ys.length; j++) for (let i = 0; i < xs.length; i++) boxes.push([xs[i], ys[j], xe[i], ye[j]]);
  return { boxes, cols: xs.length, rows: ys.length };
}

// the grid rows of each band when the frame is shared by n workers
export function bands(H, chunk, n) {
  const rows = axis(H, chunk).length, k = Math.max(1, Math.min(n, rows)), out = [];
  for (let b = 0; b < k; b++) {
    const r0 = Math.floor((b * rows) / k), r1 = Math.floor(((b + 1) * rows) / k);
    if (r1 > r0) out.push([r0, r1]);
  }
  return out;
}

// focusmap.compute from the band replies (in any order): dict(W, H, chunk, cols, rows, boxes, p, es_c, es_n, tiles,
// backend, reason, decode_ms, measure_ms). p is null where the chunk has fewer than MIN_TILES tiles
export function assemble(parts, chunk, ms) {
  const W = parts[0].W, H = parts[0].H, g = grid(W, H, chunk), n = g.boxes.length;
  const raw = new Array(n).fill(null), es_c = new Array(n).fill(null), es_n = new Array(n).fill(null), tiles = new Array(n).fill(0);
  for (const r of parts) {
    if (r.W !== W || r.H !== H || r.cols !== g.cols || r.rows !== g.rows) throw new Error('focus map bands disagree');
    const k0 = r.r0 * g.cols;
    r.p_raw.forEach((v, i) => { raw[k0 + i] = v; es_c[k0 + i] = r.es_c[i]; es_n[k0 + i] = r.es_n[i]; tiles[k0 + i] = r.tiles[i]; });
  }
  const p = raw.map((v, i) => (tiles[i] >= MIN_TILES && isNum(v) ? v : null));
  return { W, H, chunk, cols: g.cols, rows: g.rows, boxes: g.boxes, p, es_c, es_n, tiles, backend: 'cpp', reason: 'C++ library (WebAssembly)', decode_ms: 0, measure_ms: Math.round(ms * 10) / 10 };
}

// af_viewer.parse_box: the first box of an af_boxes string 'x0,y0,x1,y1;...' as numbers, or null (also for a box with
// no area or a value float() refuses)
export function parseBox(s) {
  if (s === null || s === undefined) return null;
  const v = String(s).split(';')[0].split(',').map(x => {
    const t = x.trim().toLowerCase().replace(/_/g, '');
    return /^[+-]?(\d+\.?\d*(e[+-]?\d+)?|\.\d+(e[+-]?\d+)?|inf(inity)?|nan)$/.test(t) && !/^_|_$|__/.test(x.trim()) ? Number(t.replace(/inf(inity)?$/, 'Infinity').replace('nan', 'NaN')) : undefined;
  });
  if (v.some(x => x === undefined)) return null;
  return v.length === 4 && v[2] > v[0] && v[3] > v[1] ? v : null;
}

// Python's math.hypot of two values (correctly rounded in practice: the squares and their sum in double-double, then
// the square root with one correction step, as CPython's vector_norm); Math.hypot can be one unit off
const split = x => { const c = 134217729 * x, hi = c - (c - x); return [hi, x - hi]; };
const twoProd = (a, b) => { const p = a * b, [ah, al] = split(a), [bh, bl] = split(b); return [p, ah * bh - p + ah * bl + al * bh + al * bl]; };
export function hypot(x, y) {
  x = Math.abs(x), y = Math.abs(y);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return Math.hypot(x, y);
  const [p1, e1] = twoProd(x, x), [p2, e2] = twoProd(y, y), s = p1 + p2, bb = s - p1, lo = p1 - (s - bb) + (p2 - bb) + e1 + e2;
  const h = Math.sqrt(s);
  if (h === 0) return 0;
  const [q, qe] = twoProd(h, h);
  return h + (s - q - qe + lo) / (2 * h);
}

const overlap = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));

// focusmap.features: the summary against the AF box and the subject boxes (NaN as null in the reply)
export function features(fm, afbox, subjects = {}) {
  const p = fm.p.map(v => (v === null ? NaN : v)), boxes = fm.boxes;
  const out = { p_max: NaN, i_max: -1, d_max: NaN, d_rel: NaN, p_af: NaN, gap: NaN, n_sharp: p.filter(v => v >= SHARP_P).length, f_af: NaN };
  let im = -1;
  for (let i = 0; i < p.length; i++) if (isNum(p[i]) && (im < 0 || p[i] > p[im])) im = i; // np.nanargmax: the first maximum
  if (im >= 0) (out.p_max = p[im]), (out.i_max = im);
  if (afbox) {
    const cx = (afbox[0] + afbox[2]) / 2, cy = (afbox[1] + afbox[3]) / 2;
    const k = boxes.findIndex(b => b[0] <= cx && cx < b[2] && b[1] <= cy && cy < b[3]);
    if (k >= 0 && isNum(p[k])) out.p_af = p[k];
    if (out.i_max >= 0) {
      const b = boxes[out.i_max];
      out.d_max = hypot((b[0] + b[2]) / 2 - cx, (b[1] + b[3]) / 2 - cy);
      out.d_rel = out.d_max / fm.chunk;
    }
    if (isNum(out.p_max) && isNum(out.p_af)) out.gap = out.p_max - out.p_af;
  }
  const sharp = boxes.filter((b, i) => p[i] >= SHARP_P), area = sharp.reduce((s, b) => s + (b[2] - b[0]) * (b[3] - b[1]), 0);
  if (area > 0) {
    if (afbox) {
      const h = fm.chunk / 2, g = [afbox[0] - h, afbox[1] - h, afbox[2] + h, afbox[3] + h];
      out.f_af = sharp.filter(b => overlap(b, g) > 0).reduce((s, b) => s + (b[2] - b[0]) * (b[3] - b[1]), 0) / area;
    }
    for (const [name, sb] of Object.entries(subjects)) out['f_' + name] = sb ? sharp.reduce((s, b) => s + overlap(b, sb), 0) / area : NaN;
  } else for (const name of Object.keys(subjects)) out['f_' + name] = NaN;
  return out;
}

// focusmap.as_json: the reply without the chunk boxes
export function asJson(fm, feats) {
  const out = {};
  for (const k of ['W', 'H', 'chunk', 'cols', 'rows', 'p', 'es_c', 'tiles', 'backend', 'reason', 'decode_ms', 'measure_ms']) out[k] = fm[k];
  out.xs = [...new Set(fm.boxes.map(b => b[0]))].sort((a, b) => a - b).concat([fm.W]);
  out.ys = [...new Set(fm.boxes.map(b => b[1]))].sort((a, b) => a - b).concat([fm.H]);
  if (feats) {
    out.features = {};
    for (const [k, v] of Object.entries(feats)) out.features[k] = typeof v === 'number' && !Number.isFinite(v) ? null : v;
  }
  return out;
}

// ---- optics.py (the parts the Stack Map reads) ----
const cocOf = fr => {
  const d = fl(fr.sensor_diag);
  if (!(d > 0)) return null;
  const r = d / FF_DIAG;
  return Math.abs(r - 1.0) <= COC_SNAP ? COC_FF_MM : COC_FF_MM * r;
};
function magnification(fr) {
  const f = fl(fr.fl);
  let d = fl(fr.fd_img);
  if (!(d > 0)) d = fl(fr.fd_mm);
  const out = { m: null, src: '', s_obj: NaN, f_eff: f };
  if (!(f > 0)) out.src = 'unknown (no focal length)';
  else if (!(d > 0)) out.src = 'unknown (no focus distance)';
  else if (d < 4.0 * f) out.src = 'unknown (closer than thin-lens limit)';
  else Object.assign(out, { m: f / (d - f), src: 'thin lens from the focus distance', s_obj: d });
  return out;
}
function dofMm(n, c, m) {
  n = fl(n);
  if (m === null || c === null || !(m > 0 && n > 0)) return null;
  return (2.0 * n * c * (1.0 + m)) / (m * m);
}

// Python's math.fsum (Shewchuk's exact partials), for statistics.fmean
function fsum(xs) {
  const partials = [];
  for (let x of xs) {
    let i = 0;
    for (let y of partials) {
      if (Math.abs(x) < Math.abs(y)) [x, y] = [y, x];
      const hi = x + y, lo = y - (hi - x);
      if (lo) partials[i++] = lo;
      x = hi;
    }
    partials.length = i;
    partials.push(x);
  }
  let n = partials.length, hi = 0, lo = 0;
  if (n > 0) {
    hi = partials[--n];
    while (n > 0) {
      const x = hi, y = partials[--n];
      hi = x + y;
      const yr = hi - x;
      lo = y - yr;
      if (lo) break;
    }
    if (n > 0 && ((lo < 0 && partials[n - 1] < 0) || (lo > 0 && partials[n - 1] > 0))) {
      const y = lo * 2, x = hi + y, yr = x - hi;
      if (y === yr) hi = x;
    }
  }
  return hi;
}
const fmean = xs => fsum(xs) / xs.length;

// numpy's pairwise sum of float64 (np.sum, np.mean, np.nanmean)
function pairwise(a, i0, n) {
  if (n < 8) {
    let s = -0.0;
    for (let i = 0; i < n; i++) s += a[i0 + i];
    return s;
  }
  if (n <= 128) {
    const r = [a[i0], a[i0 + 1], a[i0 + 2], a[i0 + 3], a[i0 + 4], a[i0 + 5], a[i0 + 6], a[i0 + 7]];
    let i;
    for (i = 8; i < n - (n % 8); i += 8) for (let k = 0; k < 8; k++) r[k] += a[i0 + i + k];
    let s = r[0] + r[1] + (r[2] + r[3]) + (r[4] + r[5] + (r[6] + r[7]));
    for (; i < n; i++) s += a[i0 + i];
    return s;
  }
  let n2 = Math.floor(n / 2);
  n2 -= n2 % 8;
  return pairwise(a, i0, n2) + pairwise(a, i0 + n2, n - n2);
}
const nanmean = xs => { const v = xs.filter(x => !Number.isNaN(x)); return v.length ? pairwise(v, 0, v.length) / v.length : NaN; };

// fitutil.slope (np.polyfit(x, y, 1)[0]): the least-squares slope, NaN with fewer than 2 points or no spread in x
function slope(x, y) {
  if (x.length < 2 || x.length !== y.length || !x.every(Number.isFinite) || !y.every(Number.isFinite)) return NaN;
  if (Math.max(...x) - Math.min(...x) === 0) return NaN;
  const mx = x.reduce((s, v) => s + v, 0) / x.length, my = y.reduce((s, v) => s + v, 0) / y.length;
  let sxy = 0, sxx = 0;
  for (let i = 0; i < x.length; i++) (sxy += (x[i] - mx) * (y[i] - my)), (sxx += (x[i] - mx) ** 2);
  return sxy / sxx;
}

// stackmap.shots: frames of one focus distance are one shot, ordered by object distance
function shots(rows) {
  const out = [];
  rows.forEach((r, i) => {
    let d = fl(r.fd_img);
    if (!(d > 0)) d = fl(r.fd_mm);
    if (!(d > 0)) return;
    const s = out.find(s => Math.abs(s.fd - d) <= SHOT_TOL_MM);
    if (s) s.frames.push(i);
    else out.push({ frames: [i], fd: d });
  });
  out.sort((a, b) => a.fd - b.fd); // stable, as Python's sort
  for (const s of out) {
    const r = rows[s.frames[0]], mo = magnification(r), c = cocOf(r), m = mo.m, dof = dofMm(r.fnum, c, m);
    Object.assign(s, { m: m === null ? NaN : m, src: mo.src, s_obj: mo.s_obj, f_eff: mo.f_eff, dof: dof === null ? NaN : dof });
  }
  return out;
}

// stackmap.steps
function steps(sh) {
  const out = [];
  for (let k = 0; k + 1 < sh.length; k++) {
    const a = sh[k], b = sh[k + 1], st = Math.abs(b.s_obj - a.s_obj);
    const dof = Number.isFinite(a.dof + b.dof) ? fmean([a.dof, b.dof]) : NaN;
    const cov = st === 0 ? Infinity : dof / st;
    out.push({ a: k, b: k + 1, step: st, dof, coverage: cov, gap: Number.isNaN(cov) ? NaN : !Number.isFinite(cov) || cov >= 1 ? 0.0 : st - dof });
  }
  return out;
}

// stackmap.fit_step
function fitStep(sh) {
  const pts = sh.map((s, k) => [k, s.s_obj, s.dof]).filter(p => Number.isFinite(p[1]));
  if (pts.length < 2) return [NaN, NaN, NaN];
  const sl = slope(pts.map(p => p[0]), pts.map(p => p[1])), dof = nanmean(pts.map(p => p[2]));
  return [Math.abs(sl), dof, sl === 0 ? Infinity : dof / Math.abs(sl)];
}

// stackmap.shot_p: per shot, the highest map p of its frames per chunk (NaN where none)
function shotP(sh, maps) {
  return sh.map(s => {
    const ms = s.frames.map(i => maps[i]).filter(Boolean), row = new Array(ms[0].p.length).fill(NaN);
    for (const m of ms) m.p.forEach((v, c) => { if (v !== null && (Number.isNaN(row[c]) || v > row[c])) row[c] = v; });
    // all NaN: numpy takes the length from the shot's first frame, which fails when that frame's map failed
    if (row.every(Number.isNaN) && !maps[s.frames[0]]) throw new TypeError("'NoneType' object is not subscriptable");
    return row;
  });
}

// Python's round(x, 3) of a float (the exact binary value rounded half to even, as '%.3f')
const round3 = x => Number(pyf(x, 3));

// stackmap.evidence
function evidence(P, thr = SHARP_P) {
  const nC = P.length ? P[0].length : 0, Pf = P.map(r => r.map(v => (Number.isNaN(v) ? -1.0 : v)));
  const best = [], pmax = [];
  for (let c = 0; c < nC; c++) {
    let b = 0;
    for (let k = 1; k < Pf.length; k++) if (Pf[k][c] > Pf[b][c]) b = k; // np.argmax: the first maximum
    best.push(Pf[b][c] >= thr ? b : -1), pmax.push(Pf[b][c]);
  }
  const S = Pf.map(r => r.map(v => v >= thr)), cnt = r => r.filter(Boolean).length, ov = [];
  for (let k = 0; k + 1 < P.length; k++) {
    const n = Math.min(cnt(S[k]), cnt(S[k + 1]));
    ov.push(n ? S[k].filter((v, c) => v && S[k + 1][c]).length / n : NaN);
  }
  let any = 0;
  for (let c = 0; c < nC; c++) if (S.some(r => r[c])) any++;
  return { best, pmax: pmax.map(round3), sharp: S.map(cnt), overlap: ov, covered: nC && P.length ? any / nC : NaN };
}

// stackmap.summary
export function summary(rows, maps, thr) {
  const sh = shots(rows).filter(s => s.frames.some(i => maps[i]));
  if (!sh.length) return null;
  const ref = maps[sh.flatMap(s => s.frames).find(i => maps[i])];
  const P = shotP(sh, maps), ev = evidence(P, thr), st = steps(sh), [step, dof, cov] = fitStep(sh), ov = ev.overlap;
  const ocov = ov.filter((o, i) => Number.isFinite(o) && st[i].coverage >= 1), ogap = ov.filter((o, i) => Number.isFinite(o) && st[i].coverage < 1);
  return {
    chunk: ref.chunk, cols: ref.cols, rows: ref.rows,
    shots: sh.map((s, k) => ({ k, fd: s.fd, s_obj: s.s_obj, m: s.m, dof: s.dof, frames: s.frames, src: s.src })),
    steps: st,
    fit: { step_mm: step, dof_mm: dof, coverage: cov },
    evidence: ev,
    agree: { overlap_covered: ocov.length ? fmean(ocov) : NaN, n_covered: ocov.length, overlap_gap: ogap.length ? fmean(ogap) : NaN, n_gap: ogap.length },
  };
}

// Python's round(v, n) of a float, null when not finite (af_viewer.stack_of num)
const pyRound = (v, n) => (typeof v === 'number' && Number.isFinite(v) ? Number(pyf(v, n)) : null);

// af_viewer.stack_of's burst: the served frames of me's burst in capture order (i; a frame without one as 0)
export const burstRows = (frames, me) => frames.filter(x => x.burst === me.burst).sort((a, b) => (a.i || 0) - (b.i || 0));

// af_viewer.stack_of: the Stack Map reduced to what the page draws for frame index idx of the burst rows; null when
// the burst has one shot
export function stackOf(rows, maps, idx) {
  const sm = summary(rows, maps);
  if (!sm || sm.shots.length < 2) return null;
  const sh = sm.shots, st = sm.steps, ev = sm.evidence;
  const k = sh.find(s => s.frames.includes(idx))?.k;
  if (k === undefined) return null;
  const num = v => pyRound(v, 4), cnum = v => (v === Infinity ? 'inf' : num(v));
  const pick = x => ({ step: cnum(x.step), coverage: cnum(x.coverage), gap: cnum(x.gap) });
  const agree = {};
  for (const [x, v] of Object.entries(sm.agree)) agree[x] = Number.isInteger(v) && (x === 'n_covered' || x === 'n_gap') ? v : num(v);
  return {
    k, n: sh.length, fd: num(sh[k].fd), s_obj: num(sh[k].s_obj), m: num(sh[k].m), dof: num(sh[k].dof),
    prev: k === 0 ? null : pick(st[k - 1]), next: k === st.length ? null : pick(st[k]),
    here: ev.best.map(b => (b === k ? 1 : 0)), sharp_shot: ev.sharp[k], chunks: ev.best.length, covered: num(ev.covered), depth: ev.best,
    fit: Object.fromEntries(Object.entries(sm.fit).map(([x, v]) => [x, num(v)])),
    agree,
  };
}
