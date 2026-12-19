// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/burstcols.js - the rest of field/burst.py in the browser: analyse (box_geometry, box_behaviour, focus_distance,
// focus_scores; group is bursts.js), verdicts and the score part of summarise, plus the per-frame columns the native reply
// fills for a frame the browser does not run the subject stage on (af_target, cr3compat.af_note, the subject and JPEG
// box columns as NaN / 0). Rows are bursts.js group() rows (burst and capture order, _ts) with the first-pass columns
// (box_es*, ring_es*, box_mb, gdesc, mbox) still in.
const SHARP = 0.75, REF_Q = 0.75, MB_EX = 0.15, BG = 1.25, REV_DOF = 0.5, REV_NOISE = 0.25, FREEZE_RUN = 2, FREEZE_OUT = 0.025;
const FLOORS = [60, 40, 25], KIND_WIN = 5, MIN_REF = 5, MIN_GROUP = 8;
const FD_LAG = { cr3: 2.5, jpg: 2.5, orf: 0.0 };
const FF_DIAG = Math.hypot(36.0, 24.0), COC_FF_MM = 0.03, COC_SNAP = 0.01;
export const NO_TARGET_WHY = 'No target: this frame has no single AF box and no subject is selected. Run subject detection (T) to rate it.';

const fin = x => typeof x === 'number' && isFinite(x);
const f64 = v => { if (v === null || v === undefined || v === '' || typeof v === 'boolean') return NaN; const x = Number(v); return isFinite(x) ? x : NaN; };
const byBurst = rows => Map.groupBy(rows, r => r.burst);

// numpy / pandas helpers: median and the linear quantile of the finite values (NaN when none)
function quantile(v, q) {
  const s = v.filter(fin).sort((a, b) => a - b), n = s.length;
  if (!n) return NaN;
  const h = (n - 1) * q, lo = Math.floor(h), t = h - lo;
  if (lo + 1 >= n) return s[n - 1];
  const a = s[lo], b = s[lo + 1], d = b - a;
  return t >= 0.5 ? b - d * (1 - t) : a + d * t; // numpy _lerp
}
function median(v) {
  const s = v.filter(fin).sort((a, b) => a - b), n = s.length;
  if (!n) return NaN;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
}

// burst._boxes
function boxes(s) {
  if (typeof s !== 'string' || !s) return [];
  const out = [];
  for (const b of s.split(';')) {
    if (!b.trim()) continue;
    const v = b.split(',').map(x => (x.trim() === '' ? NaN : Number(x)));
    if (v.length === 4 && !v.some(x => Number.isNaN(x))) out.push(v);
  }
  return out;
}

// burst.box_geometry
function boxGeometry(df) {
  for (const r of df) {
    const bs = boxes(r.af_boxes), bm = boxes(r.mbox);
    const b = bs.length === 1 ? bs : bm.length === 1 ? bm : bs;
    if (b.length === 1) {
      const [x0, y0, x1, y1] = b[0];
      r._cx = (x0 + x1) / 2; r._cy = (y0 + y1) / 2; r._w = x1 - x0; r._h = y1 - y0;
    } else r._cx = r._cy = r._w = r._h = NaN;
    const sq = Math.abs(r._w - r._h) <= 0.02 * Math.max(r._w, r._h);
    r.box_kind = r.af_mode !== 'single' ? 'lost' : sq ? 'head' : 'body';
    r.box_size = Number.isNaN(r._w) || Number.isNaN(r._h) ? NaN : Math.max(r._w, r._h);
    r.box_size_img = r.box_size / f64(r.img_w);
    r.kind_flip = 0;
    r.box_kind_s = r.box_kind;
  }
  for (const g of byBurst(df).values()) {
    const s = g.filter(r => r.af_mode === 'single');
    if (s.length < 2) continue;
    const k = s.map(r => (r.box_kind === 'head' ? 1 : 0));
    for (let j = 1; j < s.length; j++) s[j].kind_flip = k[j] !== k[j - 1] ? 1 : 0;
    const h = Math.floor(KIND_WIN / 2);
    s.forEach((r, j) => {
      let sum = 0, c = 0;
      for (let q = Math.max(0, j - h); q <= Math.min(s.length - 1, j + h); q++) (sum += k[q]), c++;
      const sm = sum / c;
      r.box_kind_s = sm > 0.5 ? 'head' : sm < 0.5 ? 'body' : r.box_kind;
    });
  }
}

// burst._outside_change
function outsideChange(a, r, thr = 6.0) {
  const A = a.gdesc, C = r.gdesc, gw = 32, gh = 22;
  if (!Array.isArray(A) || !Array.isArray(C) || A.length !== C.length || A.length !== gw * gh) return NaN;
  let bx = boxes(r.af_boxes);
  if (!bx.length) bx = boxes(r.mbox);
  const iw = f64(r.img_w), ih = f64(r.img_h);
  if (!bx.length || !(iw > 0) || !(ih > 0)) return NaN;
  const cw = iw / gw, ch = ih / gh, m = new Uint8Array(gw * gh).fill(1);
  for (const [x0, y0, x1, y1] of bx) {
    const ya = Math.max(0, Math.floor(y0 / ch) - 1), yb = Math.floor(y1 / ch) + 2;
    const xa = Math.max(0, Math.floor(x0 / cw) - 1), xb = Math.floor(x1 / cw) + 2;
    for (let y = ya; y < Math.min(yb, gh); y++) for (let x = xa; x < Math.min(xb, gw); x++) m[y * gw + x] = 0;
  }
  let n = 0, hit = 0;
  for (let i = 0; i < gw * gh; i++) if (m[i]) (n++), (hit += Math.abs(f64(C[i]) - f64(A[i])) > thr ? 1 : 0);
  return n ? hit / n : NaN;
}

// burst.box_behaviour (content_corr / content_mad are not served: left out)
function boxBehaviour(df) {
  for (const r of df) Object.assign(r, { jump: 0, frozen: 0, box_same: 0, box_run: 0, box_speed: NaN, out_change: NaN });
  for (const g of byBurst(df).values()) {
    let anchor = null, run = 0, prev = null;
    for (const r of g) {
      if (r.af_mode !== 'single') { anchor = null; run = 0; prev = null; continue; }
      const dt = f64(r.dt_ms);
      if (prev === null || dt > 100) { anchor = r; run = 0; prev = r; continue; }
      const p = prev, d = Math.hypot(r._cx - p._cx, r._cy - p._cy);
      r.box_speed = dt && dt > 0 ? d / (dt / 1000) : NaN;
      if (d > 0.5 * (r.box_size + p.box_size)) r.jump = 1;
      if (r.af_boxes === p.af_boxes) {
        run += 1;
        r.box_same = 1;
        const oc = outsideChange(anchor, r);
        r.out_change = oc;
        if (run >= FREEZE_RUN && fin(oc) && oc > FREEZE_OUT) r.frozen = 1;
      } else (anchor = r), (run = 0);
      r.box_run = run;
      prev = r;
    }
  }
}

// optics.magnification / coc_mm / dof_mm for burst._dof_series (s: the focus distance, fd_img else fd_mm)
function dofOf(r, s) {
  const f = f64(r.fl), n = f64(r.fnum), diag = f64(r.sensor_diag);
  const m = f > 0 && s > 0 && !(s < 4.0 * f) ? f / (s - f) : null;
  const d = diag > 0 ? diag : null;
  const c = d === null ? null : Math.abs(d / FF_DIAG - 1.0) <= COC_SNAP ? COC_FF_MM : COC_FF_MM * (d / FF_DIAG);
  r.mag = m === null ? NaN : m;
  r.coc_mm = c === null ? NaN : c;
  r.sensor_mm = d === null ? NaN : d;
  return m === null || c === null || !(m > 0 && n > 0) ? NaN : (2.0 * n * c * (1.0 + m)) / (m * m);
}

// numpy.gradient(f, t) with edge_order 1 (t: the sample positions), in numpy's order of operations
function gradient(f, t) {
  const n = f.length, out = new Array(n), dx = [];
  for (let i = 1; i < n; i++) dx.push(t[i] - t[i - 1]);
  for (let i = 1; i < n - 1; i++) {
    const dx1 = dx[i - 1], dx2 = dx[i];
    const a = -dx2 / (dx1 * (dx1 + dx2)), b = (dx2 - dx1) / (dx1 * dx2), c = dx1 / (dx2 * (dx1 + dx2));
    out[i] = a * f[i - 1] + b * f[i] + c * f[i + 1];
  }
  out[0] = (f[1] - f[0]) / dx[0];
  out[n - 1] = (f[n - 1] - f[n - 2]) / dx[n - 2];
  return out;
}

// burst.focus_distance
function focusDistance(df) {
  for (const r of df) {
    const lf = String(r.file).toLowerCase();
    r._lag = FD_LAG[/\.(jpg|jpeg)$/.test(lf) ? 'jpg' : /\.orf$/.test(lf) ? 'orf' : 'cr3'];
    r.fd_img = NaN;
  }
  for (const lag of [...new Set(df.map(r => r._lag))]) {
    const lo = Math.floor(lag), f = lag - lo;
    for (const g of byBurst(df.filter(r => r._lag === lag)).values()) {
      const fd = g.map(r => f64(r.fd_mm)), at = j => (j < g.length ? fd[j] : NaN);
      g.forEach((r, j) => { const a = at(j + lo); r.fd_img = f === 0 ? a : (1 - f) * a + f * at(j + lo + 1); });
    }
  }
  for (const r of df) r.dof_mm = dofOf(r, Number.isNaN(r.fd_img) ? f64(r.fd_mm) : r.fd_img);
  for (const r of df) (r.fd_rev = 0), (r.fd_vel = NaN);
  for (const g0 of byBurst(df).values()) {
    const g = g0.filter(r => fin(r.fd_img));
    if (g.length < 3) continue;
    const t = g.map(r => r._ts), x = g.map(r => r.fd_img);
    const v = new Set(t).size === t.length ? gradient(x, t) : g.map(() => NaN);
    g.forEach((r, j) => (r.fd_vel = v[j]));
    const dof = median(g.map(r => r.dof_mm));
    const ext = [0];
    let dir = 0;
    for (let k = 1; k < x.length; k++) {
      const step = x[k] - x[ext[ext.length - 1]];
      if (dir === 0) {
        if (Math.abs(step) >= REV_NOISE * dof) (dir = Math.sign(step)), ext.push(k);
        continue;
      }
      if (Math.sign(x[k] - x[ext[ext.length - 1]]) === dir) ext[ext.length - 1] = k;
      else if (Math.abs(x[k] - x[ext[ext.length - 1]]) >= REV_NOISE * dof) (dir = -dir), ext.push(k);
    }
    for (let j = 1; j < ext.length - 1; j++)
      if (Math.abs(x[ext[j]] - x[ext[j - 1]]) >= REV_DOF * dof && Math.abs(x[ext[j + 1]] - x[ext[j]]) >= REV_DOF * dof) g[ext[j]].fd_rev = 1;
  }
}

// burst.focus_scores
function focusScores(df) {
  for (const g of byBurst(df).values()) {
    let m = g.filter(r => r.af_mode === 'single');
    if (!m.length) m = g;
    let fl = FLOORS[FLOORS.length - 1];
    for (const f of FLOORS) {
      fl = f;
      if (m.filter(r => fin(f64(r['box_es' + f]))).length / m.length >= 0.7) break;
    }
    for (const r of g) (r.floor = fl), (r.es = f64(r['box_es' + fl])), (r.ring_es = f64(r['ring_es' + fl]));
  }
  // the fallback groups of a short burst (one folder: dir is the same for every row): optics (lens + extender, f-number,
  // picture style, sharpening), else the style, else the folder; any injective key text does
  const fn1 = r => { const x = f64(r.fnum); return Number.isNaN(x) ? 'nan' : String(Math.round(x * 10) / 10); };
  // the RFLensType column (every native row has it: meta.TEXT_TAGS, None where the body has no such tag)
  const lens = r => (r.RFLensType == null ? 'None' : String(r.RFLensType));
  const style = r => String(r.PictureStyle ?? '') + ' ' + String(r.Sharpness ?? '');
  const levels = [['optics', r => JSON.stringify([lens(r), fn1(r), style(r)])], ['style', r => style(r)], ['folder', () => '']];
  for (const r of df) (r.es_ref = NaN), (r.ref_scope = '');
  const tracked = df.filter(r => r.af_mode === 'single' && fin(r.es));
  const refs = levels.map(([name, key]) => {
    const tab = new Map();
    for (const [k, v] of Map.groupBy(tracked, key)) tab.set(k, [v.length, quantile(v.map(r => r.es), REF_Q)]);
    return [name, key, tab];
  });
  for (const g of byBurst(df).values()) {
    const s = g.filter(r => r.af_mode === 'single' && fin(r.es));
    if (s.length >= MIN_REF) {
      const q = quantile(s.map(r => r.es), REF_Q);
      for (const r of g) (r.es_ref = q), (r.ref_scope = 'burst');
      continue;
    }
    for (const r of g)
      for (const [name, key, tab] of refs) {
        const e = tab.get(key(r));
        if (e && e[0] >= MIN_GROUP) { r.es_ref = e[1]; r.ref_scope = name; break; }
      }
  }
  for (const r of df) {
    r.es_rel = r.es / r.es_ref;
    r.bg_ratio = r.ring_es / r.es;
    r.ring_rel = NaN; r.bg_rel = NaN; r.mb_ex = NaN;
  }
  for (const g of byBurst(df).values()) {
    const sharp = g.filter(r => r.es_rel >= SHARP && r.af_mode === 'single');
    if (sharp.length >= 3) {
      const rm = median(sharp.map(r => r.ring_es)), bm = median(sharp.map(r => r.bg_ratio));
      for (const r of g) (r.ring_rel = r.ring_es / rm), (r.bg_rel = r.bg_ratio / bm);
    }
    const mb0 = sharp.length >= 3 ? median(sharp.map(r => f64(r.box_mb))) : median(g.map(r => f64(r.box_mb)));
    for (const r of g) r.mb_ex = f64(r.box_mb) - mb0;
  }
  for (const r of df) r.smear_px = r.box_speed * f64(r.exp_s);
}

// cr3compat.af_note
function afNote(r) {
  const g = k => (typeof r[k] === 'string' ? r[k] : '');
  const mode = g('af_mode'), model = g('Model') || 'this camera';
  if (mode === 'single') return '';
  if (mode === 'multi') return g('focus_pts') ? '' : 'No AF point in focus recorded (' + model + ')';
  const area = g('AFAreaMode'), fm = g('FocusMode');
  const why = !area ? 'no AF information found in the maker notes' : area.startsWith('Off') || fm.startsWith('Manual') ? 'manual focus'
    : area.startsWith('Unknown') ? 'AF area mode not recognised (' + area + ')' : 'the camera recorded no AF area for this frame';
  return 'AF data not available for ' + model + ': ' + why;
}

// burst.analyse after group (before the score: a frame's own columns and its burst's), with af_target's zone columns for a
// folder with no selection and the af_note
export function analyse(df) {
  for (const c of ['box_es25', 'box_es40', 'box_es60', 'ring_es25', 'ring_es40', 'ring_es60', 'box_mb', 'fd_mm']) for (const r of df) if (c in r) r[c] = f64(r[c]);
  boxGeometry(df);
  boxBehaviour(df);
  focusDistance(df);
  focusScores(df);
  for (const r of df) {
    delete r._cx; delete r._cy; delete r._w; delete r._h; delete r._lag;
    Object.assign(r, { zone_box: '', zone_src: '', roi_src: '', roi_mask: null, roi_poly: '', zone_hold: '', cam_box: '' });
    r.zone_why = r.af_mode === 'multi' || r.af_mode === 'none' ? NO_TARGET_WHY : '';
    r.af_note = afNote(r);
  }
}

// burst.verdicts' verdict column (level is score.js's); lost = no single box or an Empty Target frame
export function verdicts(df) {
  for (const r of df) {
    const lost = r.af_mode !== 'single' || !!(r.tg_state ?? '');
    let v = 'soft';
    if (r.bg_rel >= BG && r.ring_rel >= 1.0) v = 'bg';
    if (r.mb_ex >= MB_EX) v = 'motion';
    if (r.es_rel >= SHARP) v = 'sharp';
    if (!fin(r.es_rel)) v = 'nodata';
    if (lost) v = 'lost';
    r.verdict = v;
  }
}

// fitutil.slope: least-squares slope, NaN with < 2 points, a non-finite value or no spread in x
function slope(x, y) {
  const n = x.length;
  if (n < 2 || n !== y.length || !x.every(fin) || !y.every(fin) || Math.max(...x) - Math.min(...x) === 0) return NaN;
  let mx = 0, my = 0;
  for (let i = 0; i < n; i++) (mx += x[i]), (my += y[i]);
  (mx /= n), (my /= n);
  let sxy = 0, sxx = 0;
  for (let i = 0; i < n; i++) (sxy += (x[i] - mx) * (y[i] - my)), (sxx += (x[i] - mx) ** 2);
  return sxy / sxx;
}

// the analysis part of burst.summarise (sums: the bursts.js summarise rows, completed in place; one folder)
export function summariseMore(df, sums) {
  const by = byBurst(df);
  for (const b of sums) {
    const g = by.get(b.burst), r0 = g[0], s = g.filter(r => r.af_mode === 'single');
    const dur = f64(g[g.length - 1].t_ms);
    const fdr = g.map(r => (Number.isNaN(r.fd_img) ? f64(r.fd_mm) : r.fd_img));
    const fd = fdr.filter(fin), tsx = g.filter((r, j) => fin(fdr[j])).map(r => r._ts - r0._ts);
    const kf = g.reduce((a, r) => a + r.kind_flip, 0), fz = g.find(r => r.frozen === 1);
    Object.assign(b, {
      floor: r0.floor, es_ref: r0.es_ref, ref_scope: r0.ref_scope,
      head_share: s.length ? s.filter(r => r.box_kind === 'head').length / s.length : NaN,
      frozen: g.reduce((a, r) => a + r.frozen, 0), first_frozen_ms: fz ? f64(fz.t_ms) : NaN,
      jumps: g.reduce((a, r) => a + r.jump, 0), kind_flips: kf,
      kind_flips_per_s: g.length > 1 ? kf / Math.max(dur / 1000, 1e-3) : NaN,
      fd_start_m: fd.length ? fd[0] / 1000 : NaN, fd_end_m: fd.length ? fd[fd.length - 1] / 1000 : NaN,
      fd_slope_mm_s: fd.length >= 3 ? slope(tsx, fd) : NaN,
      fd_rev: g.reduce((a, r) => a + r.fd_rev, 0),
      dof_mm: median(g.map(r => r.dof_mm)), smear_med_px: median(g.map(r => r.smear_px)), mb_med: median(g.map(r => f64(r.box_mb))),
    });
  }
  const med = median(sums.filter(b => b.ref_scope === 'burst').map(b => b.es_ref));
  for (const b of sums) {
    b.ref_vs_folder = b.es_ref / med;
    b.ref_low = b.ref_vs_folder < 0.8 ? 1 : 0;
  }
}

// the subject-stage and JPEG-box columns of a frame the browser rates on its AF box only: NaN, 0 counts and '' for subj_box
// on a single-box frame (boxbackend measured it), null on the others (as the native reply with the detector off)
const SUBJ_NAN = ['fa_s_conf', 'fa_s_iou', 'fa_s_off', 'fa_s_cov', 'fa_s_tile75', 'fa_s_hf', 'fa_s_ob', 'fa_s_ob25', 'fa_s_obz', 'fa_s_bb', 'fa_z_tile75', 'fa_z_hf', 'fa_s_bf25', 's_mode',
  'lib_es_c50', 'lib_es_n50', 'lib_ob_med', 'lib_ob_q25', 'lib_noise_ref', 'lib_p_tex', 'fa_sm_zone', 'fa_sm_tiles_q', 'fa_sm_rej', 'fa_sm_tiles_rej', 'fa_sm_tiles_meas',
  'gd_z', 'gd_rel', 'rgd_ok', 'rgd_ref', 'rgd_why', 'mg_p_base', 'bl_x', 'bl_rel', 'bl_term'];
const SUBJ_ZERO = ['fa_s_mask', 'fa_s_tiles', 'fa_s_obn', 'fa_s_bbn', 'fa_z_tiles', 'fa_s_bfn', 'lib_tiles_c', 'lib_tiles_total', 'lib_ob_n', 'lib_tx_ok'];
export function subjectFill(r) {
  const box = r.af_mode === 'single';
  for (const k of SUBJ_NAN) if (!(k in r)) r[k] = null;
  for (const k of SUBJ_ZERO) if (!(k in r)) r[k] = box ? 0 : null;
  if (!('subj_box' in r)) r.subj_box = box ? '' : null;
}
