// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/engine.js - the calls of the crxfast WebAssembly module (crxweb.js, built from web/engine/mw.cpp and
// crxfast by web/build.sh) on a file path inside the module's file system. Used by worker.js (the browser, files
// mounted with WORKERFS) and by web/tests/engine_check.mjs (Node, NODEFS). One frame at a time, single threaded.
import { lutExposure, lutMatched, renderParams, LUT_N } from './params.js';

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

  return {
    abi: M.cwrap('mw_abi', 'number', [])(),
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
