// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/browser_engine_check.mjs - the engine worker (web/engine/worker.js) in headless Chrome against the
// native reference (web/tests/ref_engine.py): metadata, RAW view pixels and the embedded JPEGs of each file.
//   node web/tests/browser_engine_check.mjs OUT REF.jsonl TMPDIR [PORT]
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const [out, refPath, tmp, port = '8103'] = process.argv.slice(2);
const here = dirname(fileURLToPath(import.meta.url));
const refs = readFileSync(refPath, 'utf8').trim().split('\n').slice(1).map(l => JSON.parse(l.replace(/\bNaN\b/g, 'null')));
const srv = spawn(process.execPath, [resolve(here, 'serve.mjs'), port, '/engine/', resolve(out, 'web/engine'), '/app/', resolve(out, 'web/app'), '/tests/', here], { stdio: 'ignore' });
await new Promise(r => setTimeout(r, 500));
const C = await launch({ port: 9283, tmp });
let bad = 0;
try {
  await C.send('Page.enable');
  await C.send('Runtime.enable');
  C.on(m => { if (m.method === 'Runtime.exceptionThrown') console.log('page exception:', m.params.exceptionDetails.exception?.description); });
  await C.send('Page.navigate', { url: `http://127.0.0.1:${port}/tests/engine_page.html` });
  for (let i = 0; i < 100 && !(await C.evaluate('window.ready === true').catch(() => false)); i++) await new Promise(r => setTimeout(r, 100));
  const { root } = await C.send('DOM.getDocument');
  const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#f' });
  await C.send('DOM.setFileInputFiles', { nodeId, files: refs.map(r => r.file) });
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  let rtimes = [];
  for (let i = 0; i < refs.length; i++) {
    const r = refs[i], o = await C.evaluate(`runOne(${i})`);
    const fails = [];
    if (!same(o.meta, r.meta)) fails.push('meta');
    if (r.rgb_sha) { if (o.rgb_sha !== r.rgb_sha) fails.push('render ' + (o.render_why || 'pixels')); else rtimes.push(o.render_ms); }
    else if (!(r.backend === 'rawpy' && o.render_why)) fails.push('render: native ' + (r.why || 'none') + ', web ' + (o.render_why || 'rendered'));
    if (o.prvw_sha !== r.prvw_sha) fails.push('prvw bytes');
    if ((o.full_sha || null) !== (r.full_sha || null)) fails.push('full JPEG bytes');
    for (const k of ['thumb', 'prvw', 'full']) if (o[k + '_why'] && !(k === 'full' && r.full_why)) fails.push(k + ': ' + o[k + '_why']);
    bad += fails.length ? 1 : 0;
    console.log(`${o.name} ${fails.length ? 'FAIL ' + fails.join('; ') : 'ok'} meta ${o.meta_ms.toFixed(0)} ms, render ${o.render_ms.toFixed(0)} ms${o.w ? ' ' + o.w + 'x' + o.h : ' (' + o.render_why + ')'}, thumb ${o.thumb_wh} ${o.thumb_ms.toFixed(0)} ms, prvw ${o.prvw_wh} ${o.prvw_ms.toFixed(0)} ms, full ${o.full_wh} ${o.full_ms.toFixed(0)} ms`);
  }
  rtimes.sort((a, b) => a - b);
  console.log(`${refs.length} files, ${bad} with a mismatch; RAW view render median ${rtimes[rtimes.length >> 1]?.toFixed(0)} ms over ${rtimes.length} frames`);
} finally {
  C.close();
  srv.kill('SIGINT');
}
process.exit(bad ? 1 : 0);
