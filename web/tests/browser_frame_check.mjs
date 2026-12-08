// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/browser_frame_check.mjs - the JPEG half of the first pass through the engine worker in headless Chrome
// (the meta op with frame: true, as web/app/backend.js asks for it) against the native rows of web/tests/ref_frame.py
// (with their paths): every step 2a column identical. One line per file and a summary; exit 1 on a mismatch.
//   node web/tests/browser_frame_check.mjs OUT REF.jsonl TMPDIR [PORT [DEVTOOLS_PORT]]
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';
import { diffCols, RAW_KEYS } from './frame_keys.mjs';

// ISA_TOL (environment): the RAW Box reductions within this relative tolerance for a SIMD128 engine (frame_check.mjs --isa-tol)
const isaTol = Number(process.env.ISA_TOL || 0);
const [out, refPath, tmp, port = '8107', dport = '9286'] = process.argv.slice(2);
const here = dirname(fileURLToPath(import.meta.url));
const refs = readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l)).filter(r => r.path);
const srv = spawn(process.execPath, [resolve(here, 'serve.mjs'), port, '/engine/', resolve(out, 'web/engine'), '/app/', resolve(out, 'web/app'), '/tests/', here], { stdio: 'ignore' });
await new Promise(r => setTimeout(r, 500));
const C = await launch({ port: +dport, tmp });
let bad = 0, ms = [];
try {
  await C.send('Page.enable');
  await C.send('Runtime.enable');
  C.on(m => { if (m.method === 'Runtime.exceptionThrown') console.log('page exception:', m.params.exceptionDetails.exception?.description); });
  await C.send('Page.navigate', { url: `http://127.0.0.1:${port}/tests/engine_page.html` });
  for (let i = 0; i < 100 && !(await C.evaluate('window.ready === true').catch(() => false)); i++) await new Promise(r => setTimeout(r, 100));
  const { root } = await C.send('DOM.getDocument');
  const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#f' });
  await C.send('DOM.setFileInputFiles', { nodeId, files: refs.map(r => r.path) });
  for (let i = 0; i < refs.length; i++) {
    const r = refs[i], o = await C.evaluate(`frameOne(${i})`);
    const d = r.error ? ['native error: ' + r.error.slice(0, 60)] : o.cols ? diffCols(r, o.cols) : ['no columns: ' + o.why];
    // the RAW half of a single-box frame (step 2b; FFT and libm readings within 1e-11 relative of a SHARP_ISA=scalar
    // reference); a frame native read with rawpy is a known difference
    if (!r.error && o.raw && !(r.raw_dec === 'rawpy' && String(o.raw.raw_why).includes('not ported'))) d.push(...diffCols(r, o.raw, RAW_KEYS, 1e-11, isaTol));
    if (!r.error && r.raw_gate != null && !o.raw) d.push('no RAW columns: ' + (o.rawWhy || 'none'));
    bad += d.length ? 1 : 0;
    ms.push(o.ms);
    console.log(`${o.name} ${d.length ? 'FAIL\n  ' + d.join('\n  ') : 'same'} (${o.ms.toFixed(0)} ms)`);
  }
  ms.sort((a, b) => a - b);
  console.log(`${refs.length - bad}/${refs.length} files identical in Chrome; meta + first-pass columns median ${ms[ms.length >> 1]?.toFixed(0)} ms a file (one worker)`);
} finally {
  C.close();
  srv.kill('SIGINT');
}
process.exit(bad ? 1 : 0);
