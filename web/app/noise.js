// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/noise.js - the Blur scale's matched noise (field/blurscale.py: noise_model, white_noise, _disc_otf, _shape,
// add_noise): the grain of the frame on screen, measured on the 512 px region around its AF box, added to the swatches.
// Numerics follow numpy where a mask or a pick depends on them: the YCbCr product and the 16 px block means in float32
// in numpy's order (a row's pairwise sum of 16, rows in turn), the block std in float64 in the same order, np.quantile's
// linear rule in float32, np.median, argsort; local_range and _gblur are field/native's C kernels in the engine
// (focuskern.c, passed in as K). The grain spectrum (quadratic trend, Hann window, 32 px DFT, median over tiles) and c
// are doubles in another order than numpy's BLAS and FFT: equal within about 1e-12 relative. The white noise is this
// module's own generator (xoshiro128** + Box-Muller, swatch.js rng), seeded as native from the frame's signature: the
// same statistics, not numpy's numbers.
import { rng, discKernel, rotation } from './swatch.js';

const f32 = Math.fround;
export const T = 32; // NOISE_T
export const REGION = 512; // NOISE_REGION
export const LEVELS = [0, 40, 80, 130, 180, 230, 256];
export const MIN_BLOCKS = 12;
export const FLAT_Q = 0.35;
export const K_RANGE = 21; // sharp.K_RANGE
const CLIP_HI = 253.5, CLIP_LO = 1.5, CLIP_MAX_PX = 16; // focus_abs.unclipped_blocks
const YCC = [[0.299, 0.587, 0.114], [-0.168736, -0.331264, 0.5], [0.5, -0.418688, -0.081312]];
const YCC32 = YCC.map(r => r.map(f32));
// np.linalg.inv(YCC) as numpy computes it (LAPACK), row-major
export const YCC_INV = [1, -0.0000012188941886925875, 1.4019995886573402, 1, -0.34413567816533663, -0.7141361555818125,
  0.9999999999999998, 1.7720000660738162, 4.062980630914892e-7];

// numpy's pairwise sum (pairwise_sum of the add reduction) of n elements a[off + i st]; r: Math.fround for float32
export function pairwise(a, off, n, st, r = x => x) {
  if (n < 8) {
    let s = 0;
    for (let i = 0; i < n; i++) s = r(s + a[off + i * st]);
    return s;
  }
  if (n <= 128) {
    const p = new Array(8);
    for (let j = 0; j < 8; j++) p[j] = a[off + j * st];
    let i = 8;
    for (; i < n - (n % 8); i += 8) for (let j = 0; j < 8; j++) p[j] = r(p[j] + a[off + (i + j) * st]);
    let s = r(r(r(p[0] + p[1]) + r(p[2] + p[3])) + r(r(p[4] + p[5]) + r(p[6] + p[7])));
    for (; i < n; i++) s = r(s + a[off + i * st]);
    return s;
  }
  let n2 = Math.floor(n / 2);
  n2 -= n2 % 8;
  return r(pairwise(a, off, n2, st, r) + pairwise(a, off + n2 * st, n - n2, st, r));
}
const mean = a => pairwise(a, 0, a.length, 1) / a.length; // float64 .mean() of a contiguous array

// rgb.astype(float32) @ YCC.T.astype(float32): float32, no FMA (numpy's order) -> Float32Array h w 3
export function ycc(rgb, n) {
  const out = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const r = rgb[3 * i], g = rgb[3 * i + 1], b = rgb[3 * i + 2];
    for (let c = 0; c < 3; c++) out[3 * i + c] = f32(f32(f32(r * YCC32[c][0]) + f32(g * YCC32[c][1])) + f32(b * YCC32[c][2]));
  }
  return out;
}

// a.reshape(H/16, 16, W/16, 16).mean((1, 3)) of a[:H, :W] (row stride w, element stride es, offset off) as numpy: per
// block the rows in turn, each a pairwise sum of 16; float32 when r is Math.fround
function blockMean(a, w, es, off, H, W, r) {
  const bh = H / 16, bw = W / 16, out = new (r === f32 ? Float32Array : Float64Array)(bh * bw);
  for (let by = 0; by < bh; by++) {
    for (let bx = 0; bx < bw; bx++) {
      let s = 0;
      for (let y = 0; y < 16; y++) s = r(s + pairwise(a, off + ((by * 16 + y) * w + bx * 16) * es, 16, es, r));
      out[by * bw + bx] = r(s / 256);
    }
  }
  return out;
}
// the same blocks' std (ddof 0) in float64: numpy's _var (mean, deviations squared, their sum, / 256, sqrt)
function blockStd(a, w, H, W) {
  const bh = H / 16, bw = W / 16, out = new Float64Array(bh * bw), d = new Float64Array(256);
  for (let by = 0; by < bh; by++) {
    for (let bx = 0; bx < bw; bx++) {
      let s = 0;
      for (let y = 0; y < 16; y++) s += pairwise(a, (by * 16 + y) * w + bx * 16, 16, 1);
      const m = s / 256;
      for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) { const v = a[(by * 16 + y) * w + bx * 16 + x] - m; d[y * 16 + x] = v * v; }
      let q = 0;
      for (let y = 0; y < 16; y++) q += pairwise(d, y * 16, 16, 1);
      out[by * bw + bx] = Math.sqrt(q / 256);
    }
  }
  return out;
}

// np.quantile(v, q) of float32 values (linear rule; the result float32 as numpy's _lerp with a weak q)
export function quantile32(v, q) {
  const s = Float32Array.from(v).sort(), n = s.length, vi = (n - 1) * q;
  let lo = Math.floor(vi), hi = lo + 1;
  if (vi >= n - 1) lo = hi = n - 1;
  const g = vi - lo, a = s[lo], b = s[hi], d = f32(b - a);
  return g >= 0.5 ? f32(b - f32(d * f32(1 - g))) : f32(a + f32(d * f32(g)));
}
// np.median: the middle value, or the mean of the two middle values (float32 for float32 values)
export function median(v, is32 = false) {
  const s = (is32 ? Float32Array : Float64Array).from(v).sort(), n = s.length, k = n >> 1;
  if (!n) return NaN;
  if (n % 2) return s[k];
  return is32 ? f32(f32(s[k - 1] + s[k]) / 2) : (s[k - 1] + s[k]) / 2;
}

// numpy.interp(x, xp, fp) for one x (numpy's slope rule, the ends clamped)
export function interp(x, xp, fp) {
  const n = xp.length;
  if (Number.isNaN(x)) return NaN;
  if (n === 1) return fp[0];
  if (x < xp[0]) return fp[0];
  if (x > xp[n - 1]) return fp[n - 1];
  if (x === xp[n - 1]) return fp[n - 1];
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xp[m] <= x) lo = m; else hi = m; }
  const sl = (fp[lo + 1] - fp[lo]) / (xp[lo + 1] - xp[lo]);
  let r = sl * (x - xp[lo]) + fp[lo];
  if (Number.isNaN(r)) {
    r = sl * (x - xp[lo + 1]) + fp[lo + 1];
    if (Number.isNaN(r) && fp[lo] === fp[lo + 1]) r = fp[lo];
  }
  return r;
}

// focus_abs._gkernel(1.0): the sigma-1 Gaussian, 7 taps (the values numpy computes)
export const GK = new Float64Array([0.004433048175243745, 0.054005582622414484, 0.2420362293761143, 0.3990502796524549,
  0.2420362293761143, 0.054005582622414484, 0.004433048175243745]);

const COS = new Float64Array(T), SIN = new Float64Array(T);
for (let i = 0; i < T; i++) (COS[i] = Math.cos((2 * Math.PI * i) / T)), (SIN[i] = Math.sin((2 * Math.PI * i) / T));
// |fft2(a)|^2 of a real T x T array (a plain DFT, rows then columns)
function power2(a) {
  const re = new Float64Array(T * T), im = new Float64Array(T * T), out = new Float64Array(T * T);
  for (let y = 0; y < T; y++) {
    for (let v = 0; v < T; v++) {
      let sr = 0, si = 0;
      for (let x = 0; x < T; x++) { const k = (v * x) % T; sr += a[y * T + x] * COS[k]; si -= a[y * T + x] * SIN[k]; }
      re[y * T + v] = sr, im[y * T + v] = si;
    }
  }
  for (let u = 0; u < T; u++) {
    for (let v = 0; v < T; v++) {
      let sr = 0, si = 0;
      for (let y = 0; y < T; y++) {
        const k = (u * y) % T, c = COS[k], s = SIN[k], r = re[y * T + v], i = im[y * T + v];
        sr += r * c + i * s, si += i * c - r * s;
      }
      out[u * T + v] = sr * sr + si * si;
    }
  }
  return out;
}

// _plane_pinv's projection: the least-squares quadratic surface of a T x T tile (normal equations, Gauss-Jordan)
const BASIS = (() => {
  const a = new Float64Array(T * T * 6), m = new Float64Array(36);
  for (let i = 0; i < T; i++) {
    for (let j = 0; j < T; j++) {
      const y = (i - (T - 1) / 2) / T, x = (j - (T - 1) / 2) / T, r = (i * T + j) * 6;
      a.set([1, x, y, x * x, x * y, y * y], r);
    }
  }
  for (let p = 0; p < T * T; p++) for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) m[i * 6 + j] += a[p * 6 + i] * a[p * 6 + j];
  const inv = new Float64Array(36);
  for (let i = 0; i < 6; i++) inv[i * 7] = 1;
  for (let c = 0; c < 6; c++) {
    let pr = c;
    for (let r = c + 1; r < 6; r++) if (Math.abs(m[r * 6 + c]) > Math.abs(m[pr * 6 + c])) pr = r;
    for (let k = 0; k < 6; k++) { [m[c * 6 + k], m[pr * 6 + k]] = [m[pr * 6 + k], m[c * 6 + k]]; [inv[c * 6 + k], inv[pr * 6 + k]] = [inv[pr * 6 + k], inv[c * 6 + k]]; }
    const d = m[c * 7];
    for (let k = 0; k < 6; k++) (m[c * 6 + k] /= d), (inv[c * 6 + k] /= d);
    for (let r = 0; r < 6; r++) {
      if (r === c) continue;
      const f = m[r * 6 + c];
      for (let k = 0; k < 6; k++) (m[r * 6 + k] -= f * m[c * 6 + k]), (inv[r * 6 + k] -= f * inv[c * 6 + k]);
    }
  }
  return { a, inv };
})();
function detrend(t) { // t: T*T values -> t less its quadratic surface
  const { a, inv } = BASIS, at = new Float64Array(6), co = new Float64Array(6), out = new Float64Array(T * T);
  for (let p = 0; p < T * T; p++) for (let i = 0; i < 6; i++) at[i] += a[p * 6 + i] * t[p];
  for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) co[i] += inv[i * 6 + j] * at[j];
  for (let p = 0; p < T * T; p++) { let s = 0; for (let i = 0; i < 6; i++) s += a[p * 6 + i] * co[i]; out[p] = t[p] - s; }
  return out;
}
const HANN = Float64Array.from({ length: T }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (T - 1)));
const WIN = Float64Array.from({ length: T * T }, (_, p) => HANN[Math.floor(p / T)] * HANN[p % T]);
const W2 = mean(WIN.map(v => v * v));
// _gain_hp: |1 - G|^2 on the T grid, G the sigma-1 Gaussian's transfer
export const GAIN_HP = (() => {
  const g = new Float64Array(T), out = new Float64Array(T * T);
  for (let i = 0; i < T; i++) {
    const f = (i < T / 2 ? i : i - T) / T;
    let s = 0;
    for (let j = 0; j < GK.length; j++) s += GK[j] * Math.cos(2 * Math.PI * f * (j - 3));
    g[i] = s;
  }
  for (let u = 0; u < T; u++) for (let v = 0; v < T; v++) out[u * T + v] = (1 - g[u] * g[v]) ** 2;
  return out;
})();

// blurscale.noise_model of a decoded region: rgb (Uint8Array h w 3) or yc (its ycc(), Float32Array), box [x0, y0, x1, y1]
// relative to the region or null, sn the frame's fa_sn (null / NaN / <= 0: the own estimate), orientation; K: the C
// kernels {localRange(y, h, w, k) -> Float32Array, gblur(y, h, w, kernel, r) -> Float64Array}. -> {psd (Float32Array
// 3 T T), xs, sig, sn, c} or null; with steps, also the intermediates; forcePick: the tiles to use (for the checks)
export function noiseModel({ rgb = null, yc = null, h, w }, box, sn, orientation, K, steps = false, forcePick = null) {
  yc = yc || ycc(rgb, h * w);
  const H = Math.floor(h / T) * T, W = Math.floor(w / T) * T;
  if (H < 2 * T || W < 2 * T) return null;
  const y = new Float32Array(h * w);
  for (let i = 0; i < h * w; i++) y[i] = yc[3 * i];
  const bh = H / 16, bw = W / 16, nb = bh * bw, ok = new Uint8Array(nb);
  for (let by = 0; by < bh; by++) {
    for (let bx = 0; bx < bw; bx++) {
      let n = 0;
      for (let i = 0; i < 16; i++) for (let j = 0; j < 16; j++) { const v = y[(by * 16 + i) * w + bx * 16 + j]; if (v > CLIP_HI || v < CLIP_LO) n++; }
      ok[by * bw + bx] = n <= CLIP_MAX_PX ? 1 : 0;
    }
  }
  if (!ok.some(v => v)) return null;
  const lr = K.localRange(y, h, w, K_RANGE), gb = K.gblur(y, h, w, GK, 3);
  const res = new Float64Array(h * w);
  for (let i = 0; i < h * w; i++) res[i] = y[i] - gb[i];
  const rb = blockMean(lr, w, 1, 0, H, W, f32), mb = blockMean(y, w, 1, 0, H, W, f32), hb = blockStd(res, w, H, W);
  for (let i = 0; i < nb; i++) hb[i] /= 0.62;
  const sel = m => { const o = []; for (let i = 0; i < nb; i++) if (m[i]) o.push(i); return o; };
  const qg = quantile32(sel(ok).map(i => rb[i]), FLAT_Q), gflat = ok.map((v, i) => v && rb[i] <= qg ? 1 : 0);
  let bm = new Uint8Array(nb).fill(1);
  if (box) {
    for (let by = 0; by < bh; by++) for (let bx = 0; bx < bw; bx++) {
      const cy = by * 16 + 8, cx = bx * 16 + 8;
      bm[by * bw + bx] = cy >= box[1] && cy <= box[3] && cx >= box[0] && cx <= box[2] ? 1 : 0;
    }
    if (sel(ok.map((v, i) => v & bm[i])).length < 8) bm = new Uint8Array(nb).fill(1);
  }
  const m0 = ok.map((v, i) => v & bm[i]), qo = quantile32(sel(m0).map(i => rb[i]), 0.25), fm = m0.map((v, i) => v && rb[i] <= qo ? 1 : 0);
  const own = median(sel(fm).map(i => hb[i]));
  const st = steps ? { yc, lr, gb, ok, rb, hb, mb, gflat, bm, fm, q_gflat: qg, q_own: qo, own } : null;
  if (!(own > 0)) return steps ? { steps: st, model: null } : null;
  sn = Number.isFinite(sn) && sn > 0 ? sn : own;
  const xs = [], vs = [];
  for (let l = 0; l + 1 < LEVELS.length; l++) {
    const ix = sel(gflat).filter(i => mb[i] >= LEVELS[l] && mb[i] < LEVELS[l + 1]);
    if (ix.length >= MIN_BLOCKS) {
      const v = median(ix.map(i => hb[i]));
      if (v > 0) xs.push(median(ix.map(i => mb[i]), true)), vs.push((v * sn) / own);
    }
  }
  if (!xs.length) xs.push(128), vs.push(sn);
  // the grain spectrum: the flattest quarter of the unclipped 32 px tiles (4 to 64 of them)
  const tb = T / 16, nty = H / T, ntx = W / T, cand = [], rt = new Float32Array(nty * ntx);
  for (let ty = 0; ty < nty; ty++) {
    for (let tx = 0; tx < ntx; tx++) {
      let all = 1, s = 0;
      for (let i = 0; i < tb; i++) {
        let r = 0;
        for (let j = 0; j < tb; j++) (all &= ok[(ty * tb + i) * bw + tx * tb + j]), (r = f32(r + rb[(ty * tb + i) * bw + tx * tb + j]));
        s = f32(s + r);
      }
      rt[ty * ntx + tx] = f32(s / (tb * tb));
      if (all) cand.push(ty * ntx + tx);
    }
  }
  let psd = new Float64Array(3 * T * T), pick = [];
  if (cand.length >= 4) {
    const k = Math.min(64, Math.max(4, Math.floor(cand.length / 4)));
    pick = cand.map((i, o) => [rt[i], o, i]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, k).map(v => v[2]);
    if (forcePick) pick = forcePick; // the checks: native's tiles where ties at the cut were picked in another order
    const ps = [];
    for (const i of pick) {
      const ty = Math.floor(i / ntx), tx = i % ntx, p = new Float64Array(3 * T * T);
      for (let c = 0; c < 3; c++) {
        const t = new Float64Array(T * T);
        for (let a = 0; a < T; a++) for (let b = 0; b < T; b++) t[a * T + b] = yc[((ty * T + a) * w + tx * T + b) * 3 + c];
        const r = detrend(t);
        for (let q = 0; q < T * T; q++) r[q] *= WIN[q];
        const pw = power2(r);
        for (let q = 0; q < T * T; q++) p[c * T * T + q] = pw[q] / (T * T * W2);
      }
      const p0 = pairwise(p, 0, T * T, 1) / (T * T);
      if (p0 > 0) ps.push(p.map(v => v / p0));
    }
    if (ps.length) for (let q = 0; q < 3 * T * T; q++) psd[q] = median(ps.map(p => p[q]));
    for (let c = 0; c < 3; c++) psd[c * T * T] = 0;
  }
  if (!(pairwise(psd, 0, T * T, 1) / (T * T) > 0)) {
    psd.fill(0);
    psd.fill(1, 0, T * T); // no flat tile: white luma noise, no chroma noise
  }
  const p0 = pairwise(psd, 0, T * T, 1) / (T * T);
  for (let q = 0; q < 3 * T * T; q++) psd[q] /= p0;
  const rot = rotation(orientation);
  if (rot === 90 || rot === 270) {
    const t = new Float64Array(3 * T * T);
    for (let c = 0; c < 3; c++) for (let a = 0; a < T; a++) for (let b = 0; b < T; b++) t[c * T * T + b * T + a] = psd[c * T * T + a * T + b];
    psd = t;
  }
  const g = new Float64Array(T * T);
  for (let q = 0; q < T * T; q++) g[q] = psd[q] * GAIN_HP[q];
  const c = 0.62 / Math.sqrt(Math.max(pairwise(g, 0, T * T, 1) / (T * T), 1e-12));
  const model = { psd: Float32Array.from(psd), xs, sig: vs.map(v => v * c), sn, c };
  if (steps) return { steps: { ...st, rt, pick, sn }, model };
  return model;
}

// blurscale.white_noise: n x n x 3 standard normal float32 noise of a seed (this module's generator, see the head)
export function whiteNoise(n, seed) {
  const g = rng(seed >>> 0), out = new Float32Array(n * n * 3);
  for (let i = 0; i < out.length; i++) out[i] = f32(g.normal());
  return out;
}
// the seed native takes from a frame signature: int(sha1(sig)[:8], 16)
export async function seedOf(sig) {
  const h = new Uint8Array(await crypto.subtle.digest('SHA-1', new TextEncoder().encode(sig)));
  return ((h[0] << 24) | (h[1] << 16) | (h[2] << 8) | h[3]) >>> 0;
}

// _disc_otf: |transfer|^2 of blur()'s disc of diameter d on the T x T grid
export function discOtf(d) {
  const out = new Float64Array(T * T), d2 = d * d - 4 / 3;
  if (d2 <= 0) return out.fill(1);
  const { k, h } = discKernel(Math.sqrt(d2)), m = 2 * h + 1;
  if (m > T) return out;
  for (let u = 0; u < T; u++) {
    for (let v = 0; v < T; v++) {
      let sr = 0, si = 0;
      for (let a = 0; a < m; a++) for (let b = 0; b < m; b++) {
        const kk = k[a * m + b];
        if (!kk) continue;
        const q = (((u * (a - h) + v * (b - h)) % T) + T) % T;
        sr += kk * COS[q], si -= kk * SIN[q];
      }
      out[u * T + v] = sr * sr + si * si;
    }
  }
  return out;
}

// _shape: white (n x n, channel c of a n n 3 array) filtered to the power spectrum p (T x T): the zero-phase filter
// real(ifft2(sqrt(p))) centred, as a circular convolution over n (n >= T: the filter never wraps onto itself)
export function shape(white, c, n, p) {
  if (n < T) throw new Error('swatch smaller than the grain tile');
  // h = real(ifft2(sqrt(p))): a separable inverse DFT (columns, then rows)
  const sq = p.map(v => Math.sqrt(Math.max(v, 0))), re = new Float64Array(T * T), im = new Float64Array(T * T), hf = new Float64Array(T * T);
  for (let u = 0; u < T; u++) {
    for (let x = 0; x < T; x++) {
      let sr = 0, si = 0;
      for (let v = 0; v < T; v++) { const k = (v * x) % T; sr += sq[u * T + v] * COS[k], si += sq[u * T + v] * SIN[k]; }
      re[u * T + x] = sr, im[u * T + x] = si;
    }
  }
  for (let y = 0; y < T; y++) {
    for (let x = 0; x < T; x++) {
      let s = 0;
      for (let u = 0; u < T; u++) { const k = (u * y) % T; s += re[u * T + x] * COS[k] - im[u * T + x] * SIN[k]; }
      hf[y * T + x] = s / (T * T);
    }
  }
  // the circular convolution over n: out[i, j] = sum over a, b in [-T/2, T/2) of h[a mod T, b mod T] w[i - a, j - b]
  // (indices mod n), as a correlation of the flipped filter g[ka, kb] = h[(T/2 - 1 - ka) mod T, ...] with the wrapped
  // white noise wp[y, x] = w[(y - T/2 + 1) mod n, (x - T/2 + 1) mod n], (n + T - 1)^2
  const m = n + T - 1, wp = new Float64Array(m * m), g = new Float64Array(T * T), o = T / 2 - 1;
  for (let y = 0; y < m; y++) for (let x = 0; x < m; x++) wp[y * m + x] = white[((((y - o) % n) + n) % n * n + ((((x - o) % n) + n) % n)) * 3 + c];
  for (let a = 0; a < T; a++) for (let b = 0; b < T; b++) g[a * T + b] = hf[((o - a + T) % T) * T + ((o - b + T) % T)];
  const out = new Float64Array(n * n);
  for (let i = 0; i < n; i++) {
    for (let ka = 0; ka < T; ka++) {
      const gr = ka * T, wr = (i + ka) * m;
      for (let j = 0; j < n; j++) {
        let s = 0;
        const w0 = wr + j;
        for (let kb = 0; kb < T; kb++) s += g[gr + kb] * wp[w0 + kb];
        out[i * n + j] += s;
      }
    }
  }
  return out;
}

// blurscale.add_noise + swatch_rgb's last step: s the swatch in sRGB 8-bit units (Float32Array n n 3, swatch.js
// swatchRgb float), blurred by a disc of diameter d; noise {white, target, ref (null: a pattern)} -> Uint8Array n n 3
export function addNoise(s, n, d, { white, target: t, ref: r }) {
  const N = n * n, lum = new Float64Array(N);
  for (let i = 0; i < N; i++) lum[i] = s[3 * i] * YCC[0][0] + s[3 * i + 1] * YCC[0][1] + s[3 * i + 2] * YCC[0][2];
  const lm = median(lum), st = interp(lm, t.xs, t.sig), out = new Uint8Array(N * 3);
  if (!(st > 0)) { // returned as is: lin_to_srgb's float32 rounding
    for (let i = 0; i < 3 * N; i++) { const v = f32(s[i] + 0.5); out[i] = v >= 255 ? 255 : v > 0 ? Math.trunc(v) : 0; }
    return out;
  }
  const pAdd = new Float64Array(3 * T * T);
  for (let q = 0; q < 3 * T * T; q++) pAdd[q] = st * st * t.psd[q];
  if (r) {
    const sr = interp(lm, r.xs, r.sig), sr2 = f32(sr * sr), otf = discOtf(d);
    for (let q = 0; q < 3 * T * T; q++) pAdd[q] = Math.max(pAdd[q] - f32(sr2 * r.psd[q]) * otf[q % (T * T)], 0);
  }
  const nz = [0, 1, 2].map(c => shape(white, c, n, pAdd.subarray(c * T * T, (c + 1) * T * T)));
  for (let i = 0; i < N; i++) {
    const k = interp(lum[i], t.xs, t.sig) / st, a = nz[0][i] * k, b = nz[1][i] * k, c = nz[2][i] * k;
    for (let ch = 0; ch < 3; ch++) {
      const v = s[3 * i + ch] + (a * YCC_INV[ch * 3] + b * YCC_INV[ch * 3 + 1] + c * YCC_INV[ch * 3 + 2]) + 0.5;
      out[3 * i + ch] = v >= 255 ? 255 : v > 0 ? Math.trunc(v) : 0;
    }
  }
  return out;
}
