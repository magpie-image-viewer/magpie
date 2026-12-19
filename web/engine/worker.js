// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/worker.js - one engine worker (module worker): the crxfast WebAssembly module and the image jobs of one
// frame at a time. Messages {id, op, file, ...} -> {id, ok, ...} (buffers transferred). Ops:
//   meta   -> {info, meta, metaStatus, metaWhy, img: [width, height] of the full-size JPEG or null, imgWhy}; with
//             frame: true also cols, the JPEG half of the first-pass row (engine.js frameJpeg: box statistics and
//             preview descriptors; the Blur Meter is not ported), or colsWhy when it could not be made
//   render -> {rgba (ArrayBuffer), width, height} or {why}: the RAW view (tone 'exp' | 'std', ev, prune); with
//             encode 'jpeg' {jpeg, width, height} instead (quality 0.92, as the native RAW view's JPEG)
//   prvw   -> {jpeg}: the PRVW preview of the header (or the full JPEG shrunk to 1620 px when there is none, or the RAW
//             view at 1620 px when the file has no JPEG: HDR PQ)
//   thumb  -> {jpeg}: the preview at a quarter size, quality 0.8 (af_viewer.thumb_bytes)
//   full   -> {jpeg} or {why}: the full-size camera JPEG, its EXIF orientation reset to 1
//   focusmap -> the chunk measures of grid rows [r0, r1) of the full-size JPEG (engine.js focusMap), ms; or {why}
//   region -> {rgb, width, height, rx0, ry0, W, H}: the RGB pixels of the region of the full-size JPEG (else the preview,
//             as af_viewer.full_bytes) around box for an n px window (swatch.js jpegRegion, at most 2 halfMax a side;
//             engine.js jpegRgb), for the Blur scale swatches; or {why}
//   noise  -> {model} (noise.js noiseModel: {psd, xs, sig, sn, c}, or null when it cannot be measured) or {why}: the
//             matched noise of the Blur scale, measured on the 512 px region of the full-size JPEG around box (null: the
//             image centre; blurscale.frame_noise), sn the frame's fa_sn, orientation its EXIF orientation; {why} for a
//             file with no full-size JPEG (HDR PQ: native measures its preview instead)
//   libview -> the Inspector's view of the frame (field/libview.py analyse, info, atlas_layout, render_atlas): row the
//             frame's stored row, dec 'raw' | 'jpeg', centre the image-centre square instead of the AF box ->
//             {info, layers (the served names), lay (the atlas layout, or null), atlas (its PNG) or pngs (one PNG per
//             layer when the crop is too large for one atlas), nums (the display-map numbers, libview.js mapNums), ms} or
//             {why}
//   heat   -> the library part of the heat of one algorithm row (field/libheat.py; rawframe.cpp mw_heat): rid 'afbox' |
//             'edgewidth' | 'rawnoise', box the single AF box, iso, a the Frame Noise chain's slope -> mw_heat's JSON
//             (heat.js shape) or {why}
//   tcrop  -> the Debug package's target crops (engine.js targetCrop): region [x0, y0, x1, y1] image px ->
//             {w, h, a16, g8} or {why}
//   dpreview -> {jpeg} or {why}: images/preview.jpg of the Debug package (debugpack.preview_jpeg): the full-size camera
//             JPEG with the overlay drawn (boxes [box, rgb, label], segments), turned upright by orientation, quality 0.95
import createModule from './crxweb.js';
import { makeEngine } from './engine.js';
import { readHead, prvw, fullJpegSpan, uprightTag, jpegSize } from './cr3.js';
import { frameRow, measuredBox } from '../app/rows.js';
import { read as precapRead } from '../app/precap.js';
import { jpegRegion } from '../app/swatch.js';
import { noiseModel, REGION } from '../app/noise.js';
import * as LV from '../app/libview.js';
import * as LL from '../app/lvlayers.js';

const ready = createModule().then(M => ({ M, E: makeEngine(M) }));
let seq = 0;

// file -> a path inside the module's file system for the duration of fn (WORKERFS reads the File lazily)
async function mounted(file, fn) {
  const { M, E } = await ready;
  const dir = '/f' + ++seq;
  M.FS.mkdir(dir);
  M.FS.mount(M.WORKERFS, { files: [file] }, dir);
  try {
    return fn(E, dir + '/' + file.name);
  } finally {
    M.FS.unmount(dir);
    M.FS.rmdir(dir);
  }
}

const reader = file => async (off, n) => new Uint8Array(await file.slice(off, off + n).arrayBuffer());

async function shrinkJpeg(bytes, width, quality) {
  const bmp = await createImageBitmap(new Blob([bytes], { type: 'image/jpeg' }), { resizeWidth: width, resizeQuality: 'medium', imageOrientation: 'none' });
  const c = new OffscreenCanvas(bmp.width, bmp.height);
  c.getContext('2d').drawImage(bmp, 0, 0);
  bmp.close();
  return new Uint8Array(await (await c.convertToBlob({ type: 'image/jpeg', quality })).arrayBuffer());
}

async function fullJpeg(file) {
  const read = reader(file), { head, moov } = await readHead(read);
  const s = fullJpegSpan(head, moov);
  if (s.why) return { why: s.why, head };
  const jpg = await read(s.offset, s.size);
  if (jpg.length !== s.size || jpg[0] !== 0xff || jpg[1] !== 0xd8) return { why: 'bad embedded JPEG', head };
  return { jpeg: uprightTag(jpg), head };
}

async function preview(file) {
  const { head } = await readHead(reader(file));
  const p = prvw(head);
  if (p) return p.slice();
  const f = await fullJpeg(file);
  if (f.jpeg) return shrinkJpeg(f.jpeg, 1620, 0.85);
  // no JPEG at all (an HDR PQ CR3 embeds HEVC images): the preview is made from the RAW (the native viewer decodes
  // the HEVC with ffmpeg, else shows a placeholder)
  const r = await mounted(file, (E, path) => E.render(path, { tone: 'exp', prune: true }));
  if (r.why) throw new Error(f.why + '; no RAW view either: ' + r.why);
  const bmp = await createImageBitmap(new ImageData(new Uint8ClampedArray(r.rgba.buffer), r.width, r.height), { resizeWidth: 1620, resizeQuality: 'medium' });
  const c = new OffscreenCanvas(bmp.width, bmp.height);
  c.getContext('2d').drawImage(bmp, 0, 0);
  bmp.close();
  return new Uint8Array(await (await c.convertToBlob({ type: 'image/jpeg', quality: 0.85 })).arrayBuffer());
}

const OPS = {
  meta: async m => {
    const r = await mounted(m.file, (E, p) => E.meta(p));
    const read = reader(m.file), { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
    if (s.why) return { ...r, img: null, imgWhy: s.why, pc: await precapRead(r.meta, head, read) };
    let n = 65536, wh = null;
    while (!wh && n <= Math.min(s.size, 1 << 22)) (wh = jpegSize(await read(s.offset, Math.min(n, s.size)))), (n *= 4);
    const out = { ...r, img: wh, imgWhy: wh ? '' : 'no JPEG frame header' };
    // pre-capture on / off and the press marker counter gap (field/precap.py read, as fastframe adds them to the row)
    out.pc = await precapRead(r.meta, head, read);
    if (m.frame && wh) {
      const { E } = await ready, e = r.meta || {}, { mode, mbox } = measuredBox(e, wh[0], wh[1]);
      const jpg = await read(s.offset, s.size);
      const c = jpg.length === s.size ? E.frameJpeg(jpg, prvw(head), { mode, mbox }) : { why: 'short read of the full-size JPEG' };
      if (c.why) out.colsWhy = c.why;
      else out.cols = c;
      // the RAW half (rawgate.add_to_row, run by native for a single-box frame only): rawgate._box reads the first box
      const fr = frameRow(m.file.name, e, wh[0], wh[1]);
      if (fr.af_mode === 'single') {
        const b = String(fr.af_boxes || '').split(';')[0].split(',').map(v => parseInt(v, 10));
        const rc = await mounted(m.file, (E2, p) => E2.frameRaw(p, { box: b.length === 4 && b.every(Number.isInteger) ? b : [0, 0, 0, 0], iso: fr.iso }));
        if (rc.why) out.rawWhy = rc.why;
        else out.raw = rc;
        // boxbackend.finish_box: a frame with no RAW Box measures its JPEG box now (the J5 fallback). Not a frame native reads
        // with rawpy ('not ported: ...', as the why or the row's raw_why): native has its RAW Box, so the browser leaves it unrated
        // rather than rate it otherwise
        const noBox = (rc.why ? true : rc.rb_rc !== 0) && !/not ported/.test(rc.why || rc.raw_why || '');
        if (noBox && mbox && !c.why && b.length === 4 && b.every(Number.isInteger)) {
          const j = E.jpegBox(jpg, mbox, b, Number(fr.iso));
          if (j.why) out.jboxWhy = j.why;
          else out.jbox = j;
        }
      }
    }
    return out;
  },
  render: async m => {
    const r = await mounted(m.file, (E, p) => E.render(p, m));
    if (r.why || m.encode !== 'jpeg') return r;
    const c = new OffscreenCanvas(r.width, r.height);
    c.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(r.rgba.buffer), r.width, r.height), 0, 0);
    return { jpeg: new Uint8Array(await (await c.convertToBlob({ type: 'image/jpeg', quality: 0.92 })).arrayBuffer()), width: r.width, height: r.height };
  },
  // the focus map's chunk measures of grid rows [m.r0, m.r1) of the full-size JPEG (engine.js focusMap)
  focusmap: async m => {
    const f = await fullJpeg(m.file); // no full-size JPEG (HDR PQ): the preview, as af_viewer.full_bytes
    if (!f.jpeg) f.jpeg = await preview(m.file);
    const { E } = await ready, t0 = performance.now();
    const r = E.focusMap(f.jpeg, m);
    return { ...r, ms: performance.now() - t0 };
  },
  region: async m => {
    const f = await fullJpeg(m.file), jpg = f.jpeg || (await preview(m.file));
    const [W, H] = jpegSize(jpg) || [0, 0];
    if (!W) return { why: 'no JPEG frame header' };
    const reg = jpegRegion(W, H, m.box, m.n, m.halfMax), { E } = await ready, r = E.jpegRgb(jpg, reg);
    return r.why ? { why: r.why } : { rgb: r.rgb, width: r.width, height: r.height, rx0: reg[0], ry0: reg[1], W, H };
  },
  noise: async m => {
    // no full-size JPEG (HDR PQ): the preview is not at 100 %, its grain is not the frame's: no model, clean swatches
    // (eagle, 2026-12-19)
    const f = await fullJpeg(m.file), jpg = f.jpeg;
    if (!jpg) return { why: 'no full-size JPEG (' + f.why + '): the noise is not matched' };
    const [W, H] = jpegSize(jpg) || [0, 0];
    if (!W) return { why: 'no JPEG frame header' };
    const box = m.box || [W / 2, H / 2, W / 2, H / 2], reg = jpegRegion(W, H, box, REGION, REGION / 2), { E } = await ready;
    const r = E.jpegRgb(jpg, reg);
    if (r.why) return { why: r.why };
    const rbox = [box[0] - reg[0], box[1] - reg[1], box[2] - reg[0], box[3] - reg[1]];
    return { model: noiseModel({ rgb: r.rgb, h: r.height, w: r.width }, rbox, m.sn, m.orientation, { localRange: E.localRange, gblur: E.gblur }) };
  },
  libview: async m => {
    const t0 = performance.now(), f = await fullJpeg(m.file);
    if (!f.jpeg) return { why: f.why }; // no full-size JPEG (HDR PQ: not a supported case, owner 2026-12-19)
    const [W, H] = jpegSize(f.jpeg) || [0, 0];
    if (!W) return { why: 'no JPEG frame header' };
    let p;
    try {
      p = LV.plan(m.row, W, H, !!m.centre);
    } catch (e) {
      if (e instanceof LV.Unavailable) return { why: e.message };
      throw e;
    }
    const e = await mounted(m.file, (E, path) => E.libview(path, f.jpeg, { raw: m.dec === 'raw', box: p.box, abox: p.abox, iso: m.row.iso }));
    if (e.why) return { why: e.why };
    const t1 = performance.now(), res = LV.result(e, p, { row: m.row, W, H, dec: m.dec, path: m.file.name });
    const info = LV.info(res, false), layers = LL.served(res), lay = LL.atlasLayout(res, layers, false), out = { info, layers, lay, nums: LV.mapNums(res) };
    if (lay) out.atlas = await LL.png(LL.atlasRgba(res, lay), lay.w, lay.h);
    else {
      out.pngs = {};
      for (const n of layers) { const L = LL.layerRgba(res, n); out.pngs[n] = await LL.png(L.rgba, L.w, L.h); }
    }
    out.ms = { measure: t1 - t0, layers: performance.now() - t1 };
    return out;
  },
  // the library part of a row's heat (field/libheat.py; heat.js shapes it): rid, box (the single AF box), iso, a
  heat: async m => mounted(m.file, (E, path) => E.heat(path, m.rid, { box: m.box, iso: m.iso, a: m.a })),
  // the Debug package's target crops (engine.js targetCrop)
  tcrop: async m => mounted(m.file, (E, path) => E.targetCrop(path, m.region)),
  // debugpack.preview_jpeg: the frame as the viewer shows it (the full-size camera JPEG, else the preview, as
  // af_viewer.full_bytes) with the overlay drawn as PIL draws it (a box: w nested 1 px outlines inward, w = max(3, width
  // / 1200), half that for an unlabelled one; a segment: a line w px wide), turned upright, JPEG quality 0.95
  dpreview: async m => {
    const f = await fullJpeg(m.file), jpg = f.jpeg || (await preview(m.file));
    const bmp = await createImageBitmap(new Blob([jpg], { type: 'image/jpeg' }), { imageOrientation: 'none' }); // as PIL: the stored pixels
    const W = bmp.width, H = bmp.height, t = String(m.orientation || '').toLowerCase();
    const turn = t.includes('90 cw') && !t.includes('270 cw') ? 90 : t.includes('270 cw') ? 270 : t.includes('180') ? 180 : 0;
    const c = new OffscreenCanvas(turn % 180 ? H : W, turn % 180 ? W : H), x = c.getContext('2d');
    if (turn === 90) x.setTransform(0, 1, -1, 0, H, 0);
    else if (turn === 270) x.setTransform(0, -1, 1, 0, 0, W);
    else if (turn === 180) x.setTransform(-1, 0, 0, -1, W, H);
    x.drawImage(bmp, 0, 0);
    bmp.close();
    const w = Math.max(3, Math.floor(W / 1200));
    for (const [b, rgb, label] of m.overlay.boxes || []) {
      x.fillStyle = `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;
      const k = label ? w : Math.max(1, w >> 1), x0 = Math.round(b[0]), y0 = Math.round(b[1]), x1 = Math.round(b[2]), y1 = Math.round(b[3]);
      for (let i = 0; i < k && x0 + i <= x1 - i && y0 + i <= y1 - i; i++) {
        const a0 = x0 + i, b0 = y0 + i, a1 = x1 - i, b1 = y1 - i;
        x.fillRect(a0, b0, a1 - a0 + 1, 1), x.fillRect(a0, b1, a1 - a0 + 1, 1), x.fillRect(a0, b0, 1, b1 - b0 + 1), x.fillRect(a1, b0, 1, b1 - b0 + 1);
      }
    }
    x.strokeStyle = 'rgb(60,255,90)';
    x.lineWidth = w;
    for (const s of m.overlay.segments || []) { x.beginPath(); x.moveTo(s[0], s[1]); x.lineTo(s[2], s[3]); x.stroke(); }
    return { jpeg: new Uint8Array(await (await c.convertToBlob({ type: 'image/jpeg', quality: 0.95 })).arrayBuffer()) };
  },
  prvw: async m => ({ jpeg: await preview(m.file) }),
  thumb: async m => {
    const p = await preview(m.file);
    const bmp = await createImageBitmap(new Blob([p], { type: 'image/jpeg' }));
    const w = Math.round(bmp.width / 4);
    bmp.close();
    return { jpeg: await shrinkJpeg(p, w, 0.8) };
  },
  full: async m => {
    const f = await fullJpeg(m.file);
    return f.jpeg ? { jpeg: f.jpeg } : { why: f.why };
  },
};

self.onmessage = async ev => {
  const m = ev.data;
  try {
    const r = await OPS[m.op](m);
    const bufs = [];
    for (const k of ['rgba', 'jpeg', 'rgb']) if (r && r[k]) (r[k] = r[k].buffer), bufs.push(r[k]);
    const { M } = await ready;
    self.postMessage({ id: m.id, ok: true, ...r, heap: M.HEAPU8.length }, bufs); // heap: the module's memory, for Settings
  } catch (e) {
    self.postMessage({ id: m.id, ok: false, error: String((e && e.message) || e) });
  }
};
