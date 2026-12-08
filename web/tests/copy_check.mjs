// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/copy_check.mjs - Copy picks (Shift+P, app/copypicks.js) in headless Chrome: the dialog, Copy into a folder
// (an OPFS folder stands in for the folder dialog), a second copy skipping what is there, a different file of the same
// name kept with the copy under a numbered name, the progress in the activity area, the .zip, the pick list, the script
// and the XMP sidecars (downloads caught at the link). The CR3 files are only read.
//   node web/tests/copy_check.mjs OUT TMPDIR A.CR3 B.CR3 C.CR3 [--port 8105]
import { spawn } from 'node:child_process';
import { statSync } from 'node:fs';
import { basename, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const args = process.argv.slice(2), opt = k => { const i = args.indexOf(k); return i < 0 ? null : args.splice(i, 2)[1]; };
const port = opt('--port') || '8105';
const [out, tmp, ...files] = args;
const here = dirname(fileURLToPath(import.meta.url));
const srv = spawn(process.execPath, [resolve(here, 'serve.mjs'), port, '/magpie/', resolve(out)], { stdio: 'ignore' });
await new Promise(r => setTimeout(r, 500));
const C = await launch({ port: 9285, tmp, size: '1600,900' });
const problems = [];
let bad = 0;
const ok = (c, what) => { console.log((c ? 'ok   ' : 'FAIL ') + what); if (!c) bad++; return c; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (expr, ms, step = 100) => { for (let t = 0; t < ms; t += step) { const v = await C.evaluate(expr).catch(() => null); if (v) return v; await sleep(step); } return null; };
const key = async (k, code, mods = 0, text) => { for (const type of ['keyDown', 'keyUp']) await C.send('Input.dispatchKeyEvent', { type, key: k, code, modifiers: mods, windowsVirtualKeyCode: k.length === 1 ? k.toUpperCase().charCodeAt(0) : { Escape: 27 }[k], text: type === 'keyDown' ? text : undefined }); };
const listing = d => C.evaluate(`(async () => { const o = {}; let h = await navigator.storage.getDirectory(); h = await h.getDirectoryHandle(${JSON.stringify(d)}); for await (const [n, e] of h.entries()) o[n] = (await e.getFile()).size; return o; })()`);
const idle = () => C.evaluate('act.idle.text');
// downloads: the link's href and name, read back as text or size
const caught = () => C.evaluate('(window.__dl || []).splice(0)');
try {
  await C.send('Page.enable'); await C.send('Runtime.enable');
  C.on(m => {
    if (m.method === 'Runtime.exceptionThrown') problems.push('exception: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') problems.push('console.error: ' + m.params.args.map(a => a.value ?? a.description).join(' '));
  });
  await C.send('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.showDirectoryPicker = async () => (await navigator.storage.getDirectory()).getDirectoryHandle(localStorage.getItem('dest') || 'dest', { create: true });
    window.__dl = []; HTMLAnchorElement.prototype.click = function () { if (this.download) __dl.push({ href: this.href, name: this.download }); };` });
  await C.send('Page.navigate', { url: `http://127.0.0.1:${port}/magpie/` });
  ok(await until('!!(window.magpieWeb && typeof openDir === "function" && navigator.serviceWorker.controller && document.getElementById("web-copy"))', 30000), 'page started');
  await C.evaluate("(() => { const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.id = 'cc-files'; i.style.display = 'none'; document.body.append(i); localStorage.setItem('magpie-web-mf', 'browser'); return true; })()");
  const { root } = await C.send('DOM.getDocument');
  const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#cc-files' });
  await C.send('DOM.setFileInputFiles', { nodeId, files });
  await C.evaluate("loadTree(magpieWeb.addFiles(document.getElementById('cc-files').files, 'cc')).then(() => true)");
  ok(await until(`S.dir === '/cc' && S.frames.size === ${files.length}`, 60000), 'folder open');
  await key('P', 'KeyP', 8, 'P');
  await sleep(300);
  ok(await C.evaluate("document.getElementById('web-copy').hidden"), 'Shift+P with no picks: no dialog (' + await C.evaluate("[...document.querySelectorAll('.toast, #toast')].map(t => t.textContent).join(' | ')") + ')');
  const names = files.map(f => basename(f)).sort(), picked = names.slice(0, 2), size = n => statSync(files.find(f => basename(f) === n)).size;
  for (const n of picked) await C.evaluate(`fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: '/cc', name: ${JSON.stringify(n)}, pick: 1 }) }).then(r => r.status)`);
  await C.evaluate(`fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: '/cc', name: ${JSON.stringify(picked[1])}, hero: 1 }) }).then(r => r.status)`);
  await C.evaluate("loadTree('/cc').then(() => true)");
  await until(`(MK.m['/cc'] || {})[${JSON.stringify(picked[0])}] === 'p'`, 10000);
  await key('P', 'KeyP', 8, 'P');
  const dlg = await until("!document.getElementById('web-copy').hidden && document.querySelector('#web-copy h2').textContent + ' / ' + document.querySelector('#web-copy .best').textContent", 3000);
  ok(dlg === 'Copy 2 picks / Copy into a folder\u{2026}', 'Shift+P opens the dialog, best way first: ' + dlg);
  ok(await C.evaluate("[...document.querySelectorAll('#web-copy button')].every(b => b.title && /(No hotkey|Esc)/.test(b.title))"), 'every button has a tip');
  await key('Escape', 'Escape');
  ok(await C.evaluate("document.getElementById('web-copy').hidden"), 'Esc closes it');
  // copy into a folder, then again (skips), then into a folder holding another file of a picked name (numbered)
  await key('P', 'KeyP', 8, 'P'); await sleep(200);
  const seen = [];
  await C.evaluate("document.querySelector('#web-copy .best').click(), true");
  for (let t = 0; t < 600 && !/picks copied/.test(await idle()); t++) { const j = await C.evaluate("act.jobs.get('web-copy')?.label || ''"); if (j && !seen.includes(j)) seen.push(j); await sleep(50); }
  const l1 = await listing('dest');
  ok(picked.every(n => l1[n] === size(n)) && Object.keys(l1).length === 2, 'copied: ' + JSON.stringify(l1));
  ok(/^2 picks copied to dest$/.test(await idle()) && seen.length > 0, 'progress in the activity area (' + seen.join(', ') + '), result: ' + await idle());
  await C.evaluate("document.querySelector('#web-copy .best') ; magpieWeb.__x = 1, true");
  await key('P', 'KeyP', 8, 'P'); await sleep(200);
  await C.evaluate("act.idle.text = '', document.querySelector('#web-copy .best').click(), true");
  await until("/copied/.test(act.idle.text)", 30000);
  ok(/0 picks copied to dest, 2 already there/.test(await idle()), 'a second copy skips: ' + await idle());
  await C.evaluate(`(async () => { const d = await (await navigator.storage.getDirectory()).getDirectoryHandle('dest2', { create: true }); const w = await (await d.getFileHandle(${JSON.stringify(picked[0])}, { create: true })).createWritable(); await w.write('other'); await w.close(); localStorage.setItem('dest', 'dest2'); return true; })()`);
  await key('P', 'KeyP', 8, 'P'); await sleep(200);
  await C.evaluate("act.idle.text = '', document.querySelector('#web-copy .best').click(), true");
  await until("/copied/.test(act.idle.text)", 60000);
  const l2 = await listing('dest2'), alt = picked[0].replace(/(\.[^.]*)$/, ' (1)$1');
  ok(l2[picked[0]] === 5 && l2[alt] === size(picked[0]) && l2[picked[1]] === size(picked[1]), 'another file of the same name kept, the copy numbered: ' + JSON.stringify(l2));
  // downloads
  const dl = async w => { await key('P', 'KeyP', 8, 'P'); await sleep(200); await C.evaluate(`document.querySelector('#web-copy details').open = true, document.querySelector('#web-copy [data-w="${w}"]').click(), true`); await until('window.__dl.length > 0', 60000); return (await caught())[0]; };
  const z = await dl('zip');
  const zi = await C.evaluate(`fetch(${JSON.stringify(z.href)}).then(r => r.blob()).then(async b => ({ size: b.size, head: [...new Uint8Array(await b.slice(0, 4).arrayBuffer())].join(',') }))`);
  const want = picked.reduce((s, n) => s + size(n), 0);
  ok(z.name === 'magpie-picks-cc.zip' && zi.head === '80,75,3,4' && zi.size > want && zi.size < want + 1000, `one .zip: ${z.name}, ${zi.size} bytes for ${want}`);
  const text = async w => { const d = await dl(w); return [d.name, await C.evaluate(`fetch(${JSON.stringify(d.href)}).then(r => r.text())`)]; };
  const [tn, tt] = await text('txt');
  ok(tn === 'magpie-picks-cc.txt' && tt === picked.join('\n') + '\n', 'names .txt: ' + JSON.stringify(tt));
  const [sn, st] = await text('script');
  ok(/^magpie-picks-cc\.(sh|cmd)$/.test(sn) && picked.every(n => st.includes(n)), 'copy script ' + sn);
  const [xn, xt] = await text('xmp');
  ok(xn === 'magpie-picks-cc-xmp.zip' && picked.every(n => xt.includes(n.replace(/\.[^.]*$/, '.xmp'))) && xt.includes('xmp:Rating="2"') && xt.includes('xmp:Rating="1"'), 'XMP sidecars: ' + xn + ' (hero 2 stars, pick 1)');
  const files2 = await dl('files');
  await sleep(1200);
  const more = [files2, ...(await caught())].map(d => d.name);
  ok(more.length === 2 && picked.every(n => more.includes(n)), 'separate files: ' + more.join(', '));
  ok(!(await C.evaluate("document.querySelector('[data-copypicks]')?.classList.contains('web-off') || false")), 'Copy picks is no longer greyed');
} finally {
  for (const p of problems) console.log('     ' + p);
  ok(!problems.length, problems.length + ' page errors');
  C.close();
  srv.kill('SIGINT');
}
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
