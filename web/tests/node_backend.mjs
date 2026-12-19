// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/node_backend.mjs - the browser backend (web/app/backend.js) in Node, for the checks that call its routes
// (api_check.mjs, focusmap_check.mjs). The folder sources and the engine are Node stand-ins: the folder is read from
// disk, the engine is the WebAssembly module of OUT/web/engine on NODEFS, run on this thread (no workers); the JPEG
// routes serve the camera previews unscaled (Node has no image encoder).
import { readdirSync, statSync, openSync, readSync, closeSync, openAsBlob, realpathSync } from 'node:fs';
import { resolve, basename } from 'node:path';
import { pathToFileURL } from 'node:url';
import { Backend } from '../app/backend.js';
import { Sources } from '../app/sources.js';
import { MemoryStore } from '../app/store.js';
import { readHead, prvw, fullJpegSpan, jpegSize, uprightTag } from '../engine/cr3.js';
import { frameRow, measuredBox } from '../app/rows.js';
import { makeScorer } from '../app/score.js';
import { read as precapRead } from '../app/precap.js';
import { jpegRegion } from '../app/swatch.js';
import { noiseModel, REGION } from '../app/noise.js';
import * as LV from '../app/libview.js';
import * as LL from '../app/lvlayers.js';

// a folder on disk as a source (File objects backed by the files)
export class DiskSource {
  constructor(root) { this.root = root; this.name = basename(root); }
  join(rel) { return [this.path, ...rel].join('/'); }
  async entries(rel) { return readdirSync(resolve(this.root, ...rel), { withFileTypes: true }).map(e => ({ name: e.name, kind: e.isDirectory() ? 'dir' : 'file' })); }
  async file(rel) {
    const p = resolve(this.root, ...rel), st = statSync(p);
    const f = new File([await openAsBlob(p)], rel[rel.length - 1], { lastModified: st.mtimeMs });
    f.diskPath = p;
    return f;
  }
}

// engDir: OUT/web/engine; dir: the folder; size: the engine pool size the backend sees (the bands of a focus map)
export async function nodeBackend(engDir, dir, { size = 2 } = {}) {
  const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
  const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
  const M = await createModule(), E = makeEngine(M);
  // the whole disk under /host, files by their real path: NODEFS does not follow a symbolic link that leaves its root
  M.FS.mkdir('/host');
  M.FS.mount(M.NODEFS, { root: '/' }, '/host');

  const readerOf = p => async (off, n) => { const b = Buffer.alloc(n), fd = openSync(p, 'r'); try { return new Uint8Array(b.buffer, 0, readSync(fd, b, 0, n, off)); } finally { closeSync(fd); } };
  const engine = {
    size,
    max: 8,
    resize(n) { this.size = Math.max(1, Math.min(this.max, Math.round(n))); return this.size; }, // as pool.js
    async run(op, f, opts = {}) {
      const read = readerOf(f.diskPath), nfs = '/host' + realpathSync(f.diskPath);
      if (op === 'meta') {
        const r = E.meta(nfs), { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
        const out = { ...r, img: s.why ? null : jpegSize(await read(s.offset, Math.min(s.size, 1 << 22))), imgWhy: s.why || '', pc: await precapRead(r.meta, head, read) };
        if (opts.frame && out.img) { // as worker.js: the JPEG half of the first-pass row
          const e = r.meta || {}, { mode, mbox } = measuredBox(e, out.img[0], out.img[1]);
          const jpg = await read(s.offset, s.size), c = E.frameJpeg(jpg, prvw(head), { mode, mbox });
          if (c.why) out.colsWhy = c.why;
          else out.cols = c;
          const fr = frameRow(f.name, e, out.img[0], out.img[1]); // and the RAW half of a single-box frame
          if (fr.af_mode === 'single') {
            const x = E.frameRaw(nfs, { box: String(fr.af_boxes).split(';')[0].split(',').map(v => parseInt(v, 10)), iso: fr.iso });
            if (x.why) out.rawWhy = x.why;
            else out.raw = x;
            // as worker.js: the JPEG box of a frame with no RAW Box (J5); MAGPIE_TEST_NORAW=1 (tests only) drops every RAW
            // reading first, as a failed RAW step, so the J5 path runs on any folder
            if (process.env.MAGPIE_TEST_NORAW === '1') out.rawWhy = 'test: the RAW step left out' + (out.rawWhy || out.raw?.raw_why ? ' (' + (out.rawWhy || out.raw.raw_why) + ')' : ''), delete out.raw;
            const b = String(fr.af_boxes).split(';')[0].split(',').map(v => parseInt(v, 10));
            const noBox = (out.rawWhy ? true : out.raw.rb_rc !== 0) && !/not ported/.test(out.rawWhy || out.raw.raw_why || '');
            if (noBox && mbox && !c.why && b.length === 4 && b.every(Number.isInteger)) {
              const j = E.jpegBox(jpg, mbox, b, Number(fr.iso));
              if (j.why) out.jboxWhy = j.why;
              else out.jbox = j;
            }
          }
        }
        return out;
      }
      if (op === 'thumb' || op === 'prvw') { const { head } = await readHead(read); return { jpeg: prvw(head).slice() }; }
      if (op === 'full') { const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov); return s.why ? { why: s.why } : { jpeg: uprightTag(await read(s.offset, s.size)) }; }
      if (op === 'focusmap') { // as worker.js: the full-size JPEG, else the preview
        const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
        const jpg = s.why ? prvw(head).slice() : uprightTag(await read(s.offset, s.size)), t0 = performance.now();
        return { ...E.focusMap(jpg, opts), ms: performance.now() - t0 };
      }
      if (op === 'region') { // as worker.js: the full-size JPEG (else the preview), the region's RGB pixels
        const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
        const jpg = s.why ? prvw(head).slice() : uprightTag(await read(s.offset, s.size)), [W, H] = jpegSize(jpg) || [0, 0];
        if (!W) return { why: 'no JPEG frame header' };
        const reg = jpegRegion(W, H, opts.box, opts.n, opts.halfMax), r = E.jpegRgb(jpg, reg);
        return r.why ? { why: r.why } : { rgb: r.rgb, width: r.width, height: r.height, rx0: reg[0], ry0: reg[1], W, H };
      }
      if (op === 'noise') { // as worker.js: the noise model of the 512 px region around the box (null: the centre)
        const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
        if (s.why) return { why: 'no full-size JPEG (' + s.why + '): the noise is not matched' }; // as worker.js
        const jpg = uprightTag(await read(s.offset, s.size)), [W, H] = jpegSize(jpg) || [0, 0];
        if (!W) return { why: 'no JPEG frame header' };
        const box = opts.box || [W / 2, H / 2, W / 2, H / 2], reg = jpegRegion(W, H, box, REGION, REGION / 2), r = E.jpegRgb(jpg, reg);
        if (r.why) return { why: r.why };
        const rbox = [box[0] - reg[0], box[1] - reg[1], box[2] - reg[0], box[3] - reg[1]];
        return { model: noiseModel({ rgb: r.rgb, h: r.height, w: r.width }, rbox, opts.sn, opts.orientation, { localRange: E.localRange, gblur: E.gblur }) };
      }
      if (op === 'libview') { // as worker.js: the Inspector's view, its atlas PNG (CompressionStream: Node has it)
        const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
        if (s.why) return { why: s.why };
        const jpg = uprightTag(await read(s.offset, s.size)), [W, H] = jpegSize(jpg) || [0, 0];
        let p;
        try { p = LV.plan(opts.row, W, H, !!opts.centre); } catch (e) { if (e instanceof LV.Unavailable) return { why: e.message }; throw e; }
        const t0 = performance.now(), e = E.libview(nfs, jpg, { raw: opts.dec === 'raw', box: p.box, abox: p.abox, iso: opts.row.iso });
        if (e.why) return { why: e.why };
        const t1 = performance.now(), res = LV.result(e, p, { row: opts.row, W, H, dec: opts.dec, path: f.name });
        const layers = LL.served(res), lay = LL.atlasLayout(res, layers, false), out = { info: LV.info(res, false), layers, lay, nums: LV.mapNums(res) };
        if (lay) out.atlas = await LL.png(LL.atlasRgba(res, lay), lay.w, lay.h);
        else { out.pngs = {}; for (const n of layers) { const L = LL.layerRgba(res, n); out.pngs[n] = await LL.png(L.rgba, L.w, L.h); } }
        out.ms = { measure: t1 - t0, layers: performance.now() - t1 };
        return out;
      }
      if (op === 'heat') return E.heat(nfs, opts.rid, opts); // as worker.js
      if (op === 'tcrop') return E.targetCrop(nfs, opts.region);
      if (op === 'dpreview') return { why: 'no JPEG encoder in Node' };
      if (op === 'render') { const r = E.render(nfs, opts); return r.why || !opts.encode ? r : { why: 'no JPEG encoder in Node' }; }
      throw new Error('op ' + op);
    },
  };

  const sources = new Sources(), src = sources.add(new DiskSource(resolve(dir)));
  // the Fusion Score module built beside the engine (OUT/web/app/scorewasm.js)
  const scorer = makeScorer(await (await import(pathToFileURL(resolve(engDir, '../app/scorewasm.js')))).default());
  const be = new Backend({ sources, engine, store: new MemoryStore(), scorer });
  const call = async (url, body) => { const r = await be.handle({ method: body ? 'POST' : 'GET', url, body: body && JSON.stringify(body) }); return { ...r, j: /json/.test(r.headers['Content-Type']) ? JSON.parse(r.body) : null }; };
  return { M, E, engine, sources, src, be, call };
}
