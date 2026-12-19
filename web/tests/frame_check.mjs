// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/frame_check.mjs - the JPEG half of the browser's first pass (web/engine/frame.cpp through engine.js
// frameJpeg) against the native rows of web/tests/ref_frame.py, in Node: every column fastframe.analyse writes from
// the full-size JPEG and the PRVW preview must be identical (the same doubles; NaN is null on both sides); with a build
// that has frameRaw, the RAW half too (step 2b, web/engine/rawframe.cpp; RAW_KEYS). A frame native read with rawpy
// (crxfast cannot decode it) is a known difference when the browser says "not ported". Prints one line per file and a
// summary; exit 1 on a mismatch.
// usage: node web/tests/frame_check.mjs OUT/web/engine REF.jsonl [CR3_FOLDER]
// (the folder only for rows without a path). --shift: the negative control, each file against the next file's row
// (must fail every file)
import { openSync, readSync, closeSync } from 'node:fs';
import { readFileSync } from 'node:fs';
import { resolve, join, dirname, basename } from 'node:path';
import { pathToFileURL } from 'node:url';
import { readHead, prvw, fullJpegSpan, jpegSize } from '../engine/cr3.js';
import { frameRow, measuredBox } from '../app/rows.js';
import { KEYS, RAW_KEYS, JBOX_KEYS, diffCols } from './frame_keys.mjs';

const args = process.argv.slice(2), shift = args.includes('--shift');
const di = args.indexOf('--dump'), dump = di >= 0 ? args.splice(di, 2)[1] : null; // --dump FILE: the browser's RAW columns, one JSON line a file
// --tol R: the relative tolerance of the LIBM_KEYS (default 1e-11, for a reference made with SHARP_ISA=scalar; native's
// AVX-512 FFT differs from its scalar one by up to about 1e-4 relative on a RAW Detail value near 0)
const ti = args.indexOf('--tol'), tol = ti >= 0 ? Number(args.splice(ti, 2)[1]) : 1e-11;
// --isa-tol R: for an engine built with SIMD128 kernels (web/build.sh, SHARP_WASM_SIMD on), the RAW Box reductions
// (ISA_KEYS) within R relative of the scalar reference; 0 (default): exact, for SHARP_WASM_SIMD=OFF builds
const ii = args.indexOf('--isa-tol'), isaTol = ii >= 0 ? Number(args.splice(ii, 2)[1]) : 0;
// --debug: the RAW columns also carry the engine's stage hashes and timings (dbg_*, mw_frame_debug), for --dump
const debug = args.includes('--debug');
// --jbox: REF from web/tests/ref_frame.py --noraw (native's first pass with the RAW step left out, so every single-box frame
// measures its JPEG box: boxbackend.finish_box's else branch); the browser's JPEG box (engine.js jpegBox, the J5 fallback)
// of every single-box frame against it instead of the RAW half. A box the library refuses: native's error row (a KeyError)
const jbox = args.includes('--jbox');
const [engDir, refPath, folder] = args.filter(a => a !== '--shift' && a !== '--debug' && a !== '--jbox');
const dumped = [];
const { default: createModule } = await import(pathToFileURL(resolve(engDir, 'crxweb.js')));
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const M = await createModule();
const E = makeEngine(M);
if (debug) M.cwrap('mw_frame_debug', null, ['number'])(1);
const mounts = new Map();
const pathOf = f => {
  const d = dirname(f);
  if (!mounts.has(d)) {
    const m = '/m' + mounts.size;
    M.FS.mkdir(m);
    M.FS.mount(M.NODEFS, { root: d }, m);
    mounts.set(d, m);
  }
  return mounts.get(d) + '/' + basename(f);
};

const rows = readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l));
let bad = 0, cols = 0, ms = 0, rawMs = 0, rawN = 0, known = 0;
for (let i = 0; i < rows.length; i++) {
  const r = rows[shift ? (i + 1) % rows.length : i], file = rows[i].path || resolve(folder, rows[i].file);
  if (r.error && !(jbox && /KeyError/.test(r.error))) {
    bad++;
    console.log(`${basename(file)} ERROR native: ${r.error.slice(0, 80)}`);
    continue;
  }
  const fd = openSync(file, 'r');
  const read = async (off, n) => {
    const b = Buffer.alloc(n);
    const got = readSync(fd, b, 0, n, off);
    return new Uint8Array(b.buffer, b.byteOffset, got);
  };
  try {
    const m = E.meta(pathOf(file));
    const { head, moov } = await readHead(read);
    const s = fullJpegSpan(head, moov);
    const jpg = await read(s.offset, s.size);
    const [W, H] = jpegSize(jpg);
    const { mode, mbox } = measuredBox(m.meta || {}, W, H);
    const t0 = performance.now();
    const w = E.frameJpeg(jpg, prvw(head), { mode, mbox });
    const mboxSame = !('ref_mbox_f' in r) || JSON.stringify(r.ref_mbox_f) === JSON.stringify(mbox);
    const t = performance.now() - t0;
    ms += t;
    if (w.why) throw new Error(w.why);
    const diff = r.error ? [] : diffCols(r, w);
    if (!mboxSame) diff.push('measured box doubles native ' + JSON.stringify(r.ref_mbox_f) + ' web ' + JSON.stringify(mbox));
    cols += KEYS.filter(k => k in r || k in w).length;
    let note = '';
    if (jbox) { // the JPEG box of every single-box frame (native measured it: no RAW step)
      const fr = frameRow(basename(file), m.meta || {}, W, H);
      if (fr.af_mode === 'single') {
        const b = String(fr.af_boxes || '').split(';')[0].split(',').map(v => parseInt(v, 10));
        const x = E.jpegBox(jpg, mbox, b, Number(fr.iso));
        if (r.error) { // native's KeyError on a refused box: the browser says 'small'
          if (x.why !== 'small') diff.push('native error ' + r.error.slice(0, 60) + ', web ' + (x.why || 'measured'));
          else known++, note = ' (refused box: native KeyError, web an error row)';
        } else if (x.why) diff.push('jpegBox: ' + x.why);
        else {
          diff.push(...diffCols(r, x, JBOX_KEYS, tol, isaTol));
          cols += JBOX_KEYS.filter(k => k in r || k in x).length;
        }
        rawN++;
      } else if ('lib_skip' in r && r.lib_skip === 0) diff.push('native has a JPEG box for a ' + fr.af_mode + ' frame');
    } else if (E.frameRaw) { // the RAW half, for a single-box frame as native (boxbackend.analyse)
      const fr = frameRow(basename(file), m.meta || {}, W, H);
      if (fr.af_mode === 'single') {
        const b = String(fr.af_boxes || '').split(';')[0].split(',').map(v => parseInt(v, 10));
        const t1 = performance.now();
        const x = E.frameRaw(pathOf(file), { box: b, iso: fr.iso });
        rawMs += performance.now() - t1, rawN++;
        dumped.push(JSON.stringify({ path: file, ...x }));
        if (x.why) diff.push('frameRaw: ' + x.why);
        else if (r.raw_dec === 'rawpy' && String(x.raw_why).includes('not ported')) known++, note = ' (RAW: known difference, native used rawpy)';
        else {
          diff.push(...diffCols(r, x, RAW_KEYS, tol, isaTol));
          cols += RAW_KEYS.filter(k => k in r || k in x).length;
        }
      } else if ('raw_gate' in r && r.raw_gate != null) diff.push('native has RAW columns for a ' + fr.af_mode + ' frame');
    }
    if (diff.length) bad++;
    console.log(`${basename(file)} ${r.af_mode} ${diff.length ? 'FAIL\n  ' + diff.join('\n  ') : 'same'}${note} (${t.toFixed(0)} ms)`);
  } catch (e) {
    bad++;
    console.log(`${basename(file)} ERROR ${e.message}`);
  } finally {
    closeSync(fd);
  }
}
console.log(`${rows.length - bad}/${rows.length} files identical, ${cols} columns compared, ${(ms / rows.length).toFixed(0)} ms a frame` +
  (rawN ? `; RAW half ${rawN} frames, ${(rawMs / rawN).toFixed(0)} ms a frame, ${known} known differences (rawpy)` : ''));
if (dump) (await import('node:fs')).writeFileSync(dump, dumped.join('\n') + '\n');
process.exit(bad ? 1 : 0);
