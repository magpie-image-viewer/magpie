// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/frame_check.mjs - the JPEG half of the browser's first pass (web/engine/frame.cpp through engine.js
// frameJpeg) against the native rows of web/tests/ref_frame.py, in Node: every column fastframe.analyse writes from
// the full-size JPEG and the PRVW preview must be identical (the same doubles; NaN is null on both sides). Prints one
// line per file and a summary; exit 1 on a mismatch.
// usage: node web/tests/frame_check.mjs OUT/web/engine REF.jsonl [CR3_FOLDER]
// (the folder only for rows without a path). --shift: the negative control, each file against the next file's row
// (must fail every file)
import { openSync, readSync, closeSync } from 'node:fs';
import { readFileSync } from 'node:fs';
import { resolve, join, dirname, basename } from 'node:path';
import { pathToFileURL } from 'node:url';
import { readHead, prvw, fullJpegSpan, jpegSize } from '../engine/cr3.js';
import { measuredBox } from '../app/rows.js';
import { KEYS, diffCols } from './frame_keys.mjs';

const args = process.argv.slice(2), shift = args.includes('--shift');
const [engDir, refPath, folder] = args.filter(a => a !== '--shift');
const { default: createModule } = await import(pathToFileURL(resolve(engDir, 'crxweb.js')));
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const M = await createModule();
const E = makeEngine(M);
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
let bad = 0, cols = 0, ms = 0;
for (let i = 0; i < rows.length; i++) {
  const r = rows[shift ? (i + 1) % rows.length : i], file = rows[i].path || resolve(folder, rows[i].file);
  if (r.error) {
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
    const w = E.frameJpeg(jpg, prvw(head), { mode, mbox, exp_s: (m.meta || {}).ExposureTime });
    const mboxSame = !('ref_mbox_f' in r) || JSON.stringify(r.ref_mbox_f) === JSON.stringify(mbox);
    const t = performance.now() - t0;
    ms += t;
    if (w.why) throw new Error(w.why);
    const diff = diffCols(r, w);
    if (!mboxSame) diff.push('measured box doubles native ' + JSON.stringify(r.ref_mbox_f) + ' web ' + JSON.stringify(mbox));
    cols += KEYS.filter(k => k in r || k in w).length;
    if (diff.length) bad++;
    console.log(`${basename(file)} ${r.af_mode} ${diff.length ? 'FAIL\n  ' + diff.join('\n  ') : 'same'} (${t.toFixed(0)} ms)`);
  } catch (e) {
    bad++;
    console.log(`${basename(file)} ERROR ${e.message}`);
  } finally {
    closeSync(fd);
  }
}
console.log(`${rows.length - bad}/${rows.length} files identical, ${cols} columns compared, ${(ms / rows.length).toFixed(0)} ms a frame`);
process.exit(bad ? 1 : 0);
