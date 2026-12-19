// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/score.js - the Fusion Score of a folder's rows in the browser (step 3 of notes/2026-12-07-browser-port-spike.md):
// field/rawgate.py score_frames in WebAssembly (web/engine/score.cpp, built as web/app/scorewasm.js), then what
// field/score_target.py does with it for the page: fa_p / fa_level (rescore: cppmodel.classify_row with no subject
// columns, as the native viewer with the detector off), level (burst.verdicts), rank and n_ranked, the levels of the three
// keys (source_levels: box.yolo, sub.yolo nodata, mix.yolo the box level with its case) and the burst's best frame and
// level counts. Not ported: Burst Registration (gd_z, bl_rel: advisories with no weight), the subject stage, the burst
// analysis columns are web/app/burstcols.js, pre-capture web/app/precap.js. The why texts are field/*.py's, by code.

const NO_TARGET_WHY = 'No target: this frame has no single AF box and no subject is selected. Run subject detection (T) to rate it.';
const V3_WHY = { // merged._V3_WHY
  notmeas: 'no edge: no fine-band detail, no edge width and no spectral cutoff in the target (or only one at its lowest bin with too little coarse content): defocus or a featureless target; a box or mask on a part with clear edges can be rated',
  noiselim: 'cannot tell blur from noise: no fine-band detail above the noise at this ISO; more light on the subject (a longer shutter or a wider aperture, so a lower ISO at the same brightness) or a box or mask on a part with stronger edges would make it rateable',
  noread: 'no Box Edges or Spectral Cutoff reading in the target; a box or mask on a part with clear edges can be rated',
};
export const WHY = {
  notarget: NO_TARGET_WHY,
  notcpp: "the merged model needs the C++ library's box features (cpp box backend)",
  nodata: 'no box data (the library read nothing in the box)',
  empty: 'No detail in the target (sky or blank surface)', // emptytarget.EMPTY_WHY
  noisy: 'Too noisy to find detail in the target', // emptytarget.NOISY_WHY
  ...V3_WHY,
  j5noise: 'no reference-exposure noise: the frame has no noise line', // merged.why_j5
  motion: 'directional motion smear detected: level capped at most likely', // merged.MOTION_WHY
  overnoise: 'the measured noise is above the range the Fusion Score was fitted on: extrapolated, level at most likely',
  noedge: 'no measurable edge tile in the box: ranked, level at most likely', // merged.NOEDGE_WHY
};
// rawgate.raw_box_why: why a row has no RAW Box reading (the J5 fallback's why)
function rawBoxWhy(r) {
  const g = r.raw_gate;
  if (g === 'off' || g === 'fail') return r.raw_why || 'no RAW reading';
  if (g === 'on') return 'the AF box is under 32 px: the RAW Box is not measured';
  return 'the row was analysed before the RAW step (clear the cache to analyse the folder again)';
}
export function whyText(code, r) {
  if (!code) return '';
  if (code === 'j5raw') return rawBoxWhy(r);
  if (code === 'hold') return String(r.zone_hold);
  if (code === 'notarget') return (r.zone_why && String(r.zone_why)) || NO_TARGET_WHY;
  return WHY[code] ?? '';
}

// Python's float() of a text: 'nan', 'inf' and 'infinity' (any case, signed) are numbers; undefined where Python raises
const pyFloat = s => {
  const t = String(s).trim(), m = /^([+-]?)(nan|inf|infinity)$/i.exec(t);
  if (m) return /nan/i.test(m[2]) ? NaN : m[1] === '-' ? -Infinity : Infinity;
  const x = t ? Number(t) : NaN;
  return Number.isNaN(x) ? undefined : x;
};
// Python's float(v): NaN for None, '' and text that is not a number
const fl = v => (v === null || v === undefined || (typeof v === 'string' && !v.trim()) ? NaN : typeof v === 'boolean' ? +v : typeof v === 'string' ? pyFloat(v) ?? NaN : Number(v));
// Python's [float(x) for x in str(t).split(',')] with its length in ns; null when one piece is not a number or the count is off
function floats(t, ns) {
  if (t === null || t === undefined) return null;
  const v = String(t).split(',').map(pyFloat);
  return v.some(x => x === undefined) || !ns.includes(v.length) ? null : v;
}
// framenoise._craw: True for C-RAW, False for another Quality text, None (-1) without one
const craw = q => (typeof q !== 'string' || !q.trim() ? -1 : q.toLowerCase().replaceAll('-', '').replaceAll(' ', '').includes('craw') ? 1 : 0);
const SAME = ['rb_rc', 'iso', 'raw_nbits', 'fnum', 'raw_a', 'raw_a_se', 'raw_bins', 'raw_mw', 'raw_bg', 'raw_contam', 'raw_full', 'fn_a', 'fn_step',
  'fl', 'fd_mm', 'sensor_diag', 'img_w', 'img_h', 'raw_ew_x', 'raw_ew_s', 'box_mb', 'blur_px', 'lum_z2_log10', 'raw_cut'];
const BOXK = ['es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'hf_n', 'tx_ok', 'p_tex', 'es_q75_2p'];

// one row -> its input values by field name (web/tests/score_check.py marshal is the same)
export function inputs(r, ids) {
  const x = { burst: fl(r.burst), single: r.af_mode === 'single' ? 1 : 0, cpp: r.box_backend === 'cpp' ? 1 : 0,
    hold: typeof r.zone_hold === 'string' && r.zone_hold !== '' ? 1 : 0,
    gate: { on: 1, off: 2, fail: 3 }[r.raw_gate] ?? 0 };
  for (const k of SAME) x[k] = fl(r[k]);
  for (const p of ['rb_', 'lib_']) for (const k of BOXK) x[p + k] = fl(r[p + k]);
  const sid = v => (v === null || v === undefined ? -1 : (ids.has(v) || ids.set(v, ids.size), ids.get(v)));
  x.model_id = sid(r.Model);
  x.shutter_id = sid(r.ShutterMode);
  x.craw = craw(r.Quality);
  x.ew_state = { edge: 1, texture: 2 }[r.raw_ew_state] ?? 0;
  const ds = r.box_es_dirs; // merged.motion_smear: Python's min of the parsed list (float() reads 'nan' and 'inf'; min keeps
  // its first value against a NaN: 'nan 0.1' gives NaN, '0.2 nan 0.1' gives 0.1)
  if (typeof ds === 'string' && ds) {
    const v = ds.split(/\s+/).filter(Boolean).map(pyFloat);
    if (v.length && !v.some(y => y === undefined)) { let m = v[0]; for (const y of v) if (y < m) m = y; x.dirs_min = m; }
  }
  const td = floats(r.raw_td ?? '', [9, 11]);
  x.td_n = td ? td.length : 0;
  (td || []).forEach((v, i) => { x['td' + i] = v; });
  const cx = floats(r.raw_cx ?? '', [82]);
  x.cx_n = cx ? 1 : 0;
  (cx || []).slice(2).forEach((v, i) => { x['cx' + i] = v; });
  return x;
}

// the scorer over a loaded scorewasm.js module (its factory's result)
export function makeScorer(M) {
  const str = p => { const s = M.UTF8ToString(p); M._mw_free(p); return s; };
  const FIELDS = JSON.parse(str(M._mw_score_fields())), NF = FIELDS.length;
  const consts = JSON.parse(str(M._mw_score_consts())); // the model constants web/app/librows.js shares (pinned to field/ by score_check)
  if (NF !== M._mw_score_nfields()) throw new Error('scorewasm: field list');
  return {
    consts,
    // levelv3.level_of of one input (fa_tile75, raw_cut, sn_ref, airy, tdf, ew_s, c_zc, lum_z2_log10; NaN for None)
    levelOf(f, smear) {
      const p = M._malloc(8 * 8 + 9 * 8);
      try {
        M.HEAPF64.set(f, p >> 3);
        M._mw_level_of(p, smear ? 1 : 0, p + 64);
        const o = M.HEAPF64.subarray((p + 64) >> 3, (p + 64 >> 3) + 9), v = x => (Number.isNaN(x) ? null : x);
        return { state: ['measured', 'blur-evidenced', 'noise-limited', 'not-measurable'][o[0]], S: v(o[1]), u: v(o[2]), u1: v(o[3]), u2: v(o[4]), ue: v(o[5]), u_lim: v(o[6]), ln: v(o[7]), capped: o[8] === 1 };
      } finally { M._free(p); }
    },
    // levelv3.breakdown of one input (as levelOf): the composition of S the Library View's rows show
    breakdown(f, smear) {
      const p = M._malloc(8 * 8);
      try {
        M.HEAPF64.set(f, p >> 3);
        return JSON.parse(str(M._mw_breakdown(p, smear ? 1 : 0)));
      } finally { M._free(p); }
    },
    // rawgate.score_frames over the rows of one table (after grouping: burst set) -> one result object a row
    score(rows) {
      const ids = new Map(), n = rows.length, buf = new Float64Array(Math.max(1, n * NF)).fill(NaN);
      rows.forEach((r, i) => { const x = inputs(r, ids); FIELDS.forEach((k, j) => { if (k in x) buf[i * NF + j] = x[k]; }); });
      const p = M._malloc(buf.byteLength);
      try {
        M.HEAPF64.set(buf, p >> 3);
        return JSON.parse(str(M._mw_score(p, n)));
      } finally { M._free(p); }
    },
  };
}
export async function loadScorer(url) {
  const create = (await import(url)).default;
  return makeScorer(await create());
}

const LEVELS12 = ['sharp', 'likely', 'soft', 'verysoft'];
const PASS = ['sharp', 'likely'];
const nn = v => (Number.isFinite(v) ? v : null);
// cppmodel._state: pass / fail / null (cannot tell)
const state = (b, p) => (b === 'unsure' && !Number.isFinite(p) ? null : PASS.includes(b) ? 'pass' : ['unsure', 'wrongpart', 'soft', 'verysoft'].includes(b) ? 'fail' : null);
// pandas rank(ascending=False, method='min') of v within each group: 1 + the number of larger values
function rankIn(groups, val) {
  const rk = new Map();
  for (const g of groups.values()) for (const i of g) rk.set(i, 1 + g.filter(j => val[j] > val[i]).length);
  return rk;
}

// score the grouped rows (burst set, in time order) in place: the scored columns of rawgate.score_frames and
// score_target's page columns; returns the burst additions {burst: {best, levels, level_*...}}
export function scoreRows(scorer, rows) {
  const out = scorer.score(rows);
  rows.forEach((r, i) => {
    const o = out[i];
    Object.assign(r, {
      mg_p: o.mg_p, mg_rank: o.mg_rank, mg_p_lvl: o.mg_p_lvl, mg_e: o.mg_e, mg_uabs: o.mg_uabs, mg_airy: o.mg_airy,
      mg_tile75: o.mg_tile75, tg_l: o.tg_l, tg_u: o.tg_u, raw_a_used: o.raw_a_used, raw_step: o.raw_step, rb_sn_ref: o.rb_sn_ref,
      mg_model: o.model, mg_level: o.level, mg_box_src: o.box_src, tg_state: o.tg_state,
      mg_why: whyText(o.why, r), mg_cap: whyText(o.cap, r),
    });
    if (o.diff !== undefined) Object.assign(r, { diff: o.diff, diff_neff: o.diff_neff, diff_sa: o.diff_sa, diff_dr2: o.diff_dr2 });
    // the readings the Library View's rows show (rawgate.merged_inputs; librows.js), not a served column
    Object.defineProperty(r, '_fx', { value: { p: o.fx_p ?? NaN, tile: o.fx_tile ?? NaN, sn: o.fx_sn ?? NaN, tdm: o.fx_tdm ?? NaN, tdf: o.fx_tdf ?? NaN,
      czc: o.fx_czc ?? NaN, airy: o.fx_airy ?? 0.0, a: o.fx_a ?? NaN, raw: !!o.fx_raw, smear: !!o.fx_smear }, enumerable: false, configurable: true });
  });
  // boxbackend.finish_box: the fa_* box columns of a frame with a RAW Box are the RAW Box's (cppmodel.raw_fa); a frame
  // without one has its JPEG box's (cppmodel.legacy_fa, set by the first pass: worker.js, frame.cpp mw_jpeg_box)
  const rint = x => { const f = Math.floor(x), d = x - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : f % 2 === 0 ? f : f + 1; };
  for (const r of rows) {
    if (r.af_mode !== 'single' || fl(r.rb_rc) !== 0) continue;
    const t = fl(r.rb_tiles), obn = fl(r.rb_ob_n);
    Object.assign(r, { fa_tile75: fl(r.rb_es_q75), fa_tiles: Number.isNaN(t) ? 0 : Math.trunc(t), fa_hf: NaN,
      fa_sn: fl(r.rb_noise_sigma), fa_ob: fl(r.rb_ob_med), fa_obn: Number.isNaN(obn) ? 0 : rint(obn / 0.45) });
    for (const k of ['fa_tile75', 'fa_hf', 'fa_sn', 'fa_ob']) r[k] = nn(r[k]);
  }
  // rescore: cppmodel.classify_row = box_level with no subject columns; an Empty Target frame has none
  const lost = rows.map(r => r.af_mode !== 'single' || !!r.tg_state);
  const fa = rows.map((r, i) => {
    if (r.af_mode !== 'single' || r.box_backend !== 'cpp') return [NaN, 'nodata'];
    if (r.tg_state) return [NaN, 'nodata'];
    const p = r.mg_p ?? NaN, lv = r.mg_level;
    if (lv === 'unsure' || lv === 'noedge' || LEVELS12.includes(lv)) return [p, lv];
    return [NaN, 'unsure']; // a single cpp row always has a Fusion level here (score.cpp); kept for safety
  });
  const byBurst = new Map();
  rows.forEach((r, i) => { if (!byBurst.has(r.burst)) byBurst.set(r.burst, []); byBurst.get(r.burst).push(i); });
  const okIdx = new Map([...byBurst].map(([b, g]) => [b, g.filter(i => !lost[i] && Number.isFinite(fa[i][0]))]));
  const pv = fa.map(x => x[0]), rk = rankIn(okIdx, pv);
  const KEYS = ['box.yolo', 'sub.yolo', 'mix.yolo'];
  const kv = { 'box.yolo': fa, 'sub.yolo': rows.map(() => [NaN, 'nodata']), 'mix.yolo': fa };
  const kb = {};
  for (const k of KEYS) {
    const P = kv[k].map(x => x[0]), B = kv[k].map((x, i) => (lost[i] ? 'lost' : x[1] || 'nodata'));
    const ok = new Map([...byBurst].map(([b, g]) => [b, g.filter(i => !lost[i] && Number.isFinite(P[i]))]));
    kb[k] = { P, B, R: rankIn(ok, P), N: new Map([...ok].map(([b, g]) => [b, g.length])) };
  }
  rows.forEach((r, i) => {
    r.fa_p = nn(fa[i][0]);
    r.fa_level = fa[i][1];
    r.level = lost[i] ? 'lost' : fa[i][1] || 'nodata';
    r.rank = rk.has(i) ? rk.get(i) : null;
    r.n_ranked = okIdx.get(r.burst).length;
    r.levels = {};
    for (const k of KEYS) r.levels[k] = [nn(kb[k].P[i]), kb[k].B[i], kb[k].R.get(i) ?? null, kb[k].N.get(r.burst)];
    // source_levels: the AF+Subject case (cppmodel.combine with no subject: nosub, or none when the box cannot tell)
    r.levels['mix.yolo'].push(r.af_mode === 'single' && !r.tg_state ? (state(fa[i][1], fa[i][0]) !== null ? 'nosub' : 'none') : '');
  });
  const extra = new Map();
  for (const [b, g] of byBurst) {
    const first = (pred) => { const i = g.find(pred); return i === undefined ? null : rows[i].file; };
    const lv = {};
    for (const k of KEYS) {
      const c = x => g.filter(i => kb[k].B[i] === x).length;
      lv[k] = { best: first(i => kb[k].R.get(i) === 1), sharp: c('sharp'), likely: c('likely'), soft: c('soft'), verysoft: c('verysoft'), wrong: c('wrongpart') };
    }
    // burst.summarise's level part (s: the frames with a single box)
    const s = g.filter(i => rows[i].af_mode === 'single'), L = i => rows[i].level;
    const ns = g.map(i => !PASS.includes(L(i)));
    const kd = ns.findIndex((v, j) => j < ns.length - 1 && v && ns[j + 1]);
    const lostAt = g.find(i => L(i) === 'lost');
    const tms = i => (rows[i].t_ms ?? null);
    extra.set(b, {
      best: first(i => rk.get(i) === 1), levels: lv,
      sharp: g.filter(i => L(i) === 'sharp').length / g.length,
      sharp_of_tracked: s.length ? s.filter(i => L(i) === 'sharp').length / s.length : null,
      level_sharp: s.filter(i => L(i) === 'sharp').length, level_likely: s.filter(i => L(i) === 'likely').length,
      level_unsure: s.filter(i => L(i) === 'unsure').length, level_soft: s.filter(i => L(i) === 'soft').length,
      level_verysoft: s.filter(i => L(i) === 'verysoft').length, level_wrong: s.filter(i => L(i) === 'wrongpart').length,
      lost: g.filter(i => L(i) === 'lost').length,
      first_lost_ms: lostAt === undefined ? null : tms(lostAt),
      first_drop_ms: kd < 0 ? null : tms(g[kd]),
    });
  }
  return extra;
}
