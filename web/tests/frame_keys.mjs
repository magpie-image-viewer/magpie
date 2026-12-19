// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/frame_keys.mjs - the columns of the JPEG half of the native first pass (step 2a of
// notes/2026-12-07-browser-port-spike.md section 13) that frame_check.mjs and browser_frame_check.mjs compare. The
// Blur Meter columns (blur_*) are not ported (owner, 2026-12-08) and not compared
export const KEYS = [
  'box_es25', 'box_es40', 'box_es60', 'ring_es25', 'ring_es40', 'ring_es60', 'box_mb', 'box_mb_dir', 'box_es_dirs',
  'box_lapn', 'ring_lapn', 'box_mean', 'box_std', 'box_px', 'mbox',
  'gdesc', 'bdesc',
];

// the columns of the RAW half (steps 2b-1 and 2b-2: rawgate.add_to_row with the RAW Box rb_*; raw_ms and rb_ms are
// timings, rb_sn_ref comes from the scoring)
export const RAW_KEYS = [
  'lum_r2post', 'lum_z2_log10', 'raw_dec', 'raw_gate', 'raw_why', 'raw_gv', 'raw_a', 'raw_a_se', 'raw_bins', 'raw_mw',
  'raw_bg', 'raw_full', 'raw_contam', 'raw_nbits', 'raw_td', 'raw_cx', 'raw_cut',
  'raw_ew_x', 'raw_ew_s', 'raw_ew_se', 'raw_ew_state', 'raw_ew_core', 'raw_ew_share',
  'rb_rc', 'rb_es_c50', 'rb_es_n50', 'rb_ob_q25', 'rb_ob_med', 'rb_ob_n', 'rb_tiles_c', 'rb_hf_n', 'rb_tx_ok', 'rb_p_tex',
  'rb_es_q75', 'rb_noise_sigma', 'rb_tiles', 'rb_es_q75_2p',
];
const TIMINGS = ['raw_ms', 'rb_ms', 'lib_ms'];

// the RAW readings that go through an FFT or the C library's transcendental functions (cos / sin of the FFT twiddles,
// log, exp): musl (wasm) and glibc round a few of those differently in the last bit, so these compare within a relative
// tolerance (the numbers of a packed string one by one); every other column is compared exactly
// the RAW Box readings that are reductions in sharplib's kernels: a SIMD path (native AVX-512, the engine's SIMD128 build)
// sums them in another order than the scalar path, up to about 1e-4 relative (hf_n); --isa-tol compares these within it
// the JPEG box of a frame with no RAW Box (the J5 fallback, engine.js jpegBox; frame_check --jbox): cppmodel.row_features
// and legacy_fa, lib_ms a timing
export const JBOX_KEYS = ['noise_sigma', 'es_q50', 'es_q75', 'es_q75_2p', 'tiles', 'tiles_total', 'hf_snr', 'hp_snr', 'ob_med', 'ob_q25',
  'ob_q75', 'ob_n', 'noise_ref', 'es_n50', 'es_n75', 'tiles_n', 'hf_n', 'hp_n', 'es_c50', 'es_c75', 'tiles_c', 'tx', 'tx_ok', 'tx_s', 'p_tex']
  .map(k => 'lib_' + k).concat(['fa_tile75', 'fa_tiles', 'fa_hf', 'fa_sn', 'fa_ob', 'fa_obn', 'lib_model', 'lib_skip']);
export const ISA_KEYS = ['rb_hf_n', 'rb_p_tex', 'rb_noise_sigma', 'rb_es_c50', 'rb_es_n50', 'rb_ob_med', 'rb_ob_q25', 'rb_es_q75', 'rb_es_q75_2p',
  ...JBOX_KEYS.filter(k => !['lib_model', 'lib_skip', 'fa_tiles', 'fa_obn'].includes(k) && !/^lib_(tiles|ob_n|tx_ok)/.test(k))];
export const LIBM_KEYS = ['lum_r2post', 'lum_z2_log10', 'raw_td', 'raw_cx', 'raw_cut', 'raw_ew_x', 'raw_ew_s', 'raw_ew_se', 'rb_es_q75_2p', 'lib_es_q75_2p'];
const nums = v => (typeof v === 'string' && v.includes(',') ? v.split(',').map(Number) : typeof v === 'number' ? [v] : null);
export function near(a, b, tol) {
  const x = nums(a), y = nums(b);
  if (!x || !y || x.length !== y.length) return false;
  return x.every((p, i) => p === y[i] || Math.abs(p - y[i]) <= tol * Math.max(Math.abs(p), Math.abs(y[i])));
}

// the differences of the step 2a columns (or of keys) between a native row r and the browser's columns w (empty when
// identical)
export function diffCols(r, w, keys = KEYS, tol = 0, isaTol = 0) {
  const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null), out = [];
  for (const k of keys) {
    if (!(k in r) && !(k in w)) continue;
    if (k in r && k in w && tol > 0 && LIBM_KEYS.includes(k) && !same(r[k], w[k]) && near(r[k], w[k], tol)) continue;
    if (k in r && k in w && isaTol > 0 && ISA_KEYS.includes(k) && !same(r[k], w[k]) && near(r[k], w[k], isaTol)) continue;
    if (!(k in r) || !(k in w) || !same(r[k], w[k])) out.push(k + ' native ' + JSON.stringify(r[k])?.slice(0, 60) + ' web ' + JSON.stringify(w[k])?.slice(0, 60));
  }
  for (const k of Object.keys(w)) if (!keys.includes(k) && !TIMINGS.includes(k) && !k.startsWith('dbg_')) out.push(k + ': not a compared column');
  return out;
}
