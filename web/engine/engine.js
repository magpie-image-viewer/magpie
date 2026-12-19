// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/engine.js - the calls of the crxfast WebAssembly module (crxweb.js, built from web/engine/mw.cpp and
// crxfast by web/build.sh) on a file path inside the module's file system. Used by worker.js (the browser, files
// mounted with WORKERFS) and by web/tests/engine_check.mjs (Node, NODEFS). One frame at a time, single threaded.
import { lutExposure, lutMatched, renderParams, LUT_N } from './params.js';
import { jpegSize } from './cr3.js';

export const META_PARTIAL = 0x1, META_MORE = 0x2; // crxfast/meta.h flags

export function makeEngine(M) {
  const open = M.cwrap('mw_open', 'number', ['string']);
  const close = M.cwrap('mw_close', null, ['number']);
  const lastError = M.cwrap('mw_last_error', 'string', []);
  const infoJson = M.cwrap('mw_info_json', 'number', ['number']);
  const metaJson = M.cwrap('mw_meta_json', 'number', ['number', 'number', 'number']);
  const metaPathJson = M.cwrap('mw_meta_path_json', 'number', ['string', 'number', 'number']);
  const renderRgba = M.cwrap('mw_render_rgba', 'number',
    ['number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number']);
  const takeText = p => {
    const s = M.UTF8ToString(p);
    M._free(p);
    return s;
  };
  const luts = new Map(); // tone + ev -> LUT
  const lutOf = (tone, ev) => {
    const k = tone + ':' + (ev || 0);
    if (!luts.has(k)) luts.set(k, tone === 'std' ? lutMatched() : lutExposure(ev));
    if (luts.size > 8) luts.delete(luts.keys().next().value);
    return luts.get(k);
  };
  // fn(handle), or orElse(reason) when crxfast cannot open the file (a frame geometry it does not decode)
  const withHandle = (path, fn, orElse) => {
    const h = open(path);
    if (!h && orElse) return orElse('crxfast: ' + lastError());
    if (!h) throw new Error('crxfast: ' + lastError());
    try {
      return fn(h);
    } finally {
      close(h);
    }
  };
  const info = h => {
    const p = infoJson(h);
    if (!p) throw new Error('crxfast: ' + lastError());
    return JSON.parse(takeText(p));
  };

  const frameJpeg = M.cwrap('mw_frame_jpeg', 'number',
    ['number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number']);
  const focusMap = M.cwrap('mw_focusmap', 'number', ['number', 'number', 'number', 'number', 'number', 'number', 'number', 'number', 'number']);
  const frameRaw = M.cwrap('mw_frame_raw', 'number', ['string', 'number', 'number', 'number', 'number', 'number', 'number', 'number']);
  const jpegRgb = M.cwrap('mw_jpeg_rgb', 'number', ['number', 'number', 'number', 'number', 'number', 'number', 'number']);
  const fkLocalRange = M.cwrap('fk_local_range_f32', 'number', ['number', 'number', 'number', 'number', 'number']);
  const fkGblur = M.cwrap('fk_gblur_f32', 'number', ['number', 'number', 'number', 'number', 'number', 'number']);
  const lvRun = M.cwrap('mw_libview', 'number', ['string', ...Array(16).fill('number')]);
  const lvFree = M.cwrap('mw_libview_free', null, []);
  const heatRun = M.cwrap('mw_heat', 'number', ['string', ...Array(8).fill('number')]);
  const cropRun = M.cwrap('mw_target_crop', 'number', ['string', 'number', 'number', 'number', 'number', 'number']);
  const jpegBox = M.cwrap('mw_jpeg_box', 'number', Array(15).fill('number'));
  const bytesIn = a => {
    const p = M._malloc(Math.max(1, a.length));
    M.HEAPU8.set(a, p);
    return p;
  };

  return {
    abi: M.cwrap('mw_abi', 'number', [])(),
    // the JPEG half of the native first-pass row (web/engine/frame.cpp: fastframe.analyse's box statistics and
    // preview descriptors; no Blur Meter): jpg the full-size camera JPEG, prv the PRVW preview or null (their sizes from cr3.js
    // jpegSize), mode 'single' | 'multi' |
    // 'none' and mbox [x0, y0, x1, y1] or null (rows.js measuredBox). -> the columns, or {why}
    frameJpeg(jpg, prv, { mode, mbox }) {
      const pj = bytesIn(jpg), pp = prv ? bytesIn(prv) : 0, pw = M._malloc(4);
      try {
        const b = mbox || [0, 0, 0, 0];
        // (the preview's size is qw x qh: a [pw, ph] here once shadowed the why pointer pw, so the call wrote its why
        // into the module's memory at the preview's width, 1620, every frame)
        const [W, H] = jpegSize(jpg) || [0, 0], [qw, qh] = (prv && jpegSize(prv)) || [0, 0];
        const p = frameJpeg(pj, jpg.length, W, H, pp, prv ? prv.length : 0, qw, qh, { single: 1, multi: 2 }[mode] || 0, mbox ? 1 : 0,
          b[0], b[1], b[2], b[3], pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        return JSON.parse(takeText(p));
      } finally {
        for (const p of [pj, pp, pw]) if (p) M._free(p);
      }
    },
    // boxbackend.finish_box after the RAW half of a single-box frame (worker.js and the Node stand-in share it): rc the RAW
    // half's reply (its columns, or {why}); a frame with no RAW Box measures its JPEG box (jpegBox, the J5 fallback). Not a
    // frame native reads with rawpy ('not ported', as the why or the columns' raw_why): native has its RAW Box there, so the
    // browser leaves it unrated rather than rate it otherwise. box the AF box in ints (the row's af_boxes). -> {jbox} (the
    // columns), {jboxWhy}, or null (a RAW Box, or nothing to measure)
    finishBox(jpg, mbox, box, iso, rc) {
      const noBox = (rc.why ? true : rc.rb_rc !== 0) && !/not ported/.test(rc.why || rc.raw_why || '');
      if (!noBox || !mbox || box.length !== 4 || !box.every(Number.isInteger)) return null;
      const j = this.jpegBox(jpg, mbox, box, iso);
      return j.why ? { jboxWhy: j.why } : { jbox: j };
    },
    // the JPEG box of a single-box frame with no RAW Box (the J5 fallback, web/engine/frame.cpp mw_jpeg_box): jpg the
    // full-size JPEG, mbox the measured box (rows.js measuredBox), box the AF box in ints (the row's af_boxes), iso the
    // frame's ISO (NaN: none). -> the row columns (lib_*, fa_*), or {why} ('small': the library refuses the box)
    jpegBox(jpg, mbox, box, iso) {
      const pj = bytesIn(jpg), pw = M._malloc(4);
      try {
        const [W, H] = jpegSize(jpg) || [0, 0];
        const p = jpegBox(pj, jpg.length, W, H, mbox[0], mbox[1], mbox[2], mbox[3], box[0], box[1], box[2], box[3], Number.isFinite(iso) ? iso : NaN, pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        return JSON.parse(takeText(p));
      } finally {
        M._free(pj), M._free(pw);
      }
    },
    // the RGB pixels of the half-open region [x0, x1) x [y0, y1) of a JPEG (web/engine/frame.cpp mw_jpeg_rgb:
    // libjpeg-turbo's decode, as field/tjdec.decode(jpg, region, 1, gray=False)). -> {rgb (Uint8Array, rows of
    // (x1 - x0) * 3 bytes), width, height} or {why}
    jpegRgb(jpg, [x0, y0, x1, y1]) {
      const w = x1 - x0, h = y1 - y0;
      if (!(w > 0 && h > 0)) return { why: 'empty region' };
      const pj = bytesIn(jpg), po = M._malloc(w * h * 3);
      try {
        const rc = jpegRgb(pj, jpg.length, x0, y0, x1, y1, po);
        if (rc) return { why: 'the JPEG region does not decode (status ' + rc + ')' };
        return { rgb: M.HEAPU8.slice(po, po + w * h * 3), width: w, height: h };
      } finally {
        M._free(pj), M._free(po);
      }
    },
    // the Library View's measurement (web/engine/rawframe.cpp mw_libview: field/libview.py analyse up to the library's
    // debug call): path the mounted CR3 (raw: its RAW grey, libview._grey; else the luma of jpg, the full-size JPEG),
    // box [x0, y0, x1, y1] the box measured (image px), abox the frame's single AF box (its RAW read gives the shrink
    // plan) or null, iso the frame's ISO. -> {R, feat, dbg, grey, disp (RAW only), crop, block_sigma, block_range,
    // block_grey, block_used, grain_sigma, edge_c, edge_n, points (n x 6 float32), pass (int32)} or {why}
    libview(path, jpg, { raw, box, abox, iso }) {
      const pj = bytesIn(jpg), pw = M._malloc(4);
      try {
        const [W, H] = jpegSize(jpg) || [0, 0], a = abox || [0, 0, 0, 0], i = iso == null || iso === '' ? NaN : Number(iso);
        const p = lvRun(path || '', pj, jpg.length, W, H, raw ? 1 : 0, abox ? 1 : 0, a[0], a[1], a[2], a[3], box[0], box[1], box[2], box[3], i, pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        const j = JSON.parse(takeText(p));
        const T = { grey: Uint8Array, disp: Uint8Array, crop: Float32Array, block_sigma: Float32Array, block_range: Float32Array,
          block_grey: Float32Array, block_used: Uint8Array, grain_sigma: Float32Array, edge_c: Uint8Array, edge_n: Uint8Array,
          points: Float32Array, pass: Int32Array };
        const out = { R: j.R, feat: j.feat, dbg: j.dbg };
        for (const [k, C] of Object.entries(T)) {
          const [ad, n] = j.bufs[k];
          out[k] = new C(M.HEAPU8.buffer.slice(ad, ad + n * C.BYTES_PER_ELEMENT));
        }
        return out;
      } finally {
        lvFree();
        M._free(pj), M._free(pw);
      }
    },
    // the library part of field/libheat.py for one row (web/engine/rawframe.cpp mw_heat): path the mounted CR3, rid
    // 'afbox' | 'edgewidth' | 'rawnoise', box the frame's single AF box (image px), iso its ISO, a the Frame Noise chain's
    // slope (rawgate.noise_of; the edge width needs it) -> the JSON of mw_heat (heat.js shapes it) or {why}
    heat(path, rid, { box, iso, a }) {
      const pw = M._malloc(4);
      try {
        const i = iso == null || iso === '' ? NaN : Number(iso), r = { afbox: 0, edgewidth: 1, rawnoise: 2 }[rid];
        const p = heatRun(path || '', r, box[0], box[1], box[2], box[3], i, a == null ? NaN : Number(a), pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        return JSON.parse(takeText(p));
      } finally {
        M._free(pw);
      }
    },
    // the Debug package's target crops (rawframe.cpp mw_target_crop: debugpack.target_crops, rawcrop.luma with the full
    // decode and the frame's measured black): region [x0, y0, x1, y1] image px, rounded and clipped by the caller ->
    // {w, h, a16 (Uint16Array, linear luma * 65535), g8 (Uint8Array, the Scoring Tone)} (copies) or {why}
    targetCrop(path, [x0, y0, x1, y1]) {
      const pw = M._malloc(4);
      try {
        const p = cropRun(path || '', x0, y0, x1, y1, pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        try {
          const w = M.getValue(p, 'i32'), h = M.getValue(p + 4, 'i32'), n = w * h;
          const a16 = new Uint16Array(n);
          a16.set(new Uint16Array(M.HEAPU8.buffer, p + 8, n)); // p + 8 is 2-aligned: malloc returns 8-aligned memory
          return { w, h, a16, g8: M.HEAPU8.slice(p + 8 + 2 * n, p + 8 + 3 * n) };
        } finally {
          M._free(p);
        }
      } finally {
        M._free(pw);
      }
    },
    // field/native's kernels as the native noise model runs them (focuskern.c): sharp.local_range of a float32 h x w
    // image (window k px) -> Float32Array, and focus_abs._gblur with the 2r + 1 taps of kernel -> Float64Array
    localRange(y, h, w, k) {
      const py = M._malloc(4 * h * w), po = M._malloc(4 * h * w);
      try {
        M.HEAPF32.set(y, py >> 2);
        if (fkLocalRange(py, h, w, k, po)) throw new Error('fk_local_range_f32 failed');
        return M.HEAPF32.slice(po >> 2, (po >> 2) + h * w);
      } finally {
        M._free(py), M._free(po);
      }
    },
    gblur(y, h, w, kernel, r) {
      const py = M._malloc(4 * h * w), pk = M._malloc(8 * kernel.length), po = M._malloc(8 * h * w);
      try {
        M.HEAPF32.set(y, py >> 2);
        M.HEAPF64.set(kernel, pk >> 3);
        if (fkGblur(py, h, w, pk, r, po)) throw new Error('fk_gblur_f32 failed');
        return M.HEAPF64.slice(po >> 3, (po >> 3) + h * w);
      } finally {
        M._free(py), M._free(pk), M._free(po);
      }
    },
    // the focus map's chunk measures of grid rows [r0, r1) (web/engine/frame.cpp mw_focusmap; field/focusmap.py
    // compute): jpg the full-size camera JPEG, iso the frame's ISO (null: 0), chunk the chunk side in px.
    // -> {W, H, cols, rows, r0, r1, p_raw, es_c, es_n, tiles} or {why}
    focusMap(jpg, { iso, chunk, r0 = 0, r1 = 1 << 30 }) {
      const pj = bytesIn(jpg), pw = M._malloc(4);
      try {
        const [W, H] = jpegSize(jpg) || [0, 0], i = iso == null || iso === '' ? NaN : Number(iso);
        const p = focusMap(pj, jpg.length, W, H, i, chunk, r0, r1, pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        return JSON.parse(takeText(p));
      } finally {
        M._free(pj), M._free(pw);
      }
    },
    // the RAW half of the native first-pass row, part 1 (web/engine/rawframe.cpp: rawgate.add_to_row before the RAW
    // Box): path the mounted CR3, box [x0, y0, x1, y1] the single AF box (embedded-JPEG px; null for a frame without
    // one: no RAW columns), iso the frame's ISO. -> the columns, or {why}
    frameRaw(path, { box, iso }) {
      const pw = M._malloc(4);
      try {
        const b = box || [0, 0, 0, 0], i = iso == null || iso === '' ? NaN : Number(iso);
        const p = frameRaw(path, box ? 1 : 0, b[0], b[1], b[2], b[3], i, pw);
        if (!p) return { why: M.UTF8ToString(M.getValue(pw, 'i32')) };
        return JSON.parse(takeText(p));
      } finally {
        M._free(pw);
      }
    },
    // {info, meta, metaStatus, metaWhy, openWhy}: the crxfast info and the ExifTool-named tags (partial mode plus the
    // second tier, the CTMD keys included: the file is open). A file crxfast cannot open gets info null, openWhy, and
    // the tags read from its header alone (crxfast_read_meta_path, as field/fastmeta.py)
    meta(path, flags = META_PARTIAL | META_MORE) {
      const read = (call, inf, openWhy = '') => {
        const st = M._malloc(4);
        try {
          const p = call(st);
          const status = M.getValue(st, 'i32');
          const why = status ? lastError() : '';
          return { info: inf, meta: p ? JSON.parse(takeText(p)) : null, metaStatus: status, metaWhy: why, openWhy };
        } finally {
          M._free(st);
        }
      };
      return withHandle(path, h => read(st => metaJson(h, flags, st), info(h)), why => read(st => metaPathJson(path, flags, st), null, why));
    },
    // the RAW view of the frame: {rgba: Uint8Array (a copy), width, height, params} or {why} (also when crxfast cannot
    // open the file)
    render(path, { tone = 'exp', ev = 0, prune = false } = {}) {
      return withHandle(path, h => {
        const prm = renderParams(info(h));
        if (prm.why) return { why: prm.why };
        const [x0, y0, x1, y1] = prm.box, w = x1 - x0, hh = y1 - y0;
        const lut = lutOf(tone, ev);
        const fl = a => {
          const p = M._malloc(4 * a.length);
          M.HEAPF32.set(a, p >> 2);
          return p;
        };
        const pb = fl(prm.black), pw = fl(prm.wb), pm = fl(prm.rgbCam), pl = M._malloc(LUT_N), po = M._malloc(w * hh * 4);
        try {
          if (!po) return { why: 'out of memory for the RAW view' };
          M.HEAPU8.set(lut, pl);
          const st = renderRgba(h, x0, y0, x1, y1, prune ? 1 : 0, pb, prm.white, pw, pm, pl, po);
          if (st) return { why: 'crxfast_render failed: ' + lastError() };
          return { rgba: M.HEAPU8.slice(po, po + w * hh * 4), width: w, height: hh, params: prm };
        } finally {
          for (const p of [pb, pw, pm, pl, po]) if (p) M._free(p);
        }
      }, why => ({ why }));
    },
  };
}
