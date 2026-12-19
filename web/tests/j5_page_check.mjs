// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/j5_page_check.mjs - the J5 fallback through the real engine worker in headless Chrome: the files are added to
// the page as page_check.mjs does, and the folder reply's model, level, p and why per frame are written to OUT.json, for a
// compare against the native viewer's /api/folder of the same files (web/tests/cut_cr3.mjs makes files that take J5).
// The site is served on port 8103.
//   node web/tests/j5_page_check.mjs OUT TMPDIR OUT.json FILE.CR3...
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const [site, tmp, out, ...files] = process.argv.slice(2);
const port = 8103;
mkdirSync(tmp, { recursive: true });
const srv = spawn(process.execPath, [resolve(here, 'serve.mjs'), port, '/magpie/', resolve(site)], { stdio: 'ignore' });
await new Promise(r => setTimeout(r, 500));
const C = await launch({ port: 9283, tmp, size: '1600,900' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (expr, ms) => { for (let t = 0; t < ms; t += 200) { const v = await C.evaluate(expr).catch(() => null); if (v) return v; await sleep(200); } return null; };
const errs = [];
try {
  await C.send('Page.enable'); await C.send('Runtime.enable');
  C.on(m => { if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); });
  await C.send('Page.navigate', { url: 'http://127.0.0.1:' + port + '/magpie/' });
  await until('!!(window.magpieWeb && typeof openDir === "function" && navigator.serviceWorker.controller)', 30000);
  await C.evaluate("(() => { const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.id = 'pc-files'; document.body.append(i); return true; })()");
  const { root } = await C.send('DOM.getDocument');
  const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#pc-files' });
  await C.send('DOM.setFileInputFiles', { nodeId, files });
  const dir = await C.evaluate("magpieWeb.addFiles(document.getElementById('pc-files').files, 'Cut')");
  await C.evaluate('loadTree(' + JSON.stringify(dir) + ').then(() => true)');
  let f = null;
  for (let i = 0; i < 600; i++) {
    f = await C.evaluate('fetch("/api/folder?d=" + encodeURIComponent(' + JSON.stringify(dir) + ')).then(r => r.json())').catch(() => null);
    if (f && f.state === 'done') break;
    await sleep(500);
  }
  const rows = (f && f.frames || []).map(x => ({ file: x.file, mg_model: x.mg_model, level: x.level, mg_p: x.mg_p, fa_p: x.fa_p, fa_tile75: x.fa_tile75, mg_why: x.mg_why }));
  writeFileSync(out, JSON.stringify(rows, null, 1));
  console.log('state', f && f.state, 'frames', rows.length, 'page errors', errs.length, errs.slice(0, 3).join(' | '));
} finally {
  await C.close?.(); srv.kill('SIGINT');
}
process.exit(0);
