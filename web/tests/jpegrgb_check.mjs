// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/jpegrgb_check.mjs - the browser engine's RGB decode of JPEG regions (engine.js jpegRgb, libjpeg-turbo built
// for wasm) against the native decode (web/tests/ref_jpegrgb.py): every region's pixels must be identical (SHA-1).
//   node web/tests/jpegrgb_check.mjs OUT/web/engine REF.json
import { readFileSync, openSync, readSync, closeSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const [engDir, refPath] = process.argv.slice(2);
const ref = JSON.parse(readFileSync(refPath, 'utf8'));
const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const { readHead, fullJpegSpan, prvw, uprightTag } = await import(pathToFileURL(resolve(engDir, 'cr3.js')));
const E = makeEngine(await createModule());
const readerOf = p => async (off, n) => { const b = Buffer.alloc(n), fd = openSync(p, 'r'); try { return new Uint8Array(b.buffer, 0, readSync(fd, b, 0, n, off)); } finally { closeSync(fd); } };
const jpgs = new Map();
async function full(name) { // as worker.js fullJpeg (else the preview)
  if (!jpgs.has(name)) {
    const read = readerOf(join(ref.dir, name)), { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
    jpgs.clear();
    jpgs.set(name, s.why ? prvw(head).slice() : uprightTag(await read(s.offset, s.size)));
  }
  return jpgs.get(name);
}
let n = 0, bad = 0, skipped = 0;
const subs = {};
for (const r of ref.rows) {
  if (!r.sha1) { skipped++; continue; }
  const jpg = await full(r.file), x = E.jpegRgb(jpg, r.region);
  n++;
  subs[r.ss] = (subs[r.ss] || 0) + 1;
  const h = x.rgb ? createHash('sha1').update(x.rgb).digest('hex') : 'why: ' + x.why;
  if (h !== r.sha1) { bad++; if (bad <= 10) console.log('DIFF', r.file, r.region.join(','), h); }
}
console.log(`${n} regions (subsampling ${JSON.stringify(subs)}), ${bad} differ, ${skipped} frames without a JPEG`);
process.exit(bad || !n ? 1 : 0);
