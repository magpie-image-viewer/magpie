// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/lvlayers.js - the Library View's image layers (field/libview.py _layer_src, atlas_layout, render_atlas): the
// crop, the grain, the edge and point marks and the band-detail and texture block maps of a result (libview.js), each
// as palette indices (overlays) or grey levels (the crop), in numpy's float32 order; and the PNG they are served as
// (RGBA, lossless: an overlay's pixels are its palette's colours and alpha, as the native palette PNGs decode).
import { pairwise } from './noise.js';
import { BAND_BLOCK, GRAIN_K, HF_FLOOR, MAP_LN, SIGMA_STOPS, TEX_BLOCK, TEX_MARGIN, layersFor } from './libview.js';

const f32 = Math.fround;
export const ATLAS_COLS = 4, ATLAS_MAX_SIDE = 16384, ATLAS_MAX_PX = 24000000, MAP_STEPS = 32;
// libview._gauss_kernel(sigma) as numpy makes it (exp in float64, normalised, then float32): its taps as constants
const GK = {
  0.5: [0.00026386507670395076, 0.10645077377557755, 0.7865707278251648, 0.10645077377557755, 0.00026386507670395076],
  1: [0.004433047957718372, 0.05400558188557625, 0.24203622341156006, 0.3990502655506134, 0.24203622341156006, 0.05400558188557625, 0.004433047957718372],
  2: [0.0022181959357112646, 0.008773135021328926, 0.027023157104849815, 0.06482518464326859, 0.12110938876867294, 0.1762131154537201, 0.19967563450336456,
    0.1762131154537201, 0.12110938876867294, 0.06482518464326859, 0.027023157104849815, 0.008773135021328926, 0.0022181959357112646],
};
// libview.SIGMA_BINS (np.linspace(0.5, 4.0, 36)) and libview._detail_pal()
const SIGMA_BINS = Array.from({ length: 36 }, (_, i) => (i === 35 ? 4.0 : i * (3.5 / 35) + 0.5));
const DETAIL_PAL = [[0, 0, 0, 0], [150, 150, 150, 120], [70, 30, 150, 190], [75, 31, 152, 190], [81, 32, 154, 190], [87, 34, 156, 190], [93, 35, 158, 190],
  [99, 37, 160, 190], [105, 39, 161, 190], [111, 41, 162, 190], [117, 43, 163, 190], [123, 46, 163, 190], [129, 49, 164, 190], [135, 52, 164, 190],
  [141, 56, 164, 190], [147, 60, 164, 190], [153, 65, 163, 190], [159, 70, 162, 190], [165, 76, 161, 190], [171, 82, 160, 190], [177, 89, 159, 190],
  [183, 97, 157, 190], [189, 105, 155, 190], [195, 114, 153, 190], [201, 124, 151, 190], [207, 135, 148, 190], [213, 146, 146, 190], [219, 159, 142, 190],
  [225, 172, 139, 190], [231, 187, 136, 190], [237, 202, 132, 190], [243, 218, 128, 190], [249, 236, 124, 190], [255, 255, 120, 190]];

// Python's round() of a float: half to even
function rint(x) {
  const r = Math.round(x);
  return r - x === 0.5 && r % 2 !== 0 ? r - 1 : r;
}
// numpy's 'reflect' padding index
function refl(i, n) {
  while (i < 0 || i >= n) i = i < 0 ? -i : 2 * (n - 1) - i;
  return i;
}

// libview.gauss_blur: separable, reflected borders, float32 (o += k[i] * shifted, tap by tap); a: Float32Array h x w
export function gaussBlur(a, h, w, sigma) {
  const k = GK[sigma], r = (k.length - 1) / 2;
  let cur = a;
  for (const ax of [0, 1]) {
    const n = ax === 0 ? h : w;
    if (n <= r) return cur;
    const o = new Float32Array(h * w);
    for (let i = 0; i < k.length; i++) {
      const kv = f32(k[i]);
      for (let y = 0; y < h; y++)
        for (let x = 0; x < w; x++) {
          const s = ax === 0 ? cur[refl(y + i - r, h) * w + x] : cur[y * w + refl(x + i - r, w)];
          o[y * w + x] = f32(o[y * w + x] + f32(kv * s));
        }
    }
    cur = o;
  }
  return cur;
}

// libview.bin2: 2 x 2 means (numpy's mean over the block axes: row by row, then / 4)
export function bin2(a, h, w) {
  const hh = h >> 1, ww = w >> 1, o = new Float32Array(hh * ww);
  for (let y = 0; y < hh; y++)
    for (let x = 0; x < ww; x++) {
      const i = 2 * y * w + 2 * x;
      o[y * ww + x] = f32(f32(f32(a[i] + a[i + 1]) + f32(a[i + w] + a[i + w + 1])) / 4);
    }
  return { a: o, h: hh, w: ww };
}

// libview.block_mean: the means of the b x b blocks tiling a (h x w) from (x0, y0), partial blocks dropped
export function blockMean(a, h, w, x0, y0, b) {
  const ny = Math.floor((h - y0) / b), nx = Math.floor((w - x0) / b);
  if (ny < 1 || nx < 1) return { a: new Float32Array(0), h: 0, w: 0 };
  const o = new Float32Array(ny * nx);
  for (let by = 0; by < ny; by++)
    for (let bx = 0; bx < nx; bx++) {
      let s = 0;
      for (let y = 0; y < b; y++) s = f32(s + pairwise(a, (y0 + by * b + y) * w + x0 + bx * b, b, 1, f32));
      o[by * nx + bx] = f32(s / (b * b));
    }
  return { a: o, h: ny, w: nx };
}

// numpy's float32 mean of a 2-D array or slice: one pairwise sum when the slice is contiguous (full rows: numpy
// joins the axes), else the rows in turn, each pairwise
function mean2(a, h, w, y0 = 0, y1 = h, x0 = 0, x1 = w) {
  if ((x0 === 0 && x1 === w) || y1 - y0 === 1) return f32(pairwise(a, y0 * w + x0, (y1 - y0) * (x1 - x0), 1, f32) / ((y1 - y0) * (x1 - x0)));
  let s = 0;
  for (let y = y0; y < y1; y++) s = f32(s + pairwise(a, y * w + x0, x1 - x0, 1, f32));
  return f32(s / ((y1 - y0) * (x1 - x0)));
}

// libview._nlf2: the relative grain variance at half resolution (n) and upsampled to the crop (nf), or null
function nlf2(d) {
  const g = d.grain_sigma, ref = d.noise_ref, gh = d.grain_h, gw = d.grain_w, h = d.h, w = d.w;
  let fin = false;
  for (const v of g) if (Number.isFinite(v)) { fin = true; break; }
  if (!(ref !== null && ref > 0) || g.length === 0 || !fin) return null;
  const r32 = f32(ref), n = new Float32Array(g.length);
  for (let i = 0; i < g.length; i++) { const q = f32(g[i] / r32); n[i] = f32(q * q); }
  let bad = false;
  for (const v of n) if (!Number.isFinite(v)) { bad = true; break; }
  if (bad) {
    const ok = Float32Array.from([...n].filter(Number.isFinite)), m = f32(pairwise(ok, 0, ok.length, 1, f32) / ok.length);
    for (let i = 0; i < n.length; i++) if (!Number.isFinite(n[i])) n[i] = m;
  }
  const nf = new Float32Array(h * w);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) nf[y * w + x] = n[Math.min(y >> 1, gh - 1) * gw + Math.min(x >> 1, gw - 1)];
  return { n, nf };
}

function cropBox(d) {
  const b = d.box;
  const x0 = Math.max(0, b[0] - d.x0), y0 = Math.max(0, b[1] - d.y0);
  return [(x0 >> 1) << 1, (y0 >> 1) << 1, Math.min(d.w, b[2] - d.x0), Math.min(d.h, b[3] - d.y0)];
}

const sq = a => a.map(v => f32(v * v));
const sub = (a, b) => a.map((v, i) => f32(v - b[i]));

// libview.band_detail_map
export function bandDetailMap(d) {
  const ge = d.grain_energy[1], nl = nlf2(d);
  if (!nl || ge === null || !Number.isFinite(ge)) return null;
  const y = d.crop, h = d.h, w = d.w;
  const dd = sub(gaussBlur(y, h, w, 0.5), gaussBlur(y, h, w, 1));
  const [bx0, by0] = cropBox(d);
  const e = blockMean(sq(dd), h, w, bx0, by0, BAND_BLOCK), nb = blockMean(nl.nf, h, w, bx0, by0, BAND_BLOCK), g32 = f32(ge);
  const ex = nb.a.map(v => f32(v * g32));
  return { excess: sub(e.a, ex), expected: ex, energy: e.a, bh: e.h, bw: e.w, x0: bx0, y0: by0, block: BAND_BLOCK };
}

// libview.texture_map
export function textureMap(d, s) {
  const tg = d.tex_grain, nl = nlf2(d);
  if (!nl || tg[0] === null || tg[1] === null || !Number.isFinite(tg[0]) || !Number.isFinite(tg[1])) return null;
  s = s !== null && s !== undefined && Number.isFinite(s) && s > 0 ? s : 1.0;
  const y = d.crop, h = d.h, w = d.w;
  const b2 = sub(gaussBlur(y, h, w, 1), gaussBlur(y, h, w, 2));
  const yb = bin2(y, h, w), b3 = sub(gaussBlur(yb.a, yb.h, yb.w, 1), gaussBlur(yb.a, yb.h, yb.w, 2));
  const [x0, y0, x1, y1] = cropBox(d), gh = d.grain_h, gw = d.grain_w;
  const hy0 = Math.min(y0 >> 1, gh), hy1 = Math.min(y1 >> 1, gh), hx0 = Math.min(x0 >> 1, gw), hx1 = Math.min(x1 >> 1, gw);
  const ref = hy1 > hy0 && hx1 > hx0 ? mean2(nl.n, gh, gw, hy0, hy1, hx0, hx1) : mean2(nl.n, gh, gw);
  if (!(ref > 0)) return null;
  const out = {};
  for (const [name, e, eh, ew, k, src, sh, sw, org, b] of [
    ['tex2', sq(b2), h, w, tg[0], nl.nf, h, w, [x0, y0], TEX_BLOCK],
    ['tex3', sq(b3), yb.h, yb.w, tg[1], nl.n, gh, gw, [x0 >> 1, y0 >> 1], TEX_BLOCK >> 1],
  ]) {
    const eb = blockMean(e, eh, ew, org[0], org[1], b), nb = blockMean(src, sh, sw, org[0], org[1], b);
    const ny = Math.min(eb.h, nb.h), nx = Math.min(eb.w, nb.w);
    const pick = m => { const o = new Float32Array(ny * nx); for (let yy = 0; yy < ny; yy++) for (let xx = 0; xx < nx; xx++) o[yy * nx + xx] = m.a[yy * m.w + xx]; return o; };
    const E = pick(eb), N = pick(nb), c = f32(TEX_MARGIN * s * k), r32 = f32(ref);
    const exp = N.map(v => f32(f32(c * v) / r32));
    out[name] = { excess: sub(E, exp), expected: exp, energy: E, bh: ny, bw: nx, x0, y0, block: TEX_BLOCK };
  }
  return out;
}

// libview.detail_index: 1 = grain dominates, 2.. the ramp of ln(excess)
function detailIndex(m, k) {
  const lo = f32(MAP_LN[0]), span = f32(MAP_LN[1] - MAP_LN[0]), k32 = f32(k), fl = f32(HF_FLOOR);
  return m.excess.map((ex, i) => {
    if (ex < f32(k32 * m.expected[i])) return 1;
    let t = f32(f32(f32(Math.log(Math.max(ex, fl))) - lo) / span);
    t = Math.min(1, Math.max(0, t));
    return 2 + rint(f32(t * (MAP_STEPS - 1)));
  });
}

function detailSrc(m, k, h, w) {
  const idx = new Uint8Array(h * w);
  if (m && m.excess.length) {
    const di = detailIndex(m, k), b = m.block;
    const y1 = Math.min(h, m.y0 + m.bh * b), x1 = Math.min(w, m.x0 + m.bw * b);
    for (let y = m.y0; y < y1; y++)
      for (let x = m.x0; x < x1; x++) idx[y * w + x] = di[Math.floor((y - m.y0) / b) * m.bw + Math.floor((x - m.x0) / b)];
  }
  return { idx, w, h, pal: DETAIL_PAL };
}

function sigmaRgb(s) {
  const st = SIGMA_STOPS;
  if (s <= st[0][0]) return st[0][1];
  for (let i = 0; i + 1 < st.length; i++) {
    const [a, ca] = st[i], [b, cb] = st[i + 1];
    if (s <= b) {
      const t = (s - a) / (b - a);
      return [0, 1, 2].map(j => rint(ca[j] + t * (cb[j] - ca[j])));
    }
  }
  return st[st.length - 1][1];
}
const POINT_PAL = [[0, 0, 0, 0], [150, 150, 150, 150], ...SIGMA_BINS.map(s => [...sigmaRgb(s), 255])];

// the texture maps of a result, made once
function texMaps(res) {
  if (!('tex_maps' in res)) res.tex_maps = textureMap(res.dbg, res.feat.tx_s);
  return res.tex_maps;
}

// libview._layer_src: {idx (palette indices, or grey levels for the crop), w, h, pal (null for the crop)}
export function layerSrc(res, name) {
  const d = res.dbg, h = d.h, w = d.w;
  if (name === 'crop') {
    if (res.disp) return { idx: res.disp, w: res.rw, h: res.rh, pal: null };
    return { idx: Uint8Array.from(d.crop, v => Math.min(255, Math.max(0, Math.trunc(v)))), w, h, pal: null };
  }
  if (name === 'grain') {
    const g = d.grain_sigma, ref = d.noise_ref, gh = d.grain_h, gw = d.grain_w;
    const pal = [[0, 0, 0, 0], ...Array.from({ length: 32 }, (_, i) => { const t = i === 31 ? 1 : i * (1 / 31); return [Math.trunc(40 + 215 * t), Math.trunc(90 + 140 * t), Math.trunc(230 - 200 * t), 140]; })];
    if (!(ref !== null && ref > 0) || g.length === 0) return { idx: new Uint8Array(g.length ? g.length : 1), w: g.length ? gw : 1, h: g.length ? gh : 1, pal };
    const r32 = f32(ref), c4 = f32(0.4), c12 = f32(1.2);
    const idx = Uint8Array.from(g, v => {
      if (!Number.isFinite(v)) return 0;
      const r = Math.min(1, Math.max(0, f32(f32(f32(v / r32) - c4) / c12)));
      return 1 + rint(f32(r * 31));
    });
    return { idx, w: gw, h: gh, pal };
  }
  if (name === 'edges_c' || name === 'edges_n') {
    const e = name === 'edges_c' ? d.edge_c : d.edge_n, ng = Math.max(1, d.n_grid);
    const col = name === 'edges_c' ? [0, 229, 255] : [255, 160, 40];
    const pal = [[0, 0, 0, 0], [90, 110, 200, 110], ...Array.from({ length: ng }, (_, i) => [...col, Math.trunc(170 + (85 * (i + 1)) / ng)])];
    return { idx: Uint8Array.from(e, v => Math.min(v, 1 + ng)), w, h, pal };
  }
  if (name === 'points') {
    const idx = new Uint8Array(h * w), p = d.points, n = d.n_points;
    const order = [];
    for (let i = 0; i < n; i++) if (!(d.pass[i] > 0)) order.push(i);
    for (let i = 0; i < n; i++) if (d.pass[i] > 0) order.push(i); // passing points drawn last (np.argsort stable)
    const v = i => {
      if (!(d.pass[i] > 0)) return 1;
      const s = p[i * 6 + 2];
      let j = 0;
      if (Number.isNaN(s)) return 2 + SIGMA_BINS.length - 1; // np.searchsorted sorts NaN last
      while (j < SIGMA_BINS.length && SIGMA_BINS[j] < s) j++; // np.searchsorted, side left
      return 2 + Math.min(j, SIGMA_BINS.length - 1);
    };
    for (const dy of [0, 1])
      for (const dx of [0, 1])
        for (const i of order) {
          const y = Math.min(h - 1, Math.max(0, Math.trunc(p[i * 6 + 1]) - 1 + dy)), x = Math.min(w - 1, Math.max(0, Math.trunc(p[i * 6]) - 1 + dx));
          idx[y * w + x] = v(i);
        }
    return { idx, w, h, pal: POINT_PAL };
  }
  if (name === 'band') return detailSrc(bandDetailMap(d), GRAIN_K.band, h, w);
  if (name === 'tex2' || name === 'tex3') {
    const tm = texMaps(res);
    return detailSrc(tm ? tm[name] : null, GRAIN_K[name], h, w);
  }
  throw new Error('unknown layer ' + name);
}

// the layers the browser serves: libview.layers_for without the Alias Map (field/aliasmap.py, not ported yet)
export const served = res => layersFor(res).filter(n => n !== 'alias');

// libview.atlas_layout: {w, h, rects: {layer: [x, y, w, h]}} or null when too large for one image. dn: a cell for the
// denoised panel (native: every RAW decode; the browser has no Bayer Denoiser yet, so it asks for none)
export function atlasLayout(res, layers = served(res), dn = res.dec === 'raw') {
  const d = res.dbg, h = d.h, w = d.w;
  const names = [...layers, ...(dn ? ['denoise'] : [])], rects = {};
  names.forEach((n, i) => {
    let cw = w, ch = h;
    if (n === 'grain') [cw, ch] = d.grain_sigma.length ? [d.grain_w, d.grain_h] : [1, 1];
    rects[n] = [(i % ATLAS_COLS) * w, Math.floor(i / ATLAS_COLS) * h, cw, ch];
  });
  const aw = Math.min(names.length, ATLAS_COLS) * w, ah = Math.ceil(names.length / ATLAS_COLS) * h;
  if (Math.max(aw, ah) > ATLAS_MAX_SIDE || aw * ah > ATLAS_MAX_PX) return null;
  return { w: aw, h: ah, rects };
}

// one layer's RGBA pixels (cw x ch of its source from the top left)
function paint(dst, dw, x, y, cw, ch, s) {
  for (let r = 0; r < ch; r++)
    for (let c = 0; c < cw; c++) {
      const v = s.idx[r * s.w + c], o = ((y + r) * dw + x + c) * 4;
      if (s.pal === null) (dst[o] = dst[o + 1] = dst[o + 2] = v), (dst[o + 3] = 255);
      else if (v < s.pal.length) { const q = s.pal[v]; dst[o] = q[0], dst[o + 1] = q[1], dst[o + 2] = q[2], dst[o + 3] = q[3]; }
    }
}

// libview.render_atlas: every layer in its cell of one RGBA image (the denoised and Alias Map cells clear: not ported yet)
export function atlasRgba(res, lay) {
  const out = new Uint8Array(lay.w * lay.h * 4);
  for (const [n, [x, y, cw, ch]] of Object.entries(lay.rects)) if (n !== 'denoise' && n !== 'alias') paint(out, lay.w, x, y, cw, ch, layerSrc(res, n));
  return out;
}

// one layer as RGBA (libview.render_layer's pixels)
export function layerRgba(res, name) {
  const s = layerSrc(res, name), out = new Uint8Array(s.w * s.h * 4);
  paint(out, s.w, 0, 0, s.w, s.h, s);
  return { rgba: out, w: s.w, h: s.h };
}

// ---- PNG (RGBA 8 bit, filter 0, zlib by CompressionStream) ----
const CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
  return t;
})();
function crc32(b) { let c = 0xffffffff; for (const v of b) c = CRC[(c ^ v) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
function chunk(type, data) {
  const o = new Uint8Array(12 + data.length), dv = new DataView(o.buffer);
  dv.setUint32(0, data.length);
  for (let i = 0; i < 4; i++) o[4 + i] = type.charCodeAt(i);
  o.set(data, 8);
  dv.setUint32(8 + data.length, crc32(o.subarray(4, 8 + data.length)));
  return o;
}
export async function png(rgba, w, h) {
  const raw = new Uint8Array((w * 4 + 1) * h);
  for (let y = 0; y < h; y++) raw.set(rgba.subarray(y * w * 4, (y + 1) * w * 4), y * (w * 4 + 1) + 1);
  const z = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer());
  const ih = new Uint8Array(13), dv = new DataView(ih.buffer);
  dv.setUint32(0, w), dv.setUint32(4, h), (ih[8] = 8), (ih[9] = 6);
  const parts = [Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10), chunk('IHDR', ih), chunk('IDAT', z), chunk('IEND', new Uint8Array(0))];
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0));
  let o = 0;
  for (const p of parts) out.set(p, o), (o += p.length);
  return out;
}
