// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/swatch.js - the Blur scale swatches (field/blurscale.py, the swatch half; the numbers are in blurscale.js):
// the reference crop at 100 % from a frame's full-size JPEG around its AF box (_region, pick_window, crop_reference),
// the disc blur in linear light (disc_kernel, blur, swatch_rgb), the procedural patterns (pattern) and the PNG.
// Numerics follow numpy: pick_window runs in float32 in numpy's order (Math.fround at every step), so the window is the
// same one; the blur is a direct convolution in doubles over the swatch (numpy: a circular float32 FFT over the padded
// crop; the kernel never reaches the padding's far side, so the two differ only by rounding: within 1 of 255).
// Patterns: star and lines as native, pixel for pixel; texture and small print are drawn alike, not the same (numpy's
// generator and Pillow's font are not reproduced).
import { PAD } from './blurscale.js';

const f32 = Math.fround;

// Python's round(v) to an int: ties to even
export function pyRoundInt(v) {
  const f = Math.floor(v), d = v - f;
  return d > 0.5 ? f + 1 : d < 0.5 ? f : f % 2 === 0 ? f : f + 1;
}

// blurscale._region: the decoded JPEG region around box [x0, y0, x1, y1] (JPEG px) for an n px window: the box plus n / 2
// on each side, at most 2 halfMax per axis, at least n (when the image is). -> [rx0, ry0, rx1, ry1]; throws when the image
// is smaller than n
export function jpegRegion(W, H, box, n, halfMax = 640) {
  const [x0, y0, x1, y1] = box.map(pyRoundInt);
  const cx = Math.floor((x0 + x1) / 2), cy = Math.floor((y0 + y1) / 2);
  let hw = Math.max(Math.floor((x1 - x0) / 2), 0) + Math.floor(n / 2) + 1, hh = Math.max(Math.floor((y1 - y0) / 2), 0) + Math.floor(n / 2) + 1;
  hw = Math.min(hw, halfMax), hh = Math.min(hh, halfMax);
  let rx0 = Math.max(0, cx - hw), ry0 = Math.max(0, cy - hh), rx1 = Math.min(W, cx + hw), ry1 = Math.min(H, cy + hh);
  if (rx1 - rx0 < n) [rx0, rx1] = rx1 - n >= 0 ? [rx1 - n, rx1] : [0, Math.min(W, n)];
  if (ry1 - ry0 < n) [ry0, ry1] = ry1 - n >= 0 ? [ry1 - n, ry1] : [0, Math.min(H, n)];
  if (rx1 - rx0 < n || ry1 - ry0 < n) throw new Error('image smaller than the swatch');
  return [rx0, ry0, rx1, ry1];
}

// blurscale.pick_window: top-left [y, x] of the size x size window of rgb (h x w x 3 bytes) with the most detail (the
// luma's gradient energy) whose centre lies in box [x0, y0, x1, y1] (relative to rgb); float32 as numpy. (No subject
// mask: the browser has no tracker.)
export function pickWindow(rgb, h, w, size, box) {
  const g = new Float32Array(h * w), e = new Float32Array(h * w);
  for (let i = 0, p = 0; i < h * w; i++, p += 3) g[i] = f32(f32(f32(rgb[p] + rgb[p + 1]) + rgb[p + 2]) / 3);
  for (let y = 0; y < h; y++) for (let x = 1; x < w; x++) e[y * w + x] = Math.abs(f32(g[y * w + x] - g[y * w + x - 1]));
  for (let y = 1; y < h; y++) for (let x = 0; x < w; x++) e[y * w + x] = f32(e[y * w + x] + Math.abs(f32(g[y * w + x] - g[(y - 1) * w + x])));
  // ii = pad(e.cumsum(0).cumsum(1)), (h + 1) x (w + 1), sequential float32 sums
  const c0 = new Float32Array(h * w);
  for (let x = 0; x < w; x++) { let s = 0; for (let y = 0; y < h; y++) c0[y * w + x] = s = f32(s + e[y * w + x]); }
  const W1 = w + 1, ii = new Float32Array((h + 1) * W1);
  for (let y = 0; y < h; y++) { let s = 0; for (let x = 0; x < w; x++) ii[(y + 1) * W1 + x + 1] = s = f32(s + c0[y * w + x]); }
  const SH = h - size + 1, SW = w - size + 1, [bx0, by0, bx1, by1] = box;
  let any = false;
  const inY = new Uint8Array(SH), inX = new Uint8Array(SW);
  for (let y = 0; y < SH; y++) inY[y] = y + size / 2 >= by0 && y + size / 2 <= by1 ? 1 : 0;
  for (let x = 0; x < SW; x++) inX[x] = x + size / 2 >= bx0 && x + size / 2 <= bx1 ? 1 : 0;
  for (let y = 0; y < SH && !any; y++) for (let x = 0; x < SW; x++) if (inY[y] && inX[x]) { any = true; break; }
  let best = -Infinity, by = 0, bx = 0;
  for (let y = 0; y < SH; y++) {
    for (let x = 0; x < SW; x++) {
      let s = f32(f32(f32(ii[(y + size) * W1 + x + size] - ii[y * W1 + x + size]) - ii[(y + size) * W1 + x]) + ii[y * W1 + x]);
      if (any && !(inY[y] && inX[x])) s = -1;
      if (s > best) (best = s), (by = y), (bx = x);
    }
  }
  return [by, bx];
}

export const ROT = { 90: -1, 180: 2, 270: 1 }; // np.rot90 k of the display rotation (CW degrees)
export function rotation(o) {
  o = o || '';
  return o.includes('90 CW') ? 90 : o.includes('270 CW') ? 270 : o.includes('180') ? 180 : 0;
}
// np.rot90 of an n x n x c array by k quarter turns counter-clockwise
export function rot90(a, n, c, k) {
  k = ((k % 4) + 4) % 4;
  if (!k) return a;
  const out = new a.constructor(a.length);
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      const [si, sj] = k === 1 ? [j, n - 1 - i] : k === 2 ? [n - 1 - i, n - 1 - j] : [n - 1 - j, i];
      for (let ch = 0; ch < c; ch++) out[(i * n + j) * c + ch] = a[(si * n + sj) * c + ch];
    }
  }
  return out;
}

// blurscale.srgb_to_lin of a byte (float32, numpy's weak Python scalars). Correctly rounded; native's numpy float32
// power differs by 1 ulp on 44 of the 256 values (its SIMD path, machine dependent; eagle 2026-12-19: keep ours)
export const SRGB_LIN = (() => {
  const t = new Float32Array(256), c1 = f32(0.04045), c2 = f32(12.92), c3 = f32(0.055), c4 = f32(1.055), c5 = f32(2.4);
  for (let v = 0; v < 256; v++) {
    const a = f32(v / 255);
    t[v] = a <= c1 ? f32(a / c2) : f32(Math.pow(f32(f32(a + c3) / c4), c5));
  }
  return t;
})();

// blurscale.lin_to_srgb_f of a float32 (8-bit units, not rounded)
const L1 = f32(0.0031308), L2 = f32(12.92), L3 = f32(1 / 2.4), L4 = f32(1.055), L5 = f32(0.055);
export function linToSrgbF(a) {
  a = a < 0 ? 0 : a > 1 ? 1 : a; // np.clip (NaN stays NaN)
  const v = a <= L1 ? f32(L2 * a) : f32(f32(L4 * f32(Math.pow(a, L3))) - L5);
  return f32(v * 255);
}
// blurscale.lin_to_srgb: + 0.5, clipped, truncated to a byte
export function toByte(f) {
  const v = f32(f + 0.5);
  return v >= 255 ? 255 : v > 0 ? Math.trunc(v) : 0;
}

// blurscale.crop_reference from a decoded region: the linear-light (size + 2 PAD)^2 x 3 window (Float32Array) with
// the most detail whose centre lies in the AF box, turned by the frame's orientation. reg: {rgb, width, height, rx0, ry0}
export function cropReference(reg, box, size, orientation) {
  const n = size + 2 * PAD, { rgb, width: w, height: h, rx0, ry0 } = reg;
  if (w < n || h < n) throw new Error('image smaller than the swatch');
  const [x0, y0, x1, y1] = box.map(pyRoundInt), cx = Math.floor((x0 + x1) / 2), cy = Math.floor((y0 + y1) / 2);
  let bx = [x0 - rx0 + PAD, y0 - ry0 + PAD, x1 - rx0 - PAD, y1 - ry0 - PAD];
  if (bx[2] < bx[0] || bx[3] < bx[1]) bx = [cx - rx0, cy - ry0, cx - rx0, cy - ry0];
  const [y, x] = pickWindow(rgb, h, w, n, bx);
  let win = new Uint8Array(n * n * 3);
  for (let i = 0; i < n; i++) win.set(rgb.subarray(((y + i) * w + x) * 3, ((y + i) * w + x + n) * 3), i * n * 3);
  const k = ROT[rotation(orientation)];
  if (k) win = rot90(win, n, 3, k);
  const lin = new Float32Array(n * n * 3);
  for (let i = 0; i < lin.length; i++) lin[i] = SRGB_LIN[win[i]];
  return { lin, n, window: [y, x] };
}

// blurscale.disc_kernel: the normalised disc of diameter d px with an anti-aliased edge (coverage of ss x ss samples);
// -> {k (Float32Array, (2h + 1)^2), h}
export function discKernel(d, ss = 8) {
  const r = d / 2;
  if (r < 0.25) return { k: new Float32Array([1]), h: 0 };
  const h = Math.ceil(r + 0.5), m = 2 * h + 1, xs = [];
  for (let a = -h; a <= h; a++) for (let s = 0; s < ss; s++) xs.push(a + ((s + 0.5) / ss - 0.5));
  const k = new Float32Array(m * m);
  let tot = 0;
  for (let i = 0; i < m; i++) {
    for (let j = 0; j < m; j++) {
      let c = 0;
      for (let a = 0; a < ss; a++) for (let b = 0; b < ss; b++) { const u = xs[i * ss + a], v = xs[j * ss + b]; if (u * u + v * v <= r * r) c++; }
      k[i * m + j] = f32(c / (ss * ss));
      tot += c / (ss * ss); // exact: multiples of 1 / 64 below 2^24 / 64
    }
  }
  const t = f32(tot);
  for (let i = 0; i < k.length; i++) k[i] = f32(k[i] / t);
  return { k, h };
}

// the kernel blurscale.blur uses for diameter d (null: no blur): the disc shrunk by the pixel's own area, none below
// 2 / sqrt(3) px or when it is one pixel
export function blurKernel(d) {
  const d2 = d * d - 4 / 3;
  if (d2 <= 0) return null;
  const K = discKernel(Math.sqrt(d2));
  return K.h === 0 ? null : K;
}

// blurscale.swatch_rgb without noise: the size x size centre of the padded linear image (n x n x 3) blurred by a disc
// of diameter d, as sRGB bytes; with float: true the sRGB floats before rounding instead (lin_to_srgb_f, for the noise)
export function swatchRgb(lin, n, d, size, { float = false } = {}) {
  const K = blurKernel(d), p = Math.floor((n - size) / 2), out = float ? new Float32Array(size * size * 3) : new Uint8Array(size * size * 3);
  for (let i = 0; i < size; i++) {
    for (let j = 0; j < size; j++) {
      for (let c = 0; c < 3; c++) {
        let v;
        if (!K) v = lin[((p + i) * n + p + j) * 3 + c];
        else {
          const { k, h } = K, m = 2 * h + 1;
          let s = 0;
          for (let u = -h; u <= h; u++) {
            const row = ((p + i - u + n) % n) * n;
            for (let w = -h; w <= h; w++) s += k[(u + h) * m + w + h] * lin[(row + ((p + j - w + n) % n)) * 3 + c];
          }
          v = f32(s);
        }
        const f = linToSrgbF(v);
        out[(i * size + j) * 3 + c] = float ? f : toByte(f);
      }
    }
  }
  return out;
}

// ---- patterns: blurscale.pattern, linear-light (size + 2 PAD)^2 x 3 ----
export const PATTERN_KEYS = ['star', 'text', 'lines', 'texture'];
export function pattern(name, size) {
  const n = size + 2 * PAD, g = (({ star, text: textPat, lines, texture })[name] || star)(n);
  const lin = new Float32Array(n * n * 3);
  for (let i = 0; i < n * n; i++) lin[3 * i] = lin[3 * i + 1] = lin[3 * i + 2] = SRGB_LIN[g[i]];
  return { lin, n };
}

// Siemens star, 36 spokes, 4 x 4 supersampled (as native, pixel for pixel)
function star(n, spokes = 36, ss = 4) {
  const c = (n - 1) / 2, N = n * ss, off = 0.5 / ss - 0.5, out = new Uint8Array(n * n);
  const acc = new Float64Array(n * n);
  for (let yy = 0; yy < N; yy++) {
    const y = yy / ss - c + off;
    for (let xx = 0; xx < N; xx++) {
      const x = xx / ss - c + off;
      const fl = Math.floor((Math.atan2(y, x) / (2 * Math.PI)) * spokes * 2);
      let v = ((fl % 2) + 2) % 2;
      if (Math.hypot(x, y) < 1.5) v = 0.5;
      acc[Math.floor(yy / ss) * n + Math.floor(xx / ss)] += v;
    }
  }
  for (let i = 0; i < n * n; i++) out[i] = Math.trunc(f32(30 + f32(200 * f32(acc[i] / (ss * ss)))));
  return out;
}

// line pairs / fine checker in four quadrants (as native, pixel for pixel)
function lines(n) {
  const h = Math.floor(n / 2), lo = 35, hi = 220, a = new Uint8Array(n * n);
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      let v;
      if (y < h && x < h) v = (x + y) % 2 ? hi : lo; // 1-px checker
      else if (y < h) v = Math.floor(y / 2) % 2 ? hi : lo; // horizontal 2-px line pairs
      else if (x < h) v = Math.floor(x / 4) % 2 ? hi : lo; // vertical 4-px line pairs
      else v = Math.floor(y / 6) % 2 ? hi : lo; // horizontal 6-px line pairs
      if (y === h - 1 || y === h || x === h - 1 || x === h) v = 128;
      a[y * n + x] = v;
    }
  }
  return a;
}

// a seeded generator (xoshiro128**) with standard normals by Box-Muller; numpy's default_rng is not reproduced
export function rng(seed) {
  let s0 = 0x9e3779b9 ^ seed, s1 = 0x243f6a88 ^ (seed * 31), s2 = 0xb7e15162, s3 = 0x1234567 ^ (seed >>> 3);
  const splitmix = () => { let z = (s0 = (s0 + 0x9e3779b9) | 0); z = Math.imul(z ^ (z >>> 16), 0x85ebca6b); z = Math.imul(z ^ (z >>> 13), 0xc2b2ae35); return (z ^ (z >>> 16)) >>> 0; };
  s0 = seed >>> 0, s1 = splitmix(), s2 = splitmix(), s3 = splitmix(), s0 = splitmix();
  if (!(s0 | s1 | s2 | s3)) s0 = 1;
  const next = () => {
    const r = Math.imul(((Math.imul(s1, 5) << 7) | (Math.imul(s1, 5) >>> 25)), 9) >>> 0, t = s1 << 9;
    s2 ^= s0, s3 ^= s1, s1 ^= s2, s0 ^= s3, s2 ^= t, s3 = (s3 << 11) | (s3 >>> 21);
    return r;
  };
  const uniform = () => (next() * 2 ** 21 + (next() >>> 11)) / 2 ** 53; // [0, 1), 53 bits
  let spare = null;
  const normal = () => {
    if (spare !== null) { const v = spare; spare = null; return v; }
    let u;
    do u = uniform(); while (u <= 0);
    const r = Math.sqrt(-2 * Math.log(u)), t = 2 * Math.PI * uniform();
    spare = r * Math.sin(t);
    return r * Math.cos(t);
  };
  return { next, uniform, normal };
}

// Pillow's BICUBIC resize (a = -0.5) of an m x m float image to n x n, separable, in doubles
function bicubic(src, m, n) {
  const cub = x => { x = Math.abs(x); const a = -0.5; return x < 1 ? ((a + 2) * x - (a + 3)) * x * x + 1 : x < 2 ? (((x - 5) * x + 8) * x - 4) * a : 0; };
  const scale = m / n, fs = Math.max(scale, 1), sup = 2 * fs, taps = [];
  for (let o = 0; o < n; o++) {
    const c = (o + 0.5) * scale, x0 = Math.max(Math.trunc(c - sup + 0.5), 0), x1 = Math.min(Math.trunc(c + sup + 0.5), m);
    const w = [];
    let tot = 0;
    for (let x = x0; x < x1; x++) { const v = cub((x - c + 0.5) / fs); w.push(v); tot += v; }
    taps.push([x0, w.map(v => (tot ? v / tot : 0))]);
  }
  const tmp = new Float64Array(m * n), out = new Float64Array(n * n);
  for (let y = 0; y < m; y++) for (let o = 0; o < n; o++) { const [x0, w] = taps[o]; let s = 0; for (let k = 0; k < w.length; k++) s += w[k] * src[y * m + x0 + k]; tmp[y * n + o] = s; }
  for (let o = 0; o < n; o++) for (let x = 0; x < n; x++) { const [y0, w] = taps[o]; let s = 0; for (let k = 0; k < w.length; k++) s += w[k] * tmp[(y0 + k) * n + x]; out[o * n + x] = s; }
  return out;
}

// fur / foliage-like texture: multi-scale noise, leaf patches with hard edges, fine strands (as native's recipe; its
// random numbers differ)
function texture(n, seed = 3) {
  const R = rng(seed), acc = new Float64Array(n * n);
  for (const [k, amp] of [[2, 0.35], [4, 0.3], [8, 0.25], [16, 0.2], [n, 0.12]]) {
    const m = Math.max(2, Math.floor(n / k)), z = Float64Array.from({ length: m * m }, () => f32(R.normal()));
    const r = bicubic(z, m, n);
    for (let i = 0; i < n * n; i++) acc[i] += amp * r[i];
  }
  const low = bicubic(Float64Array.from({ length: 36 }, () => f32(R.normal())), 6, n), im = new Uint8Array(n * n);
  for (let i = 0; i < n * n; i++) im[i] = Math.max(0, Math.min(255, Math.trunc((0.45 + 0.12 * acc[i] + 0.18 * (low[i] > 0.1 ? 1 : 0)) * 255)));
  const ang = R.uniform() * Math.PI;
  for (let s = 0; s < Math.floor((n * n) / 40); s++) { // strands along a flow direction (one-pixel lines, Bresenham)
    const x = R.uniform() * n, y = R.uniform() * n, a = ang + 0.5 * Math.sin((x / n) * 6) + 0.15 * R.normal(), L = 3 + 7 * R.uniform();
    const v = [25, 60, 200, 240][Math.floor(R.uniform() * 4)];
    line(im, n, Math.trunc(x), Math.trunc(y), Math.trunc(x + L * Math.cos(a)), Math.trunc(y + L * Math.sin(a)), v);
  }
  return im;
}
function line(im, n, x0, y0, x1, y1, v) {
  const dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
  let e = dx + dy;
  for (;;) {
    if (x0 >= 0 && x0 < n && y0 >= 0 && y0 < n) im[y0 * n + x0] = v;
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * e;
    if (e2 >= dy) (e += dy), (x0 += sx);
    if (e2 <= dx) (e += dx), (y0 += sy);
  }
}

// small print: lines of words in 8, 10 and 12 px type, dark on light (a canvas font: Pillow's is not reproduced)
const WORDS = ('focus depth field blur disc aperture 0123456789 sharp detail edge pixel plane lens shutter subject miss front ' +
  'behind grain noise contrast').split(' ');
function textPat(n) {
  if (typeof OffscreenCanvas === 'undefined') throw new Error('the small-print pattern needs a canvas');
  const c = new OffscreenCanvas(n, n), g = c.getContext('2d', { willReadFrequently: true }), R = rng(7);
  g.fillStyle = 'rgb(235,235,235)';
  g.fillRect(0, 0, n, n);
  g.fillStyle = 'rgb(20,20,20)';
  g.textBaseline = 'top';
  for (let y = 1, size = 8; y < n; y += size + 2, size = size >= 12 ? 8 : size + 2) {
    g.font = size + 'px sans-serif';
    const words = Array.from({ length: 12 }, () => WORDS[Math.floor(R.uniform() * WORDS.length)]);
    g.fillText(words.join(' '), 1 - ((y * 7) % 23), y);
  }
  const d = g.getImageData(0, 0, n, n).data, out = new Uint8Array(n * n);
  for (let i = 0; i < n * n; i++) out[i] = d[4 * i + 1];
  return out;
}

// ---- PNG: 8-bit RGB, deflate by CompressionStream when there is one, else stored blocks ----
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(b, c = 0xffffffff) { for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return c; }
function zlibStored(raw) {
  const nb = Math.max(1, Math.ceil(raw.length / 65535)), out = new Uint8Array(2 + raw.length + 5 * nb + 4);
  out[0] = 0x78, out[1] = 0x01;
  let o = 2;
  for (let i = 0; i < nb; i++) {
    const s = raw.subarray(i * 65535, (i + 1) * 65535);
    out[o] = i === nb - 1 ? 1 : 0, out[o + 1] = s.length & 255, out[o + 2] = s.length >> 8, out[o + 3] = ~s.length & 255, out[o + 4] = (~s.length >> 8) & 255;
    out.set(s, o + 5), (o += 5 + s.length);
  }
  let a = 1, b = 0;
  for (let i = 0; i < raw.length; i++) (a = (a + raw[i]) % 65521), (b = (b + a) % 65521);
  out[o] = b >> 8, out[o + 1] = b & 255, out[o + 2] = a >> 8, out[o + 3] = a & 255;
  return out;
}
async function zlib(raw) {
  if (typeof CompressionStream === 'undefined') return zlibStored(raw);
  return new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer());
}
export async function png(rgb, w, h) {
  const raw = new Uint8Array(h * (w * 3 + 1));
  for (let y = 0; y < h; y++) raw.set(rgb.subarray(y * w * 3, (y + 1) * w * 3), y * (w * 3 + 1) + 1);
  const z = await zlib(raw), parts = [Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10)];
  const chunk = (type, data) => {
    const c = new Uint8Array(12 + data.length), dv = new DataView(c.buffer);
    dv.setUint32(0, data.length);
    for (let i = 0; i < 4; i++) c[4 + i] = type.charCodeAt(i);
    c.set(data, 8);
    dv.setUint32(8 + data.length, (crc32(c.subarray(4, 8 + data.length)) ^ 0xffffffff) >>> 0);
    parts.push(c);
  };
  const ih = new Uint8Array(13), dv = new DataView(ih.buffer);
  dv.setUint32(0, w), dv.setUint32(4, h), (ih[8] = 8), (ih[9] = 2);
  chunk('IHDR', ih), chunk('IDAT', z), chunk('IEND', new Uint8Array(0));
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0));
  let o = 0;
  for (const p of parts) out.set(p, o), (o += p.length);
  return out;
}
