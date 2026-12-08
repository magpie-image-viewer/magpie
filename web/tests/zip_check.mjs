// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/zip_check.mjs - the .zip of Copy picks (app/copypicks.js zipBlob) in Node: CR3 files zipped as the browser
// does (stored, plain and with ZIP64 records forced), checked and extracted by the system's unzip (else Python's
// zipfile) into TMPDIR and compared byte for byte with the source files (only read).
//   node web/tests/zip_check.mjs TMPDIR FILE.CR3 ...
import { openAsBlob, statSync, readFileSync, writeFileSync, mkdirSync, rmSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { basename, join } from 'node:path';
import { zipBlob, pickScript, xmpOf } from '../app/copypicks.js';

const [tmp, ...files] = process.argv.slice(2);
let bad = 0;
const ok = (c, what) => { console.log((c ? 'ok   ' : 'FAIL ') + what); if (!c) bad++; };
const has = c => { try { execFileSync('sh', ['-c', 'command -v ' + c], { stdio: 'ignore' }); return true; } catch { return false; } };
const ents = await Promise.all(files.map(async f => ({ name: basename(f), blob: await openAsBlob(f), mtime: statSync(f).mtimeMs })));
for (const force64 of [false, true]) {
  const dir = join(tmp, 'zip' + (force64 ? '64' : '')), zf = dir + '.zip';
  rmSync(dir, { recursive: true, force: true }); mkdirSync(dir, { recursive: true });
  const blob = await zipBlob(ents, { force64 });
  writeFileSync(zf, Buffer.from(await blob.arrayBuffer()));
  const want = ents.reduce((s, e) => s + e.blob.size, 0);
  ok(blob.size > want && blob.size < want + 300 * ents.length + 200, `zip${force64 ? ' (ZIP64)' : ''}: ${blob.size} bytes for ${want} bytes of files`);
  if (has('unzip')) { execFileSync('unzip', ['-tq', zf]); execFileSync('unzip', ['-q', zf, '-d', dir]); }
  else execFileSync('python3', ['-m', 'zipfile', '-e', zf, dir]);
  ok(files.every(f => readFileSync(f).equals(readFileSync(join(dir, basename(f))))), (has('unzip') ? 'unzip -t passes, ' : 'python zipfile reads it, ') + 'every file extracted byte-identical');
  rmSync(dir, { recursive: true, force: true }); rmSync(zf, { force: true });
}
const sh = pickScript(["a b.CR3", "it's.CR3"], false, '/x');
ok(sh.includes("'a b.CR3'") && sh.includes("'it'\\''s.CR3'"), 'copy script quotes names for sh');
ok(pickScript(['A.CR3'], true, '/x').includes('if not exist "%~2\\A.CR3" copy "%~1\\A.CR3" "%~2\\" >nul'), 'copy script for Windows');
ok(xmpOf(2).includes('xmp:Rating="2"'), 'XMP sidecar with the rating');
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
