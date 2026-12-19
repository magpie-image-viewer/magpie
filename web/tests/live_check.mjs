// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/live_check.mjs - the published site, as a visitor gets it: opens URL in headless Chrome, waits until the
// Service Worker controls the page, opens FILE... as a folder and waits for the first pass of every frame; then checks
// every file of OUT is served (HTTP 200). Prints the levels, writes a screenshot to TMPDIR/live.png.
//   node web/tests/live_check.mjs URL OUT TMPDIR FILE.CR3...
// Exit 0 when the page started, every frame was analysed with no page error and every file was served.
import { readdirSync, statSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, relative } from 'node:path';
import { launch } from './cdp.mjs';

const [url, out, tmp, ...files] = process.argv.slice(2);
if (!url || !out || !tmp || !files.length) { console.error('usage: node web/tests/live_check.mjs URL OUT TMPDIR FILE.CR3...'); process.exit(2); }
const fail = [];
const all = [];
const walk = d => { for (const n of readdirSync(d)) { const p = join(d, n); statSync(p).isDirectory() ? walk(p) : all.push(relative(out, p).split('\\').join('/')); } };
walk(out);
for (const f of all) {
  const r = await fetch(url + f, { cache: 'no-store' }).catch(e => ({ status: 'error ' + e.message }));
  if (r.status !== 200) fail.push('not served: ' + f + ' (' + r.status + ')');
}
console.log('served: ' + (all.length - fail.length) + '/' + all.length + ' files');
mkdirSync(tmp, { recursive: true });
const C = await launch({ port: 9286, tmp, size: '1600,900' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (expr, ms) => { for (let t = 0; t < ms; t += 250) { const v = await C.evaluate(expr).catch(() => null); if (v) return v; await sleep(250); } return null; };
const errs = [];
try {
  await C.send('Page.enable');
  await C.send('Runtime.enable');
  C.on(m => { if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); });
  await C.send('Page.navigate', { url });
  const up = await until('!!(window.magpieWeb && navigator.serviceWorker.controller)', 60000);
  if (!up) fail.push('the page did not start: ' + JSON.stringify(await C.evaluate('(document.getElementById("grid") || {}).innerText || ""').catch(() => null)));
  else {
    await C.evaluate("(() => { const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.id = 'lc-files'; document.body.append(i); return true; })()");
    const { root } = await C.send('DOM.getDocument');
    const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#lc-files' });
    await C.send('DOM.setFileInputFiles', { nodeId, files });
    const dir = await C.evaluate("magpieWeb.addFiles(document.getElementById('lc-files').files, 'Live check')");
    await C.evaluate('loadTree(' + JSON.stringify(dir) + ').then(() => true)');
    let f = null;
    for (let i = 0; i < 1200; i++) {
      f = await C.evaluate('fetch("/api/folder?d=" + encodeURIComponent(' + JSON.stringify(dir) + ')).then(r => r.json())').catch(() => null);
      if (f && f.state === 'done') break;
      await sleep(500);
    }
    const lv = {};
    for (const x of (f && f.frames) || []) lv[x.level] = (lv[x.level] || 0) + 1;
    console.log('first pass: ' + (f && f.state) + ', ' + ((f && f.frames) || []).length + '/' + files.length + ' frames, levels ' + JSON.stringify(lv));
    if (!f || f.state !== 'done' || f.frames.length !== files.length) fail.push('the first pass did not finish on every frame');
    writeFileSync(join(tmp, 'live.png'), Buffer.from((await C.send('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
  }
} finally {
  C.close();
}
if (errs.length) fail.push(errs.length + ' page errors: ' + errs.slice(0, 3).join(' | '));
for (const x of fail) console.log('FAIL ' + x);
console.log(fail.length ? fail.length + ' checks failed' : 'live site checks passed');
process.exit(fail.length ? 1 : 0);
