// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/frame_keys.mjs - the columns of the JPEG half of the native first pass (step 2a of
// notes/2026-12-07-browser-port-spike.md section 13) that frame_check.mjs and browser_frame_check.mjs compare
export const KEYS = [
  'box_es25', 'box_es40', 'box_es60', 'ring_es25', 'ring_es40', 'ring_es60', 'box_mb', 'box_mb_dir', 'box_es_dirs',
  'box_lapn', 'ring_lapn', 'box_mean', 'box_std', 'box_px', 'mbox',
  'blur_px', 'blur_dir', 'blur_lvl', 'blur_la', 'blur_lc', 'blur_tiles', 'blur_max', 'blur_region', 'blur_meas', 'blur_cap', 'blur_skip',
  'gdesc', 'bdesc',
];

// the differences of the step 2a columns between a native row r and the browser's columns w (empty when identical)
export function diffCols(r, w) {
  const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null), out = [];
  for (const k of KEYS) {
    if (!(k in r) && !(k in w)) continue;
    if (!(k in r) || !(k in w) || !same(r[k], w[k])) out.push(k + ' native ' + JSON.stringify(r[k])?.slice(0, 60) + ' web ' + JSON.stringify(w[k])?.slice(0, 60));
  }
  for (const k of Object.keys(w)) if (!KEYS.includes(k)) out.push(k + ': not a step 2a column');
  return out;
}
