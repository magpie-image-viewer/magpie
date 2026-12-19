// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/params.js - the RAW view parameters of a frame, ported from field/rawrender.py and field/rawcrop.py so the
// browser render matches the native one: the tone LUTs (lut, lut_exposure), the camera -> sRGB matrix (rawcrop._rgb_cam,
// rawrender.render_rgb_cam) and the levels. Numbers follow numpy: float64 maths, float32 storage, round half to even.
// The black level is the camera's tag (canon_black); the native viewer measures the dark strip instead
// (rawfeat.measure_frame), so a RAW view here can be a level or two darker or brighter in the deep shadows.

export const LUT_N = 16384; // CRXFAST_RENDER_LUT_N
const EXPOSURE_K = 1.74, KNEE = 0.8; // Matched Tone (rawrender.lut)
const N_EXP = 1.1, C_EXP = 0.1058, TOP_EXP = 275.0; // Exposure Tone (rawrender.lut_exposure)
const XYZ_RGB = [
  [0.412453, 0.35758, 0.180423],
  [0.212671, 0.71516, 0.072169],
  [0.019334, 0.119193, 0.950227],
]; // linear sRGB (D65) -> XYZ
const RGB_CAM_A = [1.7494, -0.7521, 0.003, -0.1954, 1.227, -0.0317, -0.0067, 0.0358, 0.9708].map(Math.fround);
const RGB_CAM_D65 = [1.5943, -0.6238, 0.0295, -0.1738, 1.6337, -0.4599, -0.0171, -0.4444, 1.4615].map(Math.fround);
// CRX cfa_layout -> the 2 x 2 colour phase (0 R, 1 G, 2 B), rawcrop._CRX_PH
export const CRX_PH = { 0: [[0, 1], [1, 2]], 1: [[1, 0], [2, 1]], 2: [[1, 2], [0, 1]], 3: [[2, 1], [1, 0]] };
export const PAD = 2; // rawcrop.PAD: the demosaic margin

// numpy's rint: round half to even
export function rint(x) {
  const f = Math.floor(x), d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}
const clip = (v, a, b) => (v < a ? a : v > b ? b : v);

// the Exposure Tone LUT (rawrender.lut_exposure): grey = TOP_EXP v / (v + 1), v = (y 2^ev / C_EXP) ^ N_EXP
export function lutExposure(ev = 0) {
  const gain = Math.pow(2, Number(ev) || 0), out = new Uint8Array(LUT_N);
  for (let i = 0; i < LUT_N; i++) {
    const y = (i / (LUT_N - 1)) * gain, v = Math.pow(y / C_EXP, N_EXP);
    out[i] = clip(rint((TOP_EXP * v) / (v + 1)), 0, 255);
  }
  return out;
}

// the Matched Tone LUT (rawrender.lut): gain k, a highlight shoulder above KNEE, then the sRGB gamma
export function lutMatched(k = EXPOSURE_K) {
  const out = new Uint8Array(LUT_N), a = (k - KNEE) / (1 - KNEE);
  for (let i = 0; i < LUT_N; i++) {
    let t = (k * i) / (LUT_N - 1);
    if (k > 1 && t > KNEE) t = KNEE + (1 - KNEE) * (1 - Math.pow(1 - clip((t - KNEE) / (k - KNEE), 0, 1), a));
    t = clip(t, 0, 1);
    const v = t <= 0.0031308 ? 12.92 * t : 1.055 * Math.pow(t, 1 / 2.4) - 0.055;
    out[i] = clip(rint(255 * v), 0, 255);
  }
  return out;
}

function inv3(m) {
  // LU with partial pivoting and the reciprocal-pivot scaling of LAPACK dgetf2, then dgetrs on the identity, as
  // numpy.linalg.inv computes it, so the float32 matrix matches the native one bit for bit
  const a = m.map(r => r.slice()), piv = [0, 1, 2];
  for (let j = 0; j < 3; j++) {
    let p = j;
    for (let i = j + 1; i < 3; i++) if (Math.abs(a[i][j]) > Math.abs(a[p][j])) p = i;
    if (p !== j) ([a[p], a[j]] = [a[j], a[p]]), ([piv[p], piv[j]] = [piv[j], piv[p]]);
    const r = 1 / a[j][j];
    for (let i = j + 1; i < 3; i++) a[i][j] *= r;
    for (let i = j + 1; i < 3; i++) for (let k = j + 1; k < 3; k++) a[i][k] -= a[i][j] * a[j][k];
  }
  const out = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (let c = 0; c < 3; c++) {
    const b = piv.map(pi => (pi === c ? 1 : 0)); // row-permuted column c of the identity
    for (let i = 1; i < 3; i++) for (let k = 0; k < i; k++) b[i] -= a[i][k] * b[k];
    for (let i = 2; i >= 0; i--) {
      for (let k = i + 1; k < 3; k++) b[i] -= a[i][k] * b[k];
      b[i] /= a[i][i];
    }
    for (let i = 0; i < 3; i++) out[i][c] = b[i];
  }
  return out;
}

// rawcrop._rgb_cam: white-balanced camera RGB -> linear sRGB from the camera's XYZ -> camera matrix (rows of
// camera <- sRGB normalised to 1, as LibRaw builds it); identity when a row sum is ~0. Row-major 9 float32.
export function rgbCamFromXyz(camXyz) {
  camXyz = camXyz.map(r => r.map(Math.fround)); // float32 in the library: the JSON text holds 9 digits of it
  const cr = [0, 1, 2].map(i => [0, 1, 2].map(j => camXyz[i][0] * XYZ_RGB[0][j] + camXyz[i][1] * XYZ_RGB[1][j] + camXyz[i][2] * XYZ_RGB[2][j]));
  const s = cr.map(r => r[0] + r[1] + r[2]);
  if (!s.every(v => Math.abs(v) > 1e-6)) return [1, 0, 0, 0, 1, 0, 0, 0, 1];
  return inv3(cr.map((r, i) => r.map(v => v / s[i]))).flat().map(Math.fround);
}

// rawcrop._meta: the camera white balance as R, G, B gains with G = 1 (fallback 2, 1, 1.5), float32
export function whiteBalance(camMul) {
  const w = camMul.slice(0, 4).map(Math.fround);
  const ok = w[0] > 0 && w[1] > 0 && w[2] > 0;
  const v = ok ? w : [2, 1, 1.5, 1].map(Math.fround);
  return [Math.fround(v[0] / v[1]), Math.fround(v[1] / v[1]), Math.fround(v[2] / v[1])];
}

// rawrender.render_rgb_cam: between the Illuminant A and D65 matrices by r = wb R / wb B, else the fallback matrix
export function renderRgbCam(wb, fallback) {
  if (!wb || wb.length < 3 || !(wb[2] > 0)) return fallback;
  const r = Math.fround(wb[0] / wb[2]); // numpy: float32 / float32
  const t = clip((0.55 * (1.1 - r)) / (1.1 - 0.54), 0, 0.55);
  if (t <= 0) return fallback;
  const tf = Math.fround(t), uf = Math.fround(1 - t); // numpy 2: a Python float meets a float32 array as float32
  return RGB_CAM_A.map((a, i) => Math.fround(Math.fround(tf * a) + Math.fround(uf * RGB_CAM_D65[i])));
}

// everything crxfast_render needs for the RAW view of a frame from its crxfast info (mw_info_json):
// {box: [x0, y0, x1, y1], black[4] (R, G1, G2, B), white, wb[3], rgbCam[9]}, or {why} when there is no RAW view
export function renderParams(info) {
  if (info.nplanes !== 4 || info.tiles_x * info.tiles_y !== 1 || !(info.cfa_layout in CRX_PH))
    return { why: `unsupported CRX layout (${info.nplanes} planes, ${info.tiles_x} x ${info.tiles_y} tiles)` };
  if (!info.cwidth || !info.cheight) return { why: 'the RAW has no sensor crop for the JPEG (not an R5 II CR3?)' };
  const { cleft: cl, ctop: ct, cwidth: cw, cheight: ch } = info;
  if (cl < PAD || ct < PAD || cl + cw + PAD > info.raw_width || ct + ch + PAD > info.raw_height)
    return { why: 'the JPEG area reaches the edge of the sensor data' };
  const cb = info.canon_black, wb = whiteBalance(info.cam_mul);
  return {
    box: [cl, ct, cl + cw, ct + ch],
    black: [cb[0], cb[1], cb[3], cb[2]].map(Math.fround),
    white: Math.fround(info.maximum),
    wb,
    rgbCam: renderRgbCam(wb, rgbCamFromXyz(info.cam_xyz)),
  };
}
