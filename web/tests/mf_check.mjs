// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/mf_check.mjs - the Magpie folder and the remembered folders (app/magpiefolder.js) in headless Chrome.
// Headless Chrome has no folder dialog, so showDirectoryPicker is replaced by folders of the page's own private file
// area (OPFS), which are real directory handles: they are remembered in IndexedDB, written to and opened again after a
// reload. A few CR3 files are copied into an OPFS folder 'photos' (inside the scratch browser profile; the source
// files are only read). Steps: step 1 and 2 of the welcome card, photos opened with folder access, a pick moved from
// the browser into the Magpie folder, a photo folder refused as the Magpie folder, a reload that opens both again, a
// restart (permission 'prompt', stubbed) with the reconnect sheet, export, import, and back to the browser.
//   node web/tests/mf_check.mjs OUT TMPDIR FILE.CR3 ... [--port 8104]
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const args = process.argv.slice(2), opt = k => { const i = args.indexOf(k); return i < 0 ? null : args.splice(i, 2)[1]; };
const port = opt('--port') || '8104';
const [out, tmp, ...files] = args;
const here = dirname(fileURLToPath(import.meta.url));
const srv = spawn(process.execPath, [resolve(here, 'serve.mjs'), port, '/magpie/', resolve(out)], { stdio: 'ignore' });
await new Promise(r => setTimeout(r, 500));
const C = await launch({ port: 9284, tmp, size: '1600,900' });
const problems = [];
let bad = 0;
const ok = (c, what) => { console.log((c ? 'ok   ' : 'FAIL ') + what); if (!c) bad++; return c; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (expr, ms, step = 100) => { for (let t = 0; t < ms; t += step) { const v = await C.evaluate(expr).catch(() => null); if (v) return v; await sleep(step); } return null; };
const started = () => until('!!(window.magpieWeb && typeof openDir === "function" && navigator.serviceWorker.controller && document.getElementById("web-mf"))', 30000);
const chip = () => C.evaluate("(() => { const c = document.getElementById('web-mf'); return c.className + ' ' + c.querySelector('.val').textContent; })()");
const menu = label => C.evaluate(`(async () => { document.getElementById('web-mf').click(); await new Promise(r => setTimeout(r, 100));
  const b = [...document.querySelectorAll('.web-menu button')].find(b => b.textContent.startsWith(${JSON.stringify(label)})); if (!b) return 'no item: ' + [...document.querySelectorAll('.web-menu button')].map(b => b.textContent).join(' | '); b.click(); return 'ok'; })()`);
const shot = async n => { const d = resolve(tmp, 'shots'); mkdirSync(d, { recursive: true }); const r = await C.send('Page.captureScreenshot', { format: 'png' }).catch(() => null); if (r) { writeFileSync(resolve(d, n + '.png'), Buffer.from(r.data, 'base64')); console.log('     screenshot ' + resolve(d, n + '.png')); } };
const marks = () => C.evaluate("fetch('/api/marks?d=' + encodeURIComponent(S.dir)).then(r => r.json()).then(j => j.marks)");
const opfs = path => C.evaluate(`(async () => { try { let d = await navigator.storage.getDirectory(); const p = ${JSON.stringify(path)}.split('/'); for (const n of p.slice(0, -1)) d = await d.getDirectoryHandle(n); return await (await (await d.getFileHandle(p[p.length - 1])).getFile()).text(); } catch (e) { return null; } })()`);
try {
  await C.send('Page.enable'); await C.send('Runtime.enable');
  C.on(m => {
    if (m.method === 'Runtime.exceptionThrown') problems.push('exception: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') problems.push('console.error: ' + m.params.args.map(a => a.value ?? a.description).join(' '));
  });
  // the folder dialog: an OPFS folder named by localStorage 'mf-pick-<mode>'; with 'mf-prompt' set the browser
  // "forgot" its permissions, as after a restart, and allows each folder when asked
  await C.send('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.__mf = { asked: [], req: 0 };
    window.showDirectoryPicker = async (o = {}) => { const m = o.mode || 'read'; __mf.asked.push(m); let d = await navigator.storage.getDirectory(); for (const n of (localStorage.getItem('mf-pick-' + m) || 'mf').split('/')) d = await d.getDirectoryHandle(n, { create: true }); return d; };
    if (localStorage.getItem('mf-prompt')) { FileSystemHandle.prototype.queryPermission = async function () { return 'prompt'; }; FileSystemHandle.prototype.requestPermission = async function () { __mf.req++; return 'granted'; }; }` });
  await C.send('Page.navigate', { url: `http://127.0.0.1:${port}/magpie/` });
  ok(await started(), 'page started');
  ok(await C.evaluate("!!document.querySelector('#web-welcome .web-step') && document.querySelector('#web-welcome .web-step').textContent === 'Step 1 of 2'"), 'welcome card says Step 1 of 2');
  ok((await chip()) === 'browser In this browser', 'chip: ' + await chip());
  // copy the CR3 files into the OPFS folder 'photos' and open it with folder access
  await C.evaluate(`(() => { const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.id = 'mf-files'; i.style.display = 'none'; document.body.append(i); return true; })()`);
  const { root } = await C.send('DOM.getDocument');
  const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#mf-files' });
  await C.send('DOM.setFileInputFiles', { nodeId, files });
  const copied = await C.evaluate(`(async () => { const d = await (await navigator.storage.getDirectory()).getDirectoryHandle('photos', { create: true });
    for (const f of document.getElementById('mf-files').files) { const w = await (await d.getFileHandle(f.name, { create: true })).createWritable(); await w.write(f); await w.close(); } return document.getElementById('mf-files').files.length; })()`);
  await C.evaluate("localStorage.setItem('mf-pick-read', 'photos'), localStorage.setItem('mf-pick-readwrite', 'mf'), magpieWeb.openFolder('fs'), true");
  ok(await until(`S.dir === '/photos' && S.frames.size === ${files.length}`, 60000), `photos opened with folder access: ${await C.evaluate('S.dir + " " + S.frames.size')} of ${copied}`);
  ok(await C.evaluate("document.getElementById('web-step2').hidden === false && /Step 2 of 2/.test(document.getElementById('web-step2').textContent)"), 'step 2 of the welcome card shown after the photos open');
  await shot('mf-1-step2');
  const f0 = await C.evaluate('S.files[0]'), f1 = await C.evaluate('S.files[1]');
  await C.evaluate(`fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: S.dir, name: ${JSON.stringify(f0)}, pick: 1 }) }).then(r => r.status)`);
  // step 2: choose the Magpie folder; the pick moves into its file
  await C.evaluate("document.querySelector('#web-step2 .go').click(), true");
  ok(await until("document.getElementById('web-mf').className === 'folder'", 5000), 'Magpie folder chosen: chip ' + await chip());
  ok(await C.evaluate("document.getElementById('web-step2').hidden"), 'step 2 closed');
  const file1 = JSON.parse((await opfs('mf/web-marks.json')) || '{}');
  ok(file1.format === 'magpie-web-marks/1' && Object.keys(file1.folders?.['/photos'] || {}).some(k => k.startsWith(f0 + '|')), 'the pick moved into mf/web-marks.json');
  ok(JSON.stringify(await C.evaluate("magpieWeb.stores.cur === magpieWeb.stores.cur && (async () => { const r = indexedDB.open('magpie-web'); await new Promise(o => r.onsuccess = o); return new Promise(o => { const g = r.result.transaction('marks').objectStore('marks').count(); g.onsuccess = () => o(g.result); }); })()")) === '0', 'and left the browser store');
  await C.evaluate(`fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: S.dir, name: ${JSON.stringify(f1)}, reject: 1 }) }).then(r => r.status)`);
  ok(/"reject": 1/.test((await opfs('mf/web-marks.json')) || ''), 'a new mark is written to the Magpie folder');
  // a photo folder, or a folder inside one, is refused as the Magpie folder
  for (const p of ['photos', 'photos/sub']) {
    await C.evaluate(`localStorage.setItem('mf-pick-readwrite', ${JSON.stringify(p)}), document.querySelectorAll('.toast, #toast').forEach(t => t.textContent = ''), true`);
    const ch = await menu('Change Magpie folder');
    await sleep(400);
    ok(ch === 'ok' && (await chip()) === 'folder mf' && /photo folder/.test(await C.evaluate("[...document.querySelectorAll('.toast, #toast')].map(t => t.textContent).join(' | ')")), `${p} refused as the Magpie folder; chip ${await chip()}`);
  }
  ok((await opfs('photos/web-marks.json')) === null && (await opfs('photos/sub/web-marks.json')) === null, 'nothing written into the photo folder');
  // two tabs on one Magpie folder: two stores, one mark each at the same moment; the file keeps both
  const two = await C.evaluate(`(async () => { const { FolderStore } = await import('./web/app/store.js'); const d = await (await navigator.storage.getDirectory()).getDirectoryHandle('mf2', { create: true });
    const a = await FolderStore.open(d), b = await FolderStore.open(d);
    await Promise.all([a.update('/x', e => { e['a|1:1'] = { pick: 1, reject: 0, hero: 0 }; }), b.update('/x', e => { e['b|1:1'] = { pick: 0, reject: 1, hero: 0 }; })]);
    return Object.keys((await a.all())['/x']).sort().join(','); })()`);
  ok(two === 'a|1:1,b|1:1', 'two stores on one Magpie folder keep both marks: ' + two);
  await C.evaluate("localStorage.setItem('mf-pick-readwrite', 'mf'), true");
  // a reload opens both folders again with no question
  await C.send('Page.reload', {});
  await sleep(300);
  ok(await started(), 'page started again');
  ok(await until(`S.dir === '/photos' && S.frames.size === ${files.length}`, 60000), 'the photo folder opened again by itself: ' + await C.evaluate('S.dir'));
  ok((await chip()) === 'folder mf' && await C.evaluate("document.getElementById('web-reconnect').hidden && document.getElementById('web-step2').hidden"), 'the Magpie folder too, no sheet, no step 2: ' + await chip());
  let m = await marks();
  ok(m[f0]?.pick === 1 && m[f1]?.reject === 1, 'marks read from the Magpie folder: ' + JSON.stringify(m));
  // a restart: the browser asks again; the reconnect sheet lists both, Reconnect asks once for each
  await C.evaluate("localStorage.setItem('mf-prompt', '1'), true");
  await C.send('Page.reload', {});
  await sleep(300);
  ok(await started(), 'page started after the "restart"');
  const sh = await until("(() => { const s = document.getElementById('web-reconnect'); return !s.hidden && [...s.querySelectorAll('li')].map(l => l.innerText.replace(/\\s+/g, ' ').trim()).join('; '); })()", 5000);
  ok(sh && /photos/.test(sh) && /Magpie folder/.test(sh), 'reconnect sheet: ' + sh);
  ok((await chip()) === 'pending mf (reconnect)', 'chip waits: ' + await chip());
  await shot('mf-3-reconnect');
  await C.evaluate("document.querySelector('#web-reconnect .go').click(), true");
  ok(await until(`S.dir === '/photos' && S.frames.size === ${files.length} && document.getElementById('web-mf').className === 'folder'`, 60000), 'Reconnect opened both: ' + await chip());
  ok(await C.evaluate('__mf.req') === 2, 'the browser was asked once per folder: ' + await C.evaluate('__mf.req'));
  m = await marks();
  ok(m[f0]?.pick === 1, 'marks back after the reconnect');
  await C.evaluate("localStorage.removeItem('mf-prompt'), true");
  // export and import
  await C.evaluate("document.getElementById('web-mf').click(), true"); await sleep(200); await shot('mf-4-chip-menu'); await C.evaluate('document.body.click(), true');
  const ex = await C.evaluate(`(async () => { let href = null; const c = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () { href = this.href; };
    document.getElementById('web-mf').click(); await new Promise(r => setTimeout(r, 100)); [...document.querySelectorAll('.web-menu button')].find(b => b.textContent.startsWith('Export')).click();
    await new Promise(r => setTimeout(r, 300)); HTMLAnchorElement.prototype.click = c; return href ? await (await fetch(href)).text() : null; })()`);
  const exj = JSON.parse(ex || '{}');
  ok(exj.format === 'magpie-web-marks/1' && Object.keys(exj.folders?.['/photos'] || {}).length === 2, 'Export picks: a file with both marks');
  const key1 = Object.keys(exj.folders['/photos']).find(k => k.startsWith(f1 + '|'));
  const im = await C.evaluate(`(async () => { const body = JSON.stringify({ format: 'magpie-web-marks/1', folders: { '/photos': { [${JSON.stringify(key1)}]: { pick: 0, reject: 0, hero: 1 } } } });
    const c = HTMLInputElement.prototype.click; HTMLInputElement.prototype.click = function () { if (this.accept && this.accept.includes('json')) { const dt = new DataTransfer(); dt.items.add(new File([body], 'p.json')); Object.defineProperty(this, 'files', { value: dt.files }); setTimeout(() => this.onchange()); } else c.call(this); };
    document.getElementById('web-mf').click(); await new Promise(r => setTimeout(r, 100)); [...document.querySelectorAll('.web-menu button')].find(b => b.textContent.startsWith('Import')).click();
    await new Promise(r => setTimeout(r, 500)); HTMLInputElement.prototype.click = c; return true; })()`);
  m = await marks();
  ok(im && m[f1]?.hero === 1 && m[f1]?.reject === 0, 'Import picks replaces the mark of that file: ' + JSON.stringify(m[f1]));
  ok(await C.evaluate(`(MK.h[S.dir] || []).includes(${JSON.stringify(f1)}) && !(MK.m[S.dir] || {})[${JSON.stringify(f1)}]`), 'the page shows the imported mark at once');
  // back to this browser: the marks come along, the folder's file stays
  ok((await menu('Keep picks in this browser')) === 'ok' && await until("document.getElementById('web-mf').className === 'browser'", 3000), 'Keep picks in this browser: chip ' + await chip());
  m = await marks();
  ok(m[f0]?.pick === 1 && m[f1]?.hero === 1, 'marks kept in the browser: ' + JSON.stringify(m));
  ok(!!(await opfs('mf/web-marks.json')), 'the Magpie folder file stays');
  await C.send('Page.reload', {});
  await sleep(300);
  ok(await started() && (await chip()) === 'browser In this browser' && await C.evaluate("document.getElementById('web-reconnect').hidden"), 'after a reload: still this browser, no sheet');
  // a remembered photo folder that is gone: the page still starts and lists it as not found
  await C.evaluate("navigator.storage.getDirectory().then(r => r.removeEntry('photos', { recursive: true })).then(() => true)");
  await C.send('Page.reload', {});
  await sleep(300);
  ok(await started(), 'page starts with a remembered folder gone');
  const gone = await until("(() => { const s = document.getElementById('web-reconnect'); return !s.hidden && s.innerText.replace(/\\s+/g, ' '); })()", 5000);
  ok(gone && /photos/.test(gone) && /not found/.test(gone) && !(await C.evaluate("magpieWeb.sources.list().some(s => s.name === 'photos')")), 'the gone folder is listed as not found and not opened: ' + gone);
  await C.evaluate("document.querySelector('#web-reconnect li .x').click(), true");
  await sleep(300);
  ok(await C.evaluate("document.getElementById('web-reconnect').hidden && magpieWeb.db && true"), 'forgetting it closes the sheet');
} finally {
  for (const p of problems) console.log('     ' + p);
  ok(!problems.length, problems.length + ' page errors');
  C.close();
  srv.kill('SIGINT');
}
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
