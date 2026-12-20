// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/librows.js - the reply of GET /api/libview/rows (the Info panel's evidence and the Inspector's algorithm rows)
// for a frame of the AF target, as field/librows.py build() makes it with af_viewer.get_libview_rows's AF-box path: no
// subject (the browser has no detector), no Library View result (the display-map numbers come from the stored row,
// map_numbers' fallback), no Burst Registration (its advisories say it is not in the browser version). Display only:
// nothing here feeds a score. The texts are field/*.py's; Python's number formatting is pyfmt.js.
// The readings come from the score module (score.cpp's fx_* columns: rawgate.merged_inputs) and the row; explain()
// is merged.burst_explain of the frame alone (one-shot: the same as its burst's), level_of and breakdown are score.cpp's.
import { f as ff, g as fg } from './pyfmt.js';

const LEVELS = ['sharp', 'likely', 'soft', 'verysoft'];
const BAR_LOG2 = 3.0;
// the constants shared with the score module (web/engine/score.cpp mw_score_consts, pinned to field/ by
// web/tests/score_check.py): set from the scorer by bind()
let MODEL_V, BANDS, D_PIX, BETA, CAP_S, Z_F_MIN, RD_Z, SN_MAX, K_SLOPE, J5, bound = null;
const MAIN = { s0: NaN, lo: NaN, hi: NaN,
  z: [['fa_p', 0.26153600215911865, 0.3264816293254336, 0.2524057026376239],
    ['fa_tile75', 0.2067818591407675, 0.20440839658844565, 0.047903152468782566],
    ['x_E', -0.39304790446015525, -0.3620851469786237, 0.5552438301734667]] };
function bind(sc) {
  const c = sc.consts;
  if (bound === c) return;
  ({ MODEL_V, BANDS, D_PIX, BETA, CAP_S, Z_F_MIN, RD_Z, SN_MAX, K_SLOPE } = c);
  Object.assign(MAIN, { s0: c.MAIN_S0, lo: c.MAIN_LO, hi: c.MAIN_HI });
  J5 = { bias: c.J5_BIAS, cuts: c.J5_CUTS, terms: [['fa_p', ...c.J5_T[0]], ['fa_tile75', ...c.J5_T[1]]] };
  bound = c;
}
const MOTION_WHY = 'directional motion smear detected: level capped at most likely';
// the Library numbers' motion entry (statusOf): the smear detector's verdict; librows_check maps native's texts to these
export const MOTION_TXT = {
  unrated: 'smear detector: frame not rated',
  smear: 'smear detector: motion smear detected, level capped at most likely',
  none: 'smear detector: no motion smear detected',
};
export const OVERNOISE_WHY = 'the measured noise is above the range the Fusion Score was fitted on: extrapolated, level at most likely';
const NOEDGE_WHY = 'no measurable edge tile in the box: ranked, level at most likely';
const V3_WHY = {
  'not-measurable': 'no edge: no fine-band detail, no edge width and no spectral cutoff in the target (or only one at its lowest bin with too little coarse content): defocus or a featureless target; a box or mask on a part with clear edges can be rated',
  'noise-limited': 'cannot tell blur from noise: no fine-band detail above the noise at this ISO; more light on the subject (a longer shutter or a wider aperture, so a lower ISO at the same brightness) or a box or mask on a part with stronger edges would make it rateable',
  none: 'no Box Edges or Spectral Cutoff reading in the target; a box or mask on a part with clear edges can be rated',
};
const STATES = ['measured', 'blur-evidenced', 'noise-limited', 'not-measurable'];
// geometry (libview.MARGIN, rawgate.RB_MARGIN, rawcrop.PAD and SHRINK_MARGIN, rawfeat.MARGIN and OB_ROW_PAD)
const LV_MARGIN = 32, RB_MARGIN = 32, PAD = 2, SHRINK_MARGIN = 16, RF_MARGIN = 16, OB_ROW_PAD = 16;
const REG_CROP = 480, MIN_REG = 2; // regdetail.CROP, MIN_REG
// cutofflib
const BINS = 40, F_MAX = 0.25, K0 = 2, Z_MIN = 3.0, MAX_SIDE = 480, MIN_SIDE_LO = 160, MIN_SIDE_HI = 240, ISO_SPLIT = 6400;

const EDGE_ZONE_MARGIN = 16;
const ZONE_PX = 2 * 144; // 2 * bandladder.ZONE_PL
const LAYER_OF = { tiles: 'tiles', edges: 'edges', points: 'points', grain: 'grain', band: 'band', tex: 'tex2', alias: 'alias' };
const WEAK_EDGE_TILE = 0.16;
const MAP_WHY = 'open the layer to compute';
const MAP_SCALE = {
  tiles: ['Tile steepness es_c50', 0.15, 0.32], edges: ['Outline steepness es_n50', 0.12, 0.30],
  points: ['Blur sigma (px), log scale', 4.0, 0.6], grain: ['grain sigma', 8.0, 1.0], band: ['Band detail hf_n', 0.0, 5.0],
  tex: ['Texture tx', 0.2, 0.65], alias: ['share of tiles with a reading', 0.0, 1.0],
};
const BLIND_WHY = 'hidden while scores are hidden';
const TERMS = [['afbox', 'Box Edges', ['fa_p', 'fa_tile75'], 'raw_box'], ['edgewidth', 'RAW Edge Width', ['x_E'], 'edge'],
  ['edgesteep', 'Edge Steepness', ['les'], 'raw_box'], ['detailsnr', 'Detail SNR', ['tdf', 'tdm'], 'raw_box']];
const BOX_READINGS = ['fa_p', 'fa_tile75', 'es_n50', 'x_E', 'ew_s', 'tdf', 'tdm', 'raw_cut'];
const U_TOL = 1e-4;
// what the browser version says where the native one waits for Burst Registration
export const RGD_WHY = 'Burst Registration is not available in the browser';

// Python's float(v) of a JSON value: NaN for None and for text that is not a number ('nan' and 'inf' are numbers)
function pf(v) {
  if (v === null || v === undefined) return NaN;
  if (typeof v === 'boolean') return +v;
  if (typeof v === 'number') return v;
  const t = String(v).trim(), m = /^([+-]?)(nan|inf|infinity)$/i.exec(t);
  if (m) return /nan/i.test(m[2]) ? NaN : m[1] === '-' ? -Infinity : Infinity;
  return t ? Number(t) : NaN;
}
// _num: the float of v, or null when missing or not finite
const num = v => { const x = pf(v); return Number.isFinite(x) ? x : null; };
const or = (a, b) => (a ? a : b); // Python's "a or b" over numbers and None
const fin = x => typeof x === 'number' && Number.isFinite(x);
const pymod = (a, b) => ((a % b) + b) % b;
const floordiv = (a, b) => Math.floor(a / b);
const even = v => v & ~1;

function rect(x0, y0, x1, y1, W = null, H = null) {
  x0 = Math.max(0, Math.floor(x0)); y0 = Math.max(0, Math.floor(y0));
  x1 = Math.ceil(x1); y1 = Math.ceil(y1);
  if (W !== null && W !== undefined) (x1 = Math.min(W, x1)), (y1 = Math.min(H, y1));
  if (x1 <= x0 || y1 <= y0) return null;
  return { kind: 'rect', x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

// libview.region, rawgate.box_region, rawcrop.shrink_box, rawfeat.box_window
const lvRegion = (b, W, H) => [even(Math.max(0, b[0] - LV_MARGIN)), even(Math.max(0, b[1] - LV_MARGIN)), Math.min(W, b[2] + LV_MARGIN), Math.min(H, b[3] + LV_MARGIN)];
function boxRegion(b, cw, ch) {
  const ib = [Math.max(0, b[0]), Math.max(0, b[1]), Math.min(cw, b[2]), Math.min(ch, b[3])];
  if (ib[2] - ib[0] < 32 || ib[3] - ib[1] < 32) return null;
  const Rd = [even(Math.max(0, ib[0] - RB_MARGIN)), even(Math.max(0, ib[1] - RB_MARGIN)), Math.min(cw, ib[2] + RB_MARGIN), Math.min(ch, ib[3] + RB_MARGIN)];
  return [Rd, ib];
}
function shrinkBox(R, crop, size) {
  const [cl, ct] = crop, [W, H] = size, m = PAD + SHRINK_MARGIN;
  return [Math.max(0, R[0] + cl - m) & ~3, Math.max(0, R[1] + ct - m) & ~3, Math.min(W & ~1, (R[2] + cl + m + 1) & ~1), Math.min(H & ~1, (R[3] + ct + m + 1) & ~1)];
}
function boxWindow(b, cl, ct, rw, rh) {
  const [x0, y0, x1, y1] = b.map(v => Math.trunc(v));
  const cy0 = Math.max(0, (y0 - RF_MARGIN - OB_ROW_PAD + ct) & ~1), cy1 = Math.min(rh, (y1 + RF_MARGIN + OB_ROW_PAD + ct + 1) & ~1);
  const cx0 = Math.max(0, (x0 - RF_MARGIN - OB_ROW_PAD + cl) & ~1), cx1 = Math.min(rw, (x1 + RF_MARGIN + OB_ROW_PAD + cl + 1) & ~1);
  return [Math.max(cx0, (x0 - RF_MARGIN + cl) & ~1), Math.max(cy0, (y0 - RF_MARGIN + ct) & ~1), Math.min(cx1, (x1 + RF_MARGIN + cl + 1) & ~1), Math.min(cy1, (y1 + RF_MARGIN + ct + 1) & ~1)];
}

export function regions(box, geom) {
  const { img, crop, sensor } = geom;
  const [W, H] = img || [null, null];
  const out = { box: rect(...box, W, H), raw_box: null, shrink: null, window: null, edge: null, crop: null };
  if (img) out.crop = rect(...lvRegion(box, W, H), W, H);
  if (!(crop && sensor && img)) return out;
  const [cl, ct, cw, ch] = crop;
  const reg = boxRegion(box, cw, ch);
  if (reg) {
    const [Rd, ib] = reg;
    out.raw_box = rect(...ib, W, H);
    const [sx0, sy0, sx1, sy1] = shrinkBox(Rd, [cl, ct], sensor);
    out.shrink = rect(sx0 - cl, sy0 - ct, sx1 - cl, sy1 - ct, W, H);
  }
  const [wx0, wy0, wx1, wy1] = boxWindow(box, cl, ct, sensor[0], sensor[1]);
  out.window = rect(wx0 - cl, wy0 - ct, wx1 - cl, wy1 - ct, W, H);
  const m = EDGE_ZONE_MARGIN;
  out.edge = rect(wx0 - cl + m, wy0 - ct + m, wx1 - cl - m, wy1 - ct - m, W, H);
  return out;
}

// libview.af_box: the AF box of a single-box row, or null (the reason is not shown here)
function afBox(row) {
  if (row.af_mode !== 'single') return null;
  const b = String(row.af_boxes || '').split(';')[0].split(',').map(v => (/^\s*[+-]?\d+\s*$/.test(v) ? parseInt(v, 10) : NaN));
  if (b.length !== 4 || b.some(Number.isNaN)) return null;
  if (b[2] <= b[0] || b[3] <= b[1]) return null;
  return b;
}

// ---- merged ----
function motionSmear(fx) { return !!fx.smear; }
function hasEdgeReading(f) {
  const st = f.ew_state;
  if (st === 'edge' || st === 'texture') {
    const s = num(f.ew_s);
    if (s !== null && s > 0) return true;
    if (num(f.x_E) !== null) return true;
  }
  return num(f.fa_tile75) !== null;
}
const noEdge = f => !hasEdgeReading(f);
const overNoise = f => { const sn = num(f.sn_ref); return sn !== null && sn > SN_MAX; };
// merged.noise_max and merged.over_noise (the Noise Ceiling), for the Debug package (null before the scorer bound)
export const noiseMax = () => (SN_MAX === undefined ? null : SN_MAX);
export const overNoiseOf = f => overNoise(f);
function capWhy(f) {
  if (f._smear) return MOTION_WHY;
  if (overNoise(f)) return OVERNOISE_WHY;
  return noEdge(f) ? NOEDGE_WHY : '';
}
const zz = (v, med, mu, sd) => { const x0 = num(v), x = x0 === null ? med : x0; return Math.min(6.0, Math.max(-6.0, (x - mu) / sd)); };
function noiseTerm(f) { const sn = num(f.sn_ref); if (sn === null || sn <= 0) return null; return Math.min(MAIN.hi, Math.max(MAIN.lo, Math.log2(sn / MAIN.s0))); }
function boxZ(f) {
  const xe = num(f.x_E), z2 = num(f.lum_z2_log10), fcut = num(f.raw_cut);
  const sn = or(num(f.sn_ref), num(f.rb_sn));
  const clean = sn !== null && sn <= 5.0;
  const ramp = xe !== null && xe >= 1.0 && clean ? Math.min(1.0, Math.max(0.0, (xe - 1.0) / 0.32)) : 0.0;
  return MAIN.z.map(([k, med, mu, sd]) => {
    if (k === 'fa_tile75') { let zt = zz(f[k], med, mu, sd); if (ramp > 0) zt *= 1.0 - 0.35 * ramp; return zt; }
    if (k === 'x_E') {
      if (xe === null && z2 !== null) return Math.min(3.0, Math.max(-2.0, (z2 - 0.80) / 0.46));
      if (xe !== null) {
        let zx = zz(xe, med, mu, sd);
        if (ramp > 0) {
          if (z2 !== null) zx = Math.min(6.0, Math.max(-6.0, zx + 0.15 * ramp * ((z2 - 0.80) / 0.46)));
          else if (fcut !== null && fcut > 0) zx = Math.min(6.0, Math.max(-6.0, zx + 0.15 * ramp * ((Math.log2(fcut) - -3.0) / 0.5)));
        }
        return zx;
      }
      return zz(f[k], med, mu, sd);
    }
    return zz(f[k], med, mu, sd);
  });
}
const LV_KEYS = ['fa_tile75', 'raw_cut', 'sn_ref', 'airy', 'tdf', 'ew_s', 'c_zc', 'lum_z2_log10'];
const lvIn = f => LV_KEYS.map(k => { const x = pf(f[k]); return x; });

// merged.explain(feats): burst_explain of the frame alone. sc: the scorer (level_of)
export function explain(f, sc) {
  bind(sc);
  if (noiseTerm(f) === null) { // J5
    let s = J5.bias;
    const terms = J5.terms.map(([k, w, med, mu, sd]) => {
      const v = num(f[k]), z = zz(f[k], med, mu, sd);
      s += w * z;
      return { name: k, value: v, missing: v === null, z, clip: z >= 6.0 ? 1 : z <= -6.0 ? -1 : 0 };
    });
    let p = s > -700 ? 1.0 / (1.0 + Math.exp(-s)) : 0.0;
    const capped = capWhy(f);
    if (capped) p = Math.min(p, J5.cuts[0] - 0.001);
    return { model: 'J5', p, u_abs: null, u_lim: null, e: null, terms, noise: null, level: p >= J5.cuts[0] ? 'sharp' : p >= J5.cuts[1] ? 'likely' : 'soft', capped, airy: 0.0 };
  }
  const L = noiseTerm(f), Z = boxZ(f), airy = num(f.airy) || 0.0;
  const r = sc.levelOf(lvIn(f), f._smear);
  const rated = r.S !== null;
  const ne = !rated && r.state === 'not-measurable';
  const e0 = num(f.es_n50), les = e0 === null || e0 <= 0 ? NaN : Math.log(e0);
  const P = { les, tdf: pf(f.tdf), tdm: pf(f.tdm) };
  const terms = ['fa_p', 'fa_tile75', 'x_E', 'les', 'tdf', 'tdm'].map((name, zi) => {
    if (zi < 3) {
      const z = Z[zi], v = num(f[name]);
      return { name, value: v, missing: v === null, z, clip: z >= 6.0 ? 1 : z <= -6.0 ? -1 : 0 };
    }
    const z0 = P[name], v = num(f[name === 'les' ? 'es_n50' : name]);
    return { name, value: v, missing: v === null, z: Number.isFinite(z0) ? z0 : null, clip: 0 };
  });
  const rawLn = Math.log2(num(f.sn_ref) / MAIN.s0);
  const noise = { value: num(f.sn_ref), ln: L, clipped: rawLn < MAIN.lo ? 'low' : rawLn > MAIN.hi ? 'high' : null };
  if (!rated) {
    // u_lim: level v3's limit (levelv3.limit), as native since 2026-12-19 (it was merged.u_limit)
    return { model: 'main', p: null, u_abs: null, u_lim: r.u_lim, e: null, terms, noise, level: ne ? 'noedge' : 'unsure', capped: '', airy };
  }
  let lv = BANDS.filter(b => r.S < b).length;
  if (r.capped) lv = Math.max(lv, 1);
  return { model: 'main', p: r.S / 100.0, u_abs: r.u, u_lim: r.u_lim, e: r.u - r.u_lim, terms, noise, level: LEVELS[lv], capped: r.capped ? capWhy(f) : '', airy };
}

// regdetail.describe of a frame the registration has not run on (the browser has none)
export function describe(fr) {
  const sn = num(fr.rb_sn_ref), ln = sn !== null && sn > 0 ? Math.log2(sn / MAIN.s0) : null; // bandladder.noise_level
  const out = { state: 'pending', why: '', ref: false, gd_z: null, x_rel: 0.0, bl_x: num(fr.bl_x), bl_rel: num(fr.bl_rel), bl_term: 0.0, bl_ln: ln };
  const mode = fr.af_mode;
  if ('rgd_ok' in fr && mode !== null && mode !== undefined && mode !== 'single' && !fr.zone_box)
    return { ...out, state: 'unregistered', why: `not a single-box or zone AF frame (AF mode ${mode}), so not registered` };
  return { ...out, why: RGD_WHY };
}

// ---- cutofflib ----
function unpack(text) {
  if (text === null || text === undefined) return null;
  const v = String(text).split(',').map(pf);
  if (v.length !== 2 + 2 * BINS || !v.every(Number.isFinite)) return null;
  return { side: Math.trunc(v[0]), masked: !!v[1], S: v.slice(2, 2 + BINS), V: v.slice(2 + BINS) };
}
function cutOf(S, V) {
  const z = S.map((s, i) => s / Math.sqrt(Math.max(V[i], 1e-30)));
  const df = F_MAX / BINS, fc = i => (i + 0.5) * df;
  let j = K0;
  while (j < BINS && z[j] >= Z_MIN) j++;
  if (j === K0) return [fc(K0) / 2, 'floor'];
  if (j === BINS) return [F_MAX, 'pinned'];
  const t = (z[j - 1] - Z_MIN) / Math.max(z[j - 1] - z[j], 1e-12);
  return [fc(j - 1) + t * df, 'ok'];
}
const minSide = iso => (typeof iso === 'number' && Number.isFinite(iso) && iso <= ISO_SPLIT ? MIN_SIDE_LO : MIN_SIDE_HI);
function square(h, w, iso) {
  const side = Math.min(MAX_SIDE, 2 * floordiv(Math.min(h, w), 2));
  if (side < minSide(iso)) return null;
  return [side, 2 * floordiv(h - side, 4), 2 * floordiv(w - side, 4)];
}

function offRow(id, name, area, why) { return { id, name, group: 'term', value: null, value_txt: '', z: null, state: 'off', why, area, layer: null }; }

function termRow(id, name, keys, ex, area, offWhy = null, missOff = null) {
  const ts = ex ? keys.map(k => ex.terms.find(t => t.name === k) || null) : [];
  if (offWhy || !ex || !ts.length || ts.includes(null) || (missOff && ts.every(t => t.missing))) return offRow(id, name, area, offWhy || missOff);
  const zs = ts.map(t => t.z), miss = ts.filter(t => t.missing).map(t => t.name), clip = ts.filter(t => t.clip).map(t => t.name);
  const why = miss.length ? 'no reading for ' + miss.join(', ') + ': the median stands in' : clip.length ? 'z clipped at 6 for ' + clip.join(', ') : '';
  const txt = ts.map(t => (t.value !== null ? t.name + ' ' + fg(t.value, 3) : t.name + ' –')).join(' · ');
  let z = null;
  if (!zs.includes(null)) { let s = 0; for (const v of zs) s += v; z = s / zs.length; }
  return { id, name, group: 'term', value: ts[0].value, value_txt: txt, z, state: 'ok', why, area, layer: null,
    parts: ts.map(t => ({ name: t.name, value: t.value, z: t.z })) };
}

function comp(row, b, rated, name) {
  if (row.state !== 'ok' || !rated || b.w === null) {
    if (row.state === 'ok' && b.why) row.weight_why = b.why;
    return row;
  }
  const bits = [ff(b.w, 2) + ' of the blur u'];
  if (b.m !== null) bits.push('its own blur ' + ff(b.m, 2) + ' log2 px' + (b.censored ? ' (a bound: the reading is at its pin)' : ''));
  if (b.sd_u !== null && b.w > 0) bits.push('scatter ± ' + ff(b.sd_u, 2) + ' log2 px');
  if (b.why) bits.push(b.why);
  Object.assign(row, { weight: b.w, contrib: b.c, weight_why: name + ': ' + bits.join('; ') });
  return row;
}
function putRd(terms, advs, rdOn, row) {
  if (!rdOn) { advs.push(row); return; }
  const i = terms.findIndex(t => t.id === 'rawnoise');
  terms.splice(i < 0 ? terms.length : i, 0, row);
}
function advWhy(why, g, ...keys) {
  if (why) return why;
  if (keys.some(k => g[k] === null || g[k] === undefined)) return 'no reading for this frame';
  return null;
}
function advisoryRow(id, name, area, offWhy, g, keys) {
  const row = { id, name, group: 'advisory', weight_why: 'burst-relative advisory, not in the score', value: null, value_txt: '', z: null,
    state: 'off', why: offWhy || '', area, layer: null };
  if (offWhy) return row;
  row.state = 'ok';
  row.why = 'burst-relative reading against burst median (not in the score)';
  row.value = g[keys[0]];
  row.value_txt = keys.filter(k => g[k] !== null && g[k] !== undefined).map(k => k + ' ' + ff(g[k], 3, '+')).join(' · ');
  row.z = id === 'greendetail' ? g.gd_z : null;
  return row;
}

export function cutoffRow(text, win, why = null, iso = null, gate = null) {
  const row = { id: 'cutoff', name: 'Spectral Cutoff', group: 'advisory', weight_why: 'advisory reading, not in the score', value: null,
    value_txt: '', z: null, state: 'off', why: why || '', area: null, layer: null, sub: 'advisory reading, not in the score' };
  if (why) return row;
  const cx = unpack(text);
  if (!cx) {
    if (gate !== null && gate !== undefined && gate !== 'on') row.why = `no reading: this frame has no RAW step (raw_gate ${gate})`;
    else if (win && square(win.h, win.w, iso) === null)
      row.why = `no reading: the target window is ${win.w} x ${win.h} px, under the minimum side of ${minSide(iso)} px at this ISO`;
    else row.why = 'no reading stored for this frame (analysed before the Spectral Cutoff, or its RAW step failed): re-analyse the folder';
    return row;
  }
  const [cut, st] = cutOf(cx.S, cx.V);
  const flag = { pinned: ' Range limit: the shared signal reaches 0.250, so this is a lower bound.', floor: ' Floor: no shared signal in the first bins.' }[st] || '';
  Object.assign(row, { state: 'ok', value: cut, value_txt: ff(cut, 3) + ' c/px · ' + ff(200 * cut, 0) + ' %',
    why: 'cut_i ' + ff(cut, 4) + ' cycles per sensor px, ' + ff(200 * cut, 0) + ' % of Nyquist (0.5), read on the centred ' + cx.side + ' px square of the target window.' + flag });
  if (cx.masked) row.sub += ' · mask bbox, not masked';
  if (win) {
    const side = Math.min(cx.side, win.w, win.h);
    row.area = { kind: 'rect', x: win.x + floordiv(win.w - side, 2), y: win.y + floordiv(win.h - side, 2), w: side, h: side };
  }
  return row;
}

function mapValue(id, v) {
  v = num(v);
  if (v === null) return [null, '', null];
  const [, lo, hi] = MAP_SCALE[id];
  const t = id === 'points' ? (Math.log(Math.max(v, 1e-3)) - Math.log(lo)) / (Math.log(hi) - Math.log(lo)) : (v - lo) / (hi - lo);
  const txt = id === 'alias' ? ff(100 * v, 0) + ' %' : id === 'grain' ? 'σ ' + ff(v, 2) : id === 'points' ? ff(v, 2) + ' px' : id === 'tiles' || id === 'edges' ? ff(v, 3) : ff(v, 2);
  return [v, txt, Math.min(1.0, Math.max(0.0, t))];
}

function blindRow(row) {
  for (const k of ['value', 'z', 'weight', 'contrib']) row[k] = null;
  row.value_txt = '';
  delete row.weight_txt; delete row.weight_why;
  if ('bar' in row) row.bar = null;
  if (['term', 'rule', 'advisory'].includes(row.group)) Object.assign(row, { state: null, why: '', badge: null });
  if (row.parts) row.parts = row.parts.map(p => ({ name: p.name }));
  return row;
}

export function statusOf(fr) {
  const cov = num(fr.fa_s_cov);
  const n0 = v => num(v) || 0;
  const nn = v => num(v) || NaN; // Python's "_num(v) or math.nan" (0.0 reads as NaN too)
  let det;
  if (fr.subj_box) {
    det = { short: 'found ' + ff(n0(fr.fa_s_conf), 2), detail: 'found ' + ff(n0(fr.fa_s_conf), 2) + ' · outline edge fit σ25 ' + ff(nn(fr.fa_s_bf25), 2) +
      ' px (' + Math.trunc(n0(fr.fa_s_bfn)) + ' pts) · boundary σ ' + ff(nn(fr.fa_s_bb), 2) + ' px · interior σ25 ' + ff(nn(fr.fa_s_ob25), 2) + ' px' +
      (cov !== null ? ' · ' + ff(100 * cov, 0) + ' % of box on subject' : '') };
  } else if (num(fr.fa_s_conf) === 0) det = { short: 'none found', detail: 'no subject found near the box' };
  else det = { short: 'not run', detail: 'detector not run' };
  // the Blur Meter is not in the browser version (owner, 2026-12-08), so with the switch on or off the motion entry is the
  // always-on smear detector's verdict, worded without the Blur Meter (native names the Experimental switch: MOTION_TXT)
  let mo;
  if (num(fr.mg_p) === null) mo = { short: '–', detail: MOTION_TXT.unrated };
  else if (fr.mg_cap === MOTION_WHY) mo = { short: 'smear', detail: MOTION_TXT.smear };
  else mo = { short: 'none', detail: MOTION_TXT.none };
  let mod;
  if (num(fr.mg_p) !== null) {
    const raw = fr.mg_model === 'main';
    mod = { short: 'Fusion Score · ' + (raw ? 'RAW' : 'J5'), detail: 'Fusion Score · ' + (raw ? 'RAW' : 'JPEG only (no RAW reading)') + (fr.mg_why ? ' (' + fr.mg_why + ')' : '') };
  } else mod = { short: 'Detail Contrast', detail: 'Detail Contrast' + (fr.mg_why ? ' (Fusion Score: ' + fr.mg_why + ')' : '') };
  return { detector: det, motion: mo, model: mod };
}

// the readings of a frame (librows.inputs: rawgate.merged_inputs of {**fr, **row}): the score module's fx_* columns
// (fx) and the row's own; NaN kept where Python keeps a NaN float, null where it gives None
export function features(fr, row, fx) {
  const r = { ...fr, ...row };
  const fin0 = v => (Number.isFinite(v) ? v : null);
  const rawBox = !!fx.raw;
  const es = rawBox ? pf(r.rb_es_n50) : pf(r.lib_es_n50);
  return {
    fa_p: fx.p ?? NaN, fa_tile75: fx.tile ?? NaN, sn_ref: fin0(fx.sn ?? NaN), box_src: 'raw', es_n50: fin0(es),
    x_E: pf(r.raw_ew_x), ew_s: pf(r.raw_ew_s), ew_se: pf(r.raw_ew_se), ew_state: r.raw_ew_state,
    fa_tiles: pf(r.fa_tiles), lum_z2_log10: fin0(pf(r.lum_z2_log10)), lum_r2post: fin0(pf(r.lum_r2post)),
    tdm: fin0(fx.tdm ?? NaN), tdf: fin0(fx.tdf ?? NaN), raw_cut: fin0(pf(r.raw_cut)), c_zc: fin0(fx.czc ?? NaN),
    airy: fx.airy ?? 0.0, _smear: !!fx.smear, _raw_box: rawBox,
  };
}

// af_viewer.rawf_of -> why: the reason a frame has no RAW features (rawgate.stored), or null
export function rawWhy(fr, row, fx) {
  const g = row.raw_gate;
  if (!['on', 'off', 'fail'].includes(g)) return null; // native reads the RAW now (libview.raw_for_view); its reason is only shown for J5
  if (g !== 'on') return row.raw_why || 'no RAW features';
  if (!Number.isFinite(fx.a ?? NaN))
    return 'no noise slope for this frame: its own estimate is not usable (a box as wide as the frame leaves no pixels outside it to read the noise from) and no frame of its settings has one';
  return null;
}

// rawgate.stored: the RAW features the first pass stored in a row (the edge width with the frame's own slope, the
// luminance readings, the decode), with the Frame Noise chain's slope and step; null with why when there are none
const STEP_NAMES = { 1: 'frame', 2: 'pool', 3: 'slope', 4: 'none' };
function rawStored(fr, row, fx) {
  const why = rawWhy(fr, row, fx);
  if (why !== null || !['on', 'off', 'fail'].includes(row.raw_gate)) return null;
  const st = num(fr.raw_step), step = num(fr.raw_a_used) !== null && [1, 2, 3].includes(st) ? st : 1;
  const s = row.raw_ew_state;
  return { x_E: num(row.raw_ew_x), ew_s: num(row.raw_ew_s), ew_se: num(row.raw_ew_se), ew_state: typeof s === 'string' && s ? s : null,
    ew_core: num(row.raw_ew_core), ew_share: num(row.raw_ew_share), lum_r2post: num(row.lum_r2post), lum_z2_log10: num(row.lum_z2_log10),
    decoder: row.raw_dec ?? null, ms: row.raw_ms ?? null, why: row.raw_why ?? null, noise_a: fx.a, noise_step: STEP_NAMES[step], stored: true };
}

// af_viewer.merged_of (libview.merged_view): the Inspector's headline, the Fusion Score of the frame's AF box (the
// explain dict of the frame alone, the same as its burst's: one-shot), or null with why. fr the served frame, row its
// stored row, fx the score module's readings, sc the scorer -> [headline or null, why or null]
export function mergedOf(fr, row, fx, sc) {
  if (!fr) return [null, 'the frame is not scored yet'];
  if (fr.tg_state && fr.mg_why) return [null, fr.mg_why];
  if (fr.af_mode !== 'single' && !fr.zone_box) return [null, fr.mg_why || 'the merged model scores the AF box of single-box frames or the target zone'];
  bind(sc);
  const feats = features(fr, row, fx);
  if (num(feats.fa_p) === null && num(feats.fa_tile75) === null && num(feats.es_n50) === null) return [null, 'the frame has no box reading in its AF box'];
  const r = { ...fr, ...row }, rawf = rawStored(fr, row, fx), why = rawWhy(fr, row, fx);
  const out = { ...fullExplain(feats, sc, fr, r), iso: num(fr.iso), rb_sn: num(r.rb_noise_sigma), sn_ref: num(feats.sn_ref), fa_sn: num('fa_sn' in row ? row.fa_sn : fr.fa_sn),
    version: MODEL_V, box_src: feats.box_src || 'raw', raw: rawf };
  if (out.model === 'J5') out.why = why || (feats._raw_box ? 'no reference-exposure noise: the frame has no noise line' : rawBoxWhy(r));
  // regdetail.describe whole (the headline's Registration line): the browser has no Burst Registration, so no frame is registered
  const sn = num(fr.rb_sn_ref);
  out.rgd = { ref: false, bl_x: num(fr.bl_x), bl_ln: sn !== null && sn > 0 ? Math.log2(sn / MAIN.s0) : null, ...describe(fr) };
  out.p_base = num(fr.mg_p_base);
  return [clean(out), null];
}
// merged.p_level: the chance of the Sharp level from e (log2 of the blur over the limit); a capped frame stays under 0.5
function pLevel(e, capped) {
  const room = Math.log2(100.0 / BANDS[0]) - e, p = 1.0 / (1.0 + Math.exp(-Math.min(700, Math.max(-700, K_SLOPE * room))));
  return capped ? Math.min(p, 0.49999999999999994) : p;
}
// merged.burst_explain of the frame alone, with the fields explain() leaves out (the headline shows them): score, p_lvl
// (merged.p_level), the terms' medians and scales, l_lens, the advisories, the motion readings and level v3's
// path; J5 its logit and weights. u_one (the pre-v3 blur, overridden by level v3; needs stage B; not shown) is not ported. fr the scored
// frame, r its readings ({...fr, ...row})
const V3_PARTS = ['content', 'diffr', 'ew', 'rd', 'smear', 'split', 'unmeas']; // sorted(levelv3.PARTS), every part on
function fullExplain(f, sc, fr, r) {
  const ex = explain(f, sc), g = num(r.mg_gd), b = num(r.bl_rel);
  const advisory = [{ name: 'xrel', label: 'Green Detail', value: g, z: g === null ? null : Math.log(Math.max(g, 0.0) + 0.1) },
    { name: 'bl', label: 'Burst Octaves', value: b, z: b === null ? null : b / 5.0 }];
  if (ex.model === 'J5') {
    let s = J5.bias;
    const terms = J5.terms.map(([, w, med, mu, sd], i) => { const t = ex.terms[i]; s += w * t.z; return { ...t, w, w0: w, mu, sd, median: med, term: w * t.z }; });
    return { ...ex, score: null, p_lvl: ex.p, logit: s, bias: J5.bias, intercept: J5.bias, terms, advisory };
  }
  const v = sc.levelOf(lvIn(f), f._smear), un = v.S === null, smear = !!f._smear;
  const terms = ex.terms.map((t, i) => (i < 3 ? { ...t, mu: MAIN.z[i][2], sd: MAIN.z[i][3], median: MAIN.z[i][1] } : { ...t, mu: null, sd: null, median: null }));
  return { ...ex, terms, score: un ? null : v.S, p_lvl: un ? null : pLevel(ex.e, v.capped), l_lens: num(r.l_lens) ?? 0.0, advisory,
    motion: { detected: smear, mb: num(r.box_mb), dir: num(r.box_mb_dir), px: num(r.blur_px), lvl: String(r.blur_lvl || (smear ? 'visible' : 'none')) },
    v3: { state: v.state, rated: !un, noedge: v.state === 'not-measurable', why: un ? V3_WHY[v.state === 'not-measurable' || v.state === 'noise-limited' ? v.state : 'none'] : '',
      u: v.u, u1: v.u1, u2: v.u2, ue: v.ue, parts: V3_PARTS } };
}
// rawgate.raw_box_why
function rawBoxWhy(r) {
  const g = r.raw_gate;
  if (g === 'off' || g === 'fail') return r.raw_why || 'no RAW reading';
  if (g === 'on') return 'the AF box is under 32 px: the RAW Box is not measured';
  return 'the row was analysed before the RAW step (clear the cache to analyse the folder again)';
}

// af_viewer.map_numbers: the numbers of the frame's Library View result (nums, libview.js mapNums; null when the
// Inspector has not made it), then the stored row's and the frame's for tiles, edges and points
export function mapNumbers(row, fr, nums = null) {
  const out = { ...(nums || {}) };
  const t = or(num(row.lib_es_c50), num(fr.fa_tile75));
  if (!('tiles' in out) && t !== null) out.tiles = t;
  const e = num(row.lib_es_n50);
  if (!('edges' in out) && e !== null) out.edges = e;
  const p = or(num(row.lib_ob_med), num(fr.fa_ob));
  if (!('points' in out) && p !== null) out.points = p;
  return out;
}

// librows.build for the AF target (no zone, no subject): fr the served frame, row the stored first-pass row, fx the score
// module's readings of the frame, geom {img, crop, sensor}, sc the scorer (levelOf, breakdown), burst {n, reg, pending}
// or null, maps (mapNumbers), whyRaw (rawWhy); -> the reply's dict
export function build({ fr, row, fx, geom, sc, bm = true, blind = false, burst = null, maps = null, whyRaw = null, feats: given = null }) {
  bind(sc);
  const box = afBox(row);
  const regA = box ? regions(box, geom) : {};
  const A = k => regA[k] ?? null;
  const feats = given || features(fr, row, fx); // given: generated readings (web/tests/librows_check.mjs --gen)
  const rawBox = feats._raw_box;
  const single = fr.af_mode === 'single';
  const scoring = single;
  let texture = scoring && num(feats.fa_tile75) === null;
  let noedge = false; // levelv3.ON: the merged27 rule is off
  const over = overNoise(feats);
  const g = describe(fr);
  let offWhy = null;
  if (!scoring) offWhy = 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone';
  else if (fr.tg_state && fr.mg_why) offWhy = fr.mg_why;
  else if (BOX_READINGS.every(k => num(feats[k]) === null)) offWhy = 'no box reading';
  const ex = offWhy !== null ? null : explain(feats, sc);
  const L = ex && ex.noise ? ex.noise.ln : null;
  const j5 = !!(ex && ex.model === 'J5');
  const j5Why = 'the frame is scored by the JPEG-only fallback: ' + (whyRaw || 'no RAW reading');
  if (j5) (texture = false), (noedge = scoring && noEdge(feats));
  const terms = [];
  let bd = null;
  if (ex && !j5) {
    bd = sc.breakdown(lvIn(feats), feats._smear);
    // the composition must be of the scored reading (librows.py compares with the scored explain dict, mg_ex; here the
    // frame's served mg_uabs): a frame scored on other readings shows no composition
    const bu = bd.lv_u, su = ex.u_abs === null ? null : num(fr.mg_uabs) ?? ex.u_abs;
    if (su !== null && (bu === null || Math.abs(bu - su) > U_TOL)) bd = null;
  }
  const rated = bd !== null && bd.total !== null;
  let advEs = null;
  for (const [id, name, keys, ak] of TERMS) {
    const area = A(ak) || A('box');
    const rowT = j5 && id !== 'afbox' ? offRow(id, name, area, j5Why) : termRow(id, name, keys, ex, area, offWhy);
    if (id === 'afbox' && A('shrink') && rawBox) rowT.area_shrink = A('shrink');
    if (id === 'edgesteep') {
      Object.assign(rowT, { group: 'advisory', weight_why: 'not read by the level (level v3): advisory, not in the score' });
      advEs = rowT;
      continue;
    }
    if (bd !== null) {
      if (id === 'afbox') {
        const t75 = num(feats.fa_tile75);
        if (rowT.state === 'ok') {
          rowT.value_txt = t75 !== null ? 'q75 ' + ff(t75, 3) : 'q75 –';
          if (t75 === null) rowT.why = 'no edge tile qualified: Box Edges is left out of the level, which reads the other readings (texture only)';
        }
        comp(rowT, bd.rows.be, rated, 'Box Edges');
        const fp = num(feats.fa_p);
        if (rowT.state === 'ok' && fp !== null) rowT.weight_why = (rowT.weight_why || '') + ' (fa_p ' + fg(fp, 3) + ', the library p, is not read by the level)';
      } else if (id === 'edgewidth') {
        const ew = num(feats.ew_s);
        if (rowT.state === 'ok' && ew !== null) (rowT.value = ew), (rowT.value_txt = ff(ew, 2) + ' px');
        comp(rowT, bd.rows.ew, rated, 'RAW Edge Width');
      } else if (id === 'detailsnr' && rowT.state === 'ok') {
        const tdf = num(feats.tdf), zf = tdf !== null ? 10.0 ** tdf : null;
        rowT.weight_txt = 'gate';
        rowT.weight_why = 'a gate, not a weight: the fine band is detected when z_f = 10^tdf reaches ' + fg(Z_F_MIN) + '; then the frame is measured and the RAW Edge Width may join the level';
        if (zf !== null) {
          rowT.value_txt = 'z_f ' + ff(zf, 1);
          rowT.weight_why += '; ' + (zf >= Z_F_MIN ? 'detected' : 'not detected') + ' on this frame';
        }
      }
    }
    terms.push(rowT);
  }
  // RAW noise
  const nz = ex ? ex.noise : null;
  const nrow = { id: 'rawnoise', name: 'RAW Noise', group: 'term', area: A('raw_box') || A('box'), layer: null };
  if (nz) {
    Object.assign(nrow, { value: nz.value, value_txt: nz.value !== null ? 'σ ' + ff(nz.value, 2) : '', z: nz.ln, state: 'ok', why: nz.clipped ? 'Ln clipped (' + nz.clipped + ')' : '' });
    if (bd !== null)
      Object.assign(nrow, { weight: BETA, weight_txt: 'w ' + ff(BETA, 2) + '/Ln',
        weight_why: 'the limit rises by ' + fg(BETA) + ' log2 px per Ln unit of noise (Ln ' + ff(bd.lv_ln, 2) + ', floored at 0); the noise also widens the scatter of every reading, which sets their weights',
        contrib: rated ? bd.noise : null });
  } else Object.assign(nrow, { value: num(feats.sn_ref), value_txt: '', z: null, state: 'off', why: offWhy || 'the frame is scored by the JPEG-only fallback: it has no noise term' });
  terms.push(nrow);
  if (bd === null) terms.push(offRow('levelcap', 'Level Cap', null, offWhy || (j5 ? j5Why : 'no level v3 composition for this frame')));
  if (bd !== null) {
    const sm = feats._smear;
    const crow = { id: 'levelcap', name: 'Level Cap', group: 'term', area: null, layer: null, value: null, z: null };
    if (!rated) Object.assign(crow, { value_txt: '', state: 'off', why: 'no score: nothing to cap' });
    else {
      const what = sm ? 'motion smear: S held between Soft and Probably sharp' : '';
      Object.assign(crow, { value: bd.cap, value_txt: bd.cap < 0 ? 'cap' : bd.cap > 0 ? 'floor' : !what ? 'none' : 'no change', state: 'ok',
        why: what || 'no cap: no motion smear', weight_txt: 'rule',
        weight_why: 'a rule, not a weight: a smear-detected frame is held at most at ' + fg(CAP_S) + '; a smeared frame at least at ' + fg(BANDS[2]),
        contrib: bd.cap });
    }
    terms.push(crow);
  }
  // the burst advisories (no registration in the browser: green_areas has no entry)
  const ga = null, ba = null;
  const noScore = ex === null || num(fr.mg_p) === null;
  let baseWhy = null;
  if (j5) baseWhy = j5Why;
  else if (noScore) baseWhy = 'no Fusion Score' + (fr.mg_why ? ': ' + fr.mg_why : '') + ', so no burst term is added';
  else if (g.state !== 'registered') baseWhy = g.why || 'no registration';
  else if (burst && burst.pending) baseWhy = 'the burst is incomplete: the registration has not reached every frame of it, so no burst term yet';
  let gdWhy = baseWhy;
  if (baseWhy === null && burst && (burst.reg ?? 0) < MIN_REG)
    gdWhy = (burst.n ?? 0) <= 1 ? 'a single frame, no burst: there is nothing to compare with' : 'the burst has ' + (burst.reg ?? 0) + ' registered frame(s) with a reading, fewer than ' + MIN_REG + ': no burst term';
  const advs = [];
  advs.push(advisoryRow('greendetail', 'Green Detail', ga, advWhy(gdWhy, g, 'gd_z', 'x_rel'), g, ['x_rel', 'gd_z']));
  advs.push(advisoryRow('bandladder', 'Burst Octaves', ba, advWhy(baseWhy, g, 'bl_rel', 'bl_rel'), g, ['bl_rel', 'bl_term']));
  const crw = cutoffRow(row.raw_cx || fr.raw_cx, A('window'), null, or(num(row.iso), num(fr.iso)), row.raw_gate);
  if (!j5) {
    Object.assign(crw, { group: 'term', weight_why: '', sub: '' });
    if (crw.state === 'ok' && crw.value !== null) crw.value_txt = ff(crw.value, 3) + ' c/px';
    if (offWhy !== null) Object.assign(crw, { state: 'off', why: offWhy });
    if (bd !== null) comp(crw, bd.rows.cut, rated, 'Spectral Cutoff');
    terms.splice(1, 0, crw);
  } else advs.push(crw);
  if (advEs !== null) advs.push(advEs);
  // RAW Detail
  let z2 = num(or(or(num(fr.lum_z2_log10), num(row.lum_z2_log10)), num(feats.lum_z2_log10)));
  let r2 = num(or(or(num(fr.lum_r2post), num(row.lum_r2post)), num(feats.lum_r2post)));
  const rdOn = !j5;
  const area2 = A('window') || A('box');
  if (z2 !== null || r2 !== null) {
    const txt = [];
    if (z2 !== null) txt.push('z2 ' + ff(10.0 ** z2, 1) + ' (' + ff(10.0 ** z2 / 1.94, 1) + ' null sd)');
    if (r2 !== null) txt.push('r2 ' + ff(r2, 2, '+'));
    const detected = z2 !== null && z2 >= RD_Z;
    const used = rdOn && bd !== null && bd.rows.rd.sd_u !== null;
    const shown = detected || used;
    const rdr = { id: 'rawdetail', name: 'RAW Detail', group: rdOn ? 'term' : 'advisory',
      weight_why: rdOn ? 'Fourier cross-spectrum (G1+G2) x conj(R+B) in 0.15-0.25 c/px; read by the level on plain targets only' : 'Fourier cross-spectrum (G1+G2) x conj(R+B); not in the score',
      value: shown ? z2 : null, value_txt: shown ? txt.join(' · ') + (detected ? '' : ' · not detected') : 'not detected', z: z2, state: shown ? 'ok' : 'off',
      why: shown
        ? rdOn
          ? 'fine-band detail between the green and the red/blue planes; it joins the level only on a plain target (no Box Edges reading, little coarse content), detected (3 null sd) or not, with its value (a read at its floor as a censored reading); its scatter is about 10 log2 px, so its weight is tiny; it never rates a frame on its own'
          : 'fine-band detail between the green and the red/blue planes, detected (3 null sd); advisory, not in the score (the level part rd is off)'
        : z2 !== null ? 'not detected: z2 ' + ff(10.0 ** z2, 1) + ' is below 3 null sd (' + ff(10.0 ** RD_Z, 1) + '); the fine band reads noise here' : 'no z2 reading',
      area: area2, layer: null };
    if (offWhy !== null) Object.assign(rdr, { state: 'off', why: offWhy });
    if (rdOn && bd !== null && !shown && offWhy === null && bd.rows.rd.why) rdr.why = bd.rows.rd.why + '; ' + rdr.why;
    if (rdOn && bd !== null) {
      if (rdr.state === 'ok' && bd.rows.rd.sd_u === null) rdr.weight_why = bd.rows.rd.why;
      comp(rdr, bd.rows.rd, rated, 'RAW Detail');
    }
    putRd(terms, advs, rdOn, rdr);
  } else {
    putRd(terms, advs, rdOn, { id: 'rawdetail', name: 'RAW Detail', group: rdOn ? 'term' : 'advisory',
      weight_why: rdOn ? 'Fourier cross-spectrum (G1+G2) x conj(R+B); read by the level on plain targets only' : 'Fourier cross-spectrum (G1+G2) x conj(R+B); not in the score',
      value: null, value_txt: '', z: null, state: 'off', why: 'no RAW Detail reading', area: area2, layer: null });
  }
  advs.push(z2 !== null
    ? { id: 'lum_z2', name: 'Fourier Cross-Z (z2)', group: 'advisory', weight_why: 'Fourier cross-spectrum z-score of Bayer green planes', value: z2, value_txt: ff(z2, 2), z: z2, state: 'ok',
      why: 'advisory, not in the score: the raw z of RAW Detail (log10), before its detection test', area: area2, layer: null }
    : { id: 'lum_z2', name: 'Fourier Cross-Z (z2)', group: 'advisory', weight_why: 'Fourier cross-spectrum z-score of Bayer green planes', value: null, value_txt: '', z: null, state: 'off',
      why: 'no lum_z2 reading', area: area2, layer: null });
  advs.push(r2 !== null
    ? { id: 'lum_r2', name: 'Fourier Ratio (r2)', group: 'advisory', weight_why: 'Fourier cross-spectrum energy ratio (G1+G2) x conj(R+B)', value: r2, value_txt: ff(r2, 2, '+'), z: r2, state: 'ok',
      why: 'Fourier correlation coefficient between green planes and red/blue channels', area: area2, layer: null }
    : { id: 'lum_r2', name: 'Fourier Ratio (r2)', group: 'advisory', weight_why: 'Fourier cross-spectrum energy ratio (G1+G2) x conj(R+B)', value: null, value_txt: '', z: null, state: 'off',
      why: 'no lum_r2 reading', area: area2, layer: null });
  // the display maps
  const isRaw = !!(geom.crop || (fr.file && fr.file.toLowerCase().endsWith('.cr3')));
  const mapRows = [];
  for (const [id, name] of [['tiles', 'Tile Map'], ['edges', 'Edge Map'], ['points', 'Blur Points'], ['grain', 'Noise Map'], ['band', 'Band Detail'], ['tex', 'Texture Map'], ['alias', 'Alias Map']]) {
    const [mv, mtxt, mbar] = mapValue(id, (maps || {})[id]);
    const rawOnly = id === 'alias';
    const state = rawOnly && !isRaw ? 'off' : box ? 'ok' : 'off';
    const why = rawOnly && !isRaw ? 'CR3 RAW only' : box ? (mv !== null ? '' : MAP_WHY) : 'the frame has no AF box';
    mapRows.push({ id, name, group: 'map', value: mv, value_txt: mtxt, bar: mbar,
      scale: 'bar: ' + MAP_SCALE[id][0] + ', ' + fg(MAP_SCALE[id][1]) + ' to ' + fg(MAP_SCALE[id][2]), z: null, state, why, layer: LAYER_OF[id], area: A('crop') });
  }
  const sn = num(feats.sn_ref), ceil = SN_MAX;
  const ruleRows = [{ id: 'noceil', name: 'Noise Ceiling', group: 'rule', value: sn, value_txt: sn !== null ? 'σ ' + ff(sn, 2) + ' of ' + ff(ceil, 2) : '', z: null,
    state: over ? 'warn' : scoring ? 'pass' : 'off', why: over ? OVERNOISE_WHY : 'noise within the fitted range',
    badge: scoring ? (over ? 'above ceiling: capped at likely' : 'within range') : null, area: null, layer: null }];
  const tile = num(feats.fa_tile75), weak = tile !== null && tile <= WEAK_EDGE_TILE;
  ruleRows.push({ id: 'noedge', name: 'No-Edge Rule', group: 'rule', value: tile, value_txt: tile !== null ? 'edge steepness ' + ff(tile, 3) : 'no edge tile', z: null,
    state: noedge || weak ? 'warn' : scoring ? 'pass' : 'off',
    why: noedge ? NOEDGE_WHY : texture ? 'no edge tile: a texture-only target, rated from its other readings with no cap'
      : scoring ? (weak ? 'weak edge tile steepness ' + ff(tile, 3) : 'a measurable edge tile') : 'the Fusion Score reads the AF box of single-box frames, or the Subject Fusion zone',
    badge: scoring ? (noedge ? 'no edge: capped at likely' : texture ? 'texture only' : weak ? 'weak edge' : 'edges ok') : null, area: null, layer: null });
  let rows = [...terms, ...advs, ...mapRows, ...ruleRows];
  if (blind) rows = rows.map(blindRow);
  let p = null, blur = null;
  if (ex) {
    p = ex.p;
    if (ex.model === 'main') {
      blur = { u_abs: ex.u_abs, u_lim: ex.u_lim, e: ex.e, airy: ex.airy, level: ex.level, capped: ex.capped };
      if (bd !== null && rated) Object.assign(blur, { base: bd.base, total: bd.total, rest: bd.rest, cap: bd.cap, binding: bd.binding });
    }
  }
  const out = { model: MODEL_V, p, level: fr.level ?? null, noise: { ln: L, sn_ref: sn }, box_src: ex ? feats.box_src || 'raw' : null, scorer: ex ? ex.model : null,
    blur, status: statusOf(fr), rows, img: geom.img ? [...geom.img] : null, crop_left: geom.crop ? geom.crop[0] : null, crop_top: geom.crop ? geom.crop[1] : null,
    coords: 'image px of the embedded JPEG, unrotated; sensor px = image px + (crop_left, crop_top)', bar_log2: BAR_LOG2,
    // level_of again: mw_breakdown's reply has lv_u and lv_S but not the state, the limit or the cap (native reads bd['level'])
    edge: bd !== null ? edgeCard(bd, sc.levelOf(lvIn(feats), feats._smear), feats) : null };
  if (blind) {
    Object.assign(out, { p: null, level: null, blur: null, blind: true, noise: { ln: null, sn_ref: null }, edge: null });
    out.status.model = { short: 'model hidden', detail: BLIND_WHY };
  }
  return clean(out);
}

// librows.edge_card: the Info panel's Edge crispness card (eagle, 2026-12-19): level v3's own blur over the limit
// e = u - u_lim (log2 sensor px, before the smear cap) at the level cuts, worded by what set u. lv: level_of of the frame
const EDGE_KEYS = ['strong', 'good', 'neutral', 'weak'], EDGE_WORDS = ['crisp', 'fairly crisp', 'soft', 'very soft'];
export function edgeCard(bd, lv, feats) {
  if (lv.S === null || lv.u === null) {
    const s = lv.state === 'not-measurable' ? 'No edge or fine detail clear enough to measure.'
      : lv.state === 'noise-limited' ? 'Edges cannot be told from the noise at this noise level.' : 'No edge reading.';
    return { band: null, e: null, source: 'unrated', sentence: s };
  }
  const e = lv.u - lv.u_lim, cuts = BANDS.map(b => Math.log2(100.0 / b));
  let i = cuts.findIndex(c => e < c);
  if (i < 0) i = 3;
  const w = EDGE_WORDS[i], be = bd.rows.be;
  let src, s;
  if (bd.binding === 'ew') {
    const ew = num(feats.ew_s);
    src = 'ew';
    s = `The crispest edges are ${w}` + (ew !== null && ew <= 0.40 + 1e-9 ? ' (edge width at the 0.40 px floor).' : ` (edge width ${ff(ew, 2)} px).`);
  } else if ((be.w ?? 0.0) >= 0.5) (src = 'be'), (s = `The target edges are ${w}.`);
  else if (be.sd_u !== null) (src = 'mixed'), (s = `The target edges and fine texture read ${w}.`);
  else (src = 'texture'), (s = `Few clean edges: the fine texture reads ${w}.`);
  const sPre = 100.0 * 2.0 ** -Math.max(0.0, e); // S before the smear rule (it caps S at CAP_S and floors it at the Soft cut)
  if (lv.S < sPre - 1e-9) s += ' Motion smear holds the level lower.'; // the tolerance: pow differs from Python's in the last bit
  else if (lv.S > sPre + 1e-9) s += ' Motion smear holds the level at Soft.';
  return { band: EDGE_KEYS[i], e, source: src, sentence: s };
}

// libview.clean: NaN and infinities as null
export function clean(o) {
  if (Array.isArray(o)) return o.map(clean);
  if (o && typeof o === 'object') return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, clean(v)]));
  if (typeof o === 'number' && !Number.isFinite(o)) return null;
  return o;
}
