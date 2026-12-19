// SPDX-License-Identifier: GPL-3.0-or-later
// field/libheat.py in the browser: the measurement maps behind the rows of the algorithm panel (GET /api/libview/heat)
// for the rows the browser reads (afbox, edgewidth, rawnoise; Green Detail and Burst Octaves need Burst Registration,
// which stays native). The library part runs in the engine (rawframe.cpp mw_heat, on the pixels of the scored reading);
// this module checks the row as libheat does, shapes the reply and rounds as libheat's _r (Python round, half to even).
// Display only: nothing here changes a score or a stored row.
import { f as pyf } from './pyfmt.js';

export const ROWS = ['afbox', 'edgewidth', 'rawnoise', 'greendetail', 'bandladder']; // libheat.ROWS
export const ENGINE_ROWS = ['afbox', 'edgewidth', 'rawnoise'];
export const MAX_DOTS = 9000; // libheat.MAX_DOTS
export const EDGE_LO = -1.0, EDGE_HI = 3.0, ES_HI = 1.0; // libheat
export const BLOCK = 16; // heatlib_box.BLOCK
const STATES = ['none', 'texture', 'edge', 'lowsnr']; // heatlib_eg.EDGE_STATES

// libheat._r: v rounded to k decimals, null when missing or not finite
export const r = (v, k = 3) => (typeof v === 'number' && Number.isFinite(v) ? Number(pyf(v, k)) : null);
// an f-string number: the engine sends a NaN as null, which Python prints 'nan'
const F = (v, k) => (typeof v === 'number' ? pyf(v, k) : 'nan');

// rawgate._box: the frame's single AF box [x0, y0, x1, y1] (image px), or throws the reason
export function boxOf(row) {
  let b = String(row.af_boxes || '').split(';')[0].split(',');
  b = b.length === 4 && b.every(v => /^\s*[+-]?\d+\s*$/.test(v)) ? b.map(v => parseInt(v, 10)) : [];
  if (row.af_mode !== 'single' || b.length !== 4) throw new Error('the frame has no single AF box');
  if (b[2] <= b[0] || b[3] <= b[1]) throw new Error('the camera recorded no AF area on this frame');
  return b;
}

// the rows libheat answers without the engine: {reply} or null (the engine's turn). name: the file name
export function early(rid, name) {
  if (!ROWS.includes(rid)) return { ok: false, why: 'this row has no heat' };
  if (rid === 'bandladder') return { kind: 'outline', info: 'outline only, no heat', ms: 0.0 }; // no registration entry
  if (rid === 'greendetail') return { ok: false, why: 'the frame is not registered to its burst' };
  if (!/\.cr3$/i.test(name)) return { ok: false, why: 'the heat needs the RAW of a CR3' };
  return null;
}

// libheat._afbox / _edgewidth / _rawnoise of the engine's reply j (mw_heat)
export function shape(rid, j) {
  let out;
  if (rid === 'afbox') {
    const t = j.tiles, rects = [];
    for (let i = 0; i < t.length; i += 5) rects.push([t[i] + j.rx, t[i + 1] + j.ry, t[i + 2] - t[i], t[i + 3] - t[i + 1], r(t[i + 4])]);
    out = { kind: 'tiles', rects, lo: 0.0, hi: ES_HI, scored: r(j.es_q75_scored, 4),
      info: `${j.n_qualified} of ${rects.length} tiles qualified; es_q75 ${F(j.es_q75, 3)} (the scored value is their 75th percentile)`, ms: j.ms };
  } else if (rid === 'rawnoise') {
    const u = j.used, blocks = [];
    for (let i = 0; i < u.length; i += 2) blocks.push([u[i] + j.rx, u[i + 1] + j.ry]);
    out = { kind: 'flat', size: BLOCK, blocks, info: `${blocks.length} of ${j.n_blocks} blocks are flat and enter the noise sigma ${F(j.noise_sigma, 3)}`,
      scored: r(j.scored, 4), ms: j.ms };
  } else {
    const ix = j.wsx - j.crop_left, iy = j.wsy - j.crop_top, P = j.points, B = j.blocks, nb = B.length / 4;
    const solved = i => B[4 * (i < 0 ? i + nb : i) + 2] === 0; // numpy's solved[pts['block']] (a negative index wraps)
    let px = [], py = [], pb = [];
    for (let i = 0; i < P.length; i += 3) if (solved(P[i + 2])) px.push(P[i]), py.push(P[i + 1]), pb.push(P[i + 2]);
    const k = Math.max(1, Math.ceil(px.length / MAX_DOTS));
    if (k > 1) { const s = (a) => a.filter((_, i) => i % k === 0); px = s(px), py = s(py), pb = s(pb); }
    const bx = [], by = [], bs = [], bv = [];
    for (let i = 0; i < nb; i++) bx.push(B[4 * i] + ix), by.push(B[4 * i + 1] + iy), bs.push(B[4 * i + 2]), bv.push(B[4 * i + 2] === 0 ? r(B[4 * i + 3]) : null);
    out = { kind: 'dots', state: STATES[j.state], px: px.map(v => v + ix), py: py.map(v => v + iy), pb, bx, by, bs, bv, size: j.block_px,
      lo: EDGE_LO, hi: EDGE_HI, stride: k,
      info: `edge state ${STATES[j.state]}, ${j.core} edge px, ${j.n_blocks} blocks` + (j.s_hat != null ? `, width s ${pyf(j.s_hat, 2)} px` : ''), ms: j.ms };
  }
  out.crop_left = j.crop_left, out.crop_top = j.crop_top;
  return out;
}

// the reply as libheat.build ends it: ok, id, total_ms, ms rounded; an empty why gets libheat's default reason
export function finish(rid, out, t0) {
  if (out.ok === false) return out.why ? out : { ...out, why: 'the reading gave no map for this row on this frame' };
  return { ...out, ok: true, id: rid, total_ms: Math.round(10 * (performance.now() - t0)) / 10, ms: r(out.ms, 2) };
}
