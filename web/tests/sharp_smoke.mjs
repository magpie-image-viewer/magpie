// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/sharp_smoke.mjs - sharplib inside the browser's engine module (web/build.sh), in Node: the module loads,
// reports sharp_abi_version 4 and the struct sizes. Parity with native on real frames is the per-frame check of the
// next step (notes/2026-12-07-browser-port-spike.md section 13, step 2); the spike measured the kernels on the same
// sharplib source (section 3.1: Box Edges and features bit-identical to native scalar on 30 of 30 frames).
//   node web/tests/sharp_smoke.mjs OUT/web/engine
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
const dir = resolve(process.argv[2]);
const M = await (await import(pathToFileURL(resolve(dir, 'crxweb.js')).href)).default();
let bad = 0;
const ok = (c, w) => { console.log((c ? 'ok   ' : 'FAIL ') + w); if (!c) bad++; };
ok(M._sharp_abi_version() === 4, 'sharp_abi_version ' + M._sharp_abi_version());
const sizes = [...Array(60)].map((_, i) => M._sharp_struct_size(i)).filter(s => s > 0);
ok(sizes.length > 20, 'struct sizes known for ' + sizes.length + ' struct ids');
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
