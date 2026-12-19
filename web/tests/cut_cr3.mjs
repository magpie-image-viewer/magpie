// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/cut_cr3.mjs - test files for the J5 fallback: a copy of each CR3, cut 256 KiB after the end of its full-size JPEG
// (the RAW tracks follow it in mdat), written to OUTDIR as <name>_cut.CR3. crxfast and rawpy both fail on such a file, so
// native reads no RAW and scores the frame with J5 from its JPEG box. The sources are only read; OUTDIR is a scratch folder.
//   node web/tests/cut_cr3.mjs OUTDIR FILE.CR3...
import { openSync, readSync, writeFileSync, fstatSync } from 'node:fs';
import { basename, join } from 'node:path';
import { readHead, fullJpegSpan } from '../engine/cr3.js';

const [out, ...files] = process.argv.slice(2);
for (const f of files) {
  const fd = openSync(f, 'r'), size = fstatSync(fd).size;
  const read = async (off, n) => { const b = Buffer.alloc(n); const g = readSync(fd, b, 0, n, off); return new Uint8Array(b.buffer, b.byteOffset, g); };
  const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
  if (s.why) { console.log(basename(f), 'no JPEG', s.why); continue; }
  const cut = Math.min(size - 1, s.offset + s.size + 262144);
  writeFileSync(join(out, basename(f).replace(/\.cr3$/i, '_cut.CR3')), await read(0, cut));
  console.log(basename(f), 'size', size, 'jpeg', s.offset, s.size, 'cut at', cut);
}
