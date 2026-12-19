// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/optics.js - field/optics.py in the browser: the sensor diagonal of a frame row, the pixel pitch, the circle
// of confusion, the thin-lens magnification, the effective f-number and the depth of field. Read by the Stack Map
// (focusmap.js) and the Blur scale (blurscale.js). Units: mm for lengths, um for the pitch.

export const FF_DIAG = Math.sqrt(36 * 36 + 24 * 24); // math.hypot(36.0, 24.0), correctly rounded on both sides
export const COC_FF_MM = 0.03; // circle of confusion of a full-frame sensor
export const COC_SNAP = 0.01; // a diagonal within 1 % of full frame gives exactly COC_FF_MM
export const SRC_TAGS = 'sensor size tags of the file (maker note FocalPlaneDiagonal or EXIF focal-plane resolution)';

// optics._f: Python float() of a row value, NaN when missing or not finite (null is NaN here, not 0)
export const fl = v => {
  if (v === null || v === undefined || v === '' || typeof v === 'boolean') return NaN;
  const x = Number(v);
  return Number.isFinite(x) ? x : NaN;
};

// optics.sensor: [diagonal in mm or null, source text] of the frame row's sensor
export function sensor(fr) {
  const d = fl((fr || {}).sensor_diag);
  return d > 0 ? [d, SRC_TAGS] : [null, 'no sensor size in the file'];
}

// optics.pitch_from_diag: pixel pitch in um of a w x h image whose area has diagonal diag (mm), or NaN
export function pitchFromDiag(diag, w, h) {
  if (!(diag && w && h && diag > 0)) return NaN;
  return (1000.0 * diag) / Math.sqrt(w * w + h * h);
}

// optics.coc_mm: 0.03 mm for a full-frame diagonal, else scaled by the diagonal; null when unknown
export function cocMm(diag) {
  if (!(diag && diag > 0)) return null;
  const r = diag / FF_DIAG;
  return Math.abs(r - 1.0) <= COC_SNAP ? COC_FF_MM : COC_FF_MM * r;
}
export const cocOf = fr => cocMm(sensor(fr)[0]);

// optics.magnification: {m (null when unknown), src, s_obj (mm), f_eff (mm)} from fl and fd_img, else fd_mm
export function magnification(fr) {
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

// optics.n_eff: N (1 + m); null when m is unknown
export function nEff(n, m) {
  n = fl(n);
  return m !== null && Number.isFinite(n) ? n * (1.0 + m) : null;
}

// optics.dof_mm: total depth of field in mm for f-number n, circle of confusion c (mm) and magnification m
export function dofMm(n, c, m) {
  n = fl(n);
  if (m === null || c === null || !(m > 0 && n > 0)) return null;
  return (2.0 * n * c * (1.0 + m)) / (m * m);
}
