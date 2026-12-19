// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/page_check.mjs - the built site (web/build.sh OUT) in headless Chrome, served under a subpath as GitHub
// Pages serves a project site: the Service Worker takes the page, the backend starts, a folder of CR3 files is added
// (a file input, as the folder screens will), the Library fills with thumbnails, the Image view opens on the camera
// JPEG and then on the RAW view (Shift+S), and the uncompressed RAW view (fmt=rgba) is timed. Screenshots go to SHOTS;
// every page exception, console error and failed /api reply is a failure.
// The Info panel's evidence rows of every frame are checked against the folder's frames (p, level, blind=1) and, with
// --geom (web/tests/ref_geom.py of the same files), their geometry against the native rawcrop.info.
// Give at least 11 files with a Sharp to Unsure frame after the first: the ten-marks check posts on files 2-11, the Info
// card checks walk right to such a frame, and C C copies the frame after the current one (fewer files fail those).
//   node web/tests/page_check.mjs OUT SHOTS TMPDIR FILE.CR3 ... [--port 8103] [--name zone] [--geom GEOM.json]
import { spawn } from 'node:child_process';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const args = process.argv.slice(2), opt = k => { const i = args.indexOf(k); return i < 0 ? null : args.splice(i, 2)[1]; };
const port = opt('--port') || '8103', name = opt('--name') || 'Photos', geomFile = opt('--geom');
const [out, shots, tmp, ...files] = args;
const here = dirname(fileURLToPath(import.meta.url));
mkdirSync(shots, { recursive: true });
const srv = spawn(process.execPath, [resolve(here, 'serve.mjs'), port, '/magpie/', resolve(out)], { stdio: 'ignore' });
let srvGone = null;
srv.on('exit', c => { srvGone = c; });
await new Promise(r => setTimeout(r, 500));
// a server left on the port (a crashed run) would answer instead with another site: stop here
if (srvGone !== null) { console.log(`FAIL the site server exited (${srvGone}): is port ${port} taken?`); process.exit(1); }
const C = await launch({ port: 9283, tmp, size: '1600,900' });
const problems = [];
let bad = 0;
const ok = (c, what) => { console.log((c ? 'ok   ' : 'FAIL ') + what); if (!c) bad++; return c; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (expr, ms, step = 100) => { for (let t = 0; t < ms; t += step) { const v = await C.evaluate(expr).catch(() => null); if (v) return v; await sleep(step); } return null; };
const shot = async n => { let data; for (let i = 0; i < 3 && !data; i++) data = (await C.send('Page.captureScreenshot', { format: 'png' }).catch(e => (console.log('     screenshot retry: ' + e.message), sleep(1000).then(() => ({}))))).data;
  if (!data) return ok(false, 'screenshot ' + n); writeFileSync(resolve(shots, n + '.png'), Buffer.from(data, 'base64')); console.log('     screenshot ' + resolve(shots, n + '.png')); };
const key = async (k, code, mods = 0, text) => {
  for (const type of ['keyDown', 'keyUp']) await C.send('Input.dispatchKeyEvent', { type, key: k, code, modifiers: mods, windowsVirtualKeyCode: k.length === 1 ? k.toUpperCase().charCodeAt(0) : { Enter: 13, Escape: 27, ArrowLeft: 37, ArrowRight: 39, Tab: 9, Delete: 46 }[k], text: type === 'keyDown' ? text : undefined });
};
try {
  await C.send('Page.enable'); await C.send('Runtime.enable'); await C.send('Log.enable');
  // the page's downloads (the Debug package's zip) go to the scratch folder, never to the user's Downloads
  const dlDir = resolve(tmp, 'downloads');
  mkdirSync(dlDir, { recursive: true });
  await C.send('Page.setDownloadBehavior', { behavior: 'allow', downloadPath: dlDir });
  C.on(m => {
    if (m.method === 'Runtime.exceptionThrown') problems.push('exception: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') problems.push('console.error: ' + m.params.args.map(a => a.value ?? a.description).join(' '));
    if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') problems.push('log: ' + m.params.entry.text + ' ' + (m.params.entry.url || ''));
  });
  const t0 = Date.now();
  await C.send('Page.navigate', { url: `http://127.0.0.1:${port}/magpie/` });
  ok(await until('!!(window.magpieWeb && typeof openDir === "function" && navigator.serviceWorker.controller)', 30000), `page started under /magpie/ with the Service Worker in control (${Date.now() - t0} ms)`);
  ok(await C.evaluate('navigator.serviceWorker.controller.scriptURL') === `http://127.0.0.1:${port}/magpie/sw.js`, 'Service Worker scope is the site folder');
  await C.evaluate(`(() => { const b = magpieWeb.backend, h = b.handle.bind(b); window.apiLog = [];
    b.handle = async m => { const t = performance.now(), r = await h(m); apiLog.push({ url: m.url, method: m.method || 'GET', status: r.status, ms: performance.now() - t, fb: r.headers['X-Raw-Fallback'] || '' }); return r; };
    const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.id = 'pc-files'; i.style.display = 'none'; document.body.append(i); return true; })()`);
  await shot('0-start');
  // no folder yet: the welcome card (folders.js) with the default way; Open folder is a split button
  const wc = await C.evaluate(`(() => { const c = document.getElementById('web-welcome'); return { shown: !!c && c.offsetParent !== null, text: c ? c.innerText.replace(/\\s+/g, ' ').slice(0, 160) : '', more: !!document.getElementById('t-open-more'), first: document.getElementById('t-first')?.textContent || '' }; })()`);
  ok(!wc.first || wc.first === (await C.evaluate("document.getElementById('t-open').textContent")), 'the tree button has the top button label: ' + wc.first);
  ok(wc.shown && /Open your photos/.test(wc.text) && wc.more, 'welcome card shown before a folder is open, Open folder has its menu: ' + wc.text);
  await C.evaluate('window.probeOpen = ' + "(async (shift, sel) => { const got = []; window.showDirectoryPicker = async () => { got.push('fs'); throw new DOMException('x', 'AbortError'); };\n    const click = HTMLInputElement.prototype.click; HTMLInputElement.prototype.click = function () { if (this.webkitdirectory) { got.push('upload'); setTimeout(() => this.oncancel && this.oncancel(), 0); } else click.call(this); };\n    document.querySelector(sel).dispatchEvent(new MouseEvent('click', { bubbles: true, shiftKey: shift }));\n    await new Promise(r => setTimeout(r, 300)); HTMLInputElement.prototype.click = click; return got.join(','); })" + ', true');
  // add the folder, as the folder screens will, and open it from the folder list
  const { root } = await C.send('DOM.getDocument');
  const { nodeId } = await C.send('DOM.querySelector', { nodeId: root.nodeId, selector: '#pc-files' });
  await C.send('DOM.setFileInputFiles', { nodeId, files });
  const dir = await C.evaluate(`magpieWeb.addFiles(document.getElementById('pc-files').files, ${JSON.stringify(name)})`);
  const t1 = Date.now();
  await C.evaluate(`loadTree(${JSON.stringify(dir)}).then(() => true)`);
  ok(await until(`S.dir === ${JSON.stringify(dir)} && S.frames.size === ${files.length} && S.ready !== false`, 120000), `Library opened ${dir}: ${await C.evaluate('S.frames.size')} frames (${Date.now() - t1} ms)`);
  ok(await C.evaluate("!document.getElementById('web-welcome') || document.getElementById('web-welcome').offsetParent === null"), 'welcome card hidden once a folder is open');
  // the folder's analysed rows, to compare with the reply made from the stored rows after the reload (rowcache.js)
  const folderOf = d => C.evaluate(`(async () => { for (let i = 0; i < 1200; i++) { const j = await (await fetch('/api/folder?d=' + encodeURIComponent(${JSON.stringify(d)}))).json();
    if (j.state === 'done') return JSON.stringify({ frames: j.frames, bursts: j.bursts }); await new Promise(r => setTimeout(r, 100)); } return null; })()`);
  const t2 = Date.now(), first = await folderOf(dir);
  ok(!!first, `first pass done (${Date.now() - t2} ms after the Library opened)`);
  // the Info panel's evidence rows (librows.js) of every frame: rows served, p and level those of the folder's frame, the
  // geometry that of the native rawcrop.info (--geom: web/tests/ref_geom.py), and blind=1 withholding the numbers
  const evs = JSON.parse(await C.evaluate(`(async () => { const fr = new Map(JSON.parse(${JSON.stringify(first)}).frames.map(f => [f.file, f])), out = [];
    for (const f of S.files) { const q = '/api/libview/rows?p=' + encodeURIComponent(S.dir + '/' + f);
      const j = await (await fetch(q + '&blind=0')).json(), b = await (await fetch(q + '&blind=1')).json(), x = fr.get(f) || {};
      out.push({ f, rows: (j.rows || []).length, terms: (j.rows || []).filter(r => r.group === 'term' && r.state === 'ok').length, un: j.unavailable || j.error || null,
        p: j.p ?? null, mg_p: x.mg_p ?? null, level: j.level ?? null, flevel: x.level ?? null, img: j.img, cl: j.crop_left, ct: j.crop_top,
        blind: b.blind === true && b.p === null && (b.rows || []).every(r => r.value === null && r.value_txt === '') }); }
    return JSON.stringify(out); })()`));
  const gref = geomFile ? JSON.parse(readFileSync(geomFile, 'utf8')) : null;
  const evBad = evs.filter(e => e.un || !e.rows || !e.blind || (e.mg_p === null ? e.p !== null : Math.abs(e.p - e.mg_p) > 1e-12) || e.level !== e.flevel ||
    (gref && (!gref[e.f] || JSON.stringify(e.img) !== JSON.stringify(gref[e.f].img) || e.cl !== gref[e.f].crop[0] || e.ct !== gref[e.f].crop[1])));
  ok(!evBad.length, `evidence rows of ${evs.length} frames: ${evs.filter(e => e.terms).length} with readings, p and level those of the frame, blind=1 withholds them${gref ? ', geometry that of rawcrop.info' : ''}` +
    (evBad.length ? ': ' + JSON.stringify(evBad.slice(0, 3)) : ''));
  console.log('     pre-capture frames (precap, from the worker): ' + await C.evaluate('JSON.stringify([...S.frames.values()].filter(f => f && f.precap).map(f => f.file + " " + f.precap.idx_in_press + "/" + f.precap.press_idx).slice(0, 4).concat([...S.frames.values()].filter(f => f && f.precap).length))'));
  const thumbs = await until(`(() => { const im = [...document.querySelectorAll('#grid img, #burstStacksGrid img')].filter(i => i.getBoundingClientRect().height > 0);
    return im.length && im.every(i => i.complete && i.naturalWidth > 0) ? im.length + ' thumbnails, ' + im[0].naturalWidth + 'x' + im[0].naturalHeight : null; })()`, 60000, 250);
  ok(!!thumbs, 'Library thumbnails shown: ' + (thumbs || 'none loaded'));
  await sleep(500); await shot('1-library');
  // the Image view: select the first frame and press Enter
  await C.evaluate('(S.sel < 0 && typeof selectIdx === "function" ? selectIdx(0) : null, true)').catch(() => {});
  if (await C.evaluate('S.sel') < 0) await C.evaluate('(S.sel = 0, true)');
  await C.evaluate('focusBrowse(), true');
  await key('Enter', 'Enter', 0, '\r');
  if (!(await until('S.mode === "view"', 3000))) { console.log('     Enter did not open the Image view; calling openViewer()'); await C.evaluate('openViewer(), true'); }
  ok(await until('S.mode === "view"', 5000), 'Image view open');
  ok(await until('apiLog.some(a => a.url.startsWith("/api/prvw") && a.status === 200)', 15000), 'Image view preview served');
  await sleep(1500); await shot('2-image-view');
  // the Info panel's evidence block (cards from /api/libview/rows) on a frame the page shows it for (Sharp to Unsure)
  // first opened on a frame already shown (woodpecker-7: the page asked nothing until the frame changed), then on the
  // next such frame with the panel open
  await C.evaluate("(infoSet('hidden'), true)");
  for (let i = 0; i < 20 && !(await C.evaluate("['sharp', 'likely', 'unsure', 'wrongpart'].includes(levelOf(vFrame()))")); i++) { await key('ArrowRight', 'ArrowRight'); await sleep(300); }
  await sleep(2000);
  await C.evaluate("([...document.querySelectorAll('button')].find(b => /^\\s*Info\\s*$/.test(b.textContent)) || {}).click?.(), true");
  await sleep(300);
  await C.evaluate("([...document.querySelectorAll('button')].find(b => /^\\s*Info\\s*$/.test(b.textContent)) || {}).click?.(), true"); // compact, then extended (Info cycles hidden, compact, extended)
  const evFirst = await until("(n => n ? n + ' cards' : null)(document.querySelectorAll('.ev .evc').length)", 20000);
  ok(!!evFirst, 'Info opened on the frame already shown: its evidence cards load: ' + evFirst + ' (' + await C.evaluate('vFrame().file + " " + levelOf(vFrame())') + ')');
  await key('ArrowRight', 'ArrowRight'); // the next frame with the panel open: the page asks for its evidence
  for (let i = 0; i < 20 && !(await C.evaluate("['sharp', 'likely', 'unsure', 'wrongpart'].includes(levelOf(vFrame()))")); i++) { await key('ArrowRight', 'ArrowRight'); await sleep(300); }
  const evNote = await until("(n => n ? n + ' cards, first: ' + document.querySelector('.ev .evc b').textContent : null)(document.querySelectorAll('.ev .evc').length)", 20000); // the page asks once the picture is painted (evArm: up to 10 s)
  if (!evNote) console.log('     evidence debug: ' + await C.evaluate("JSON.stringify({ api: apiLog.filter(a => /libview/.test(a.url)).map(a => a.status + ' ' + a.url.slice(0, 60)), ev: [...EV.c.entries()].map(([k, e]) => [k.slice(-30), !!e.d, e.d && Object.keys(e.d)]), q: EVQ.k, shown: evShown(), scores: scoresOn(), mode: S.mode, painted: evPainted(vFrame()), act: document.getElementById('ldind')?.innerText })").catch(e => 'eval failed: ' + e.message));
  ok(!!evNote, 'the Info panel evidence block shows its cards: ' + evNote + ' (' + await C.evaluate('vFrame().file + " " + levelOf(vFrame())') + ')');
  ok(!(await C.evaluate('document.body.innerText')).includes('Evidence: '), 'no evidence note (unavailable or error) on the page');
  await sleep(300); await shot('2b-info-panel');
  ok(!(await C.evaluate('document.body.innerText')).includes('is not available in the browser version yet'), 'no route error text on the page with the Info panel open');
  await C.evaluate("([...document.querySelectorAll('button')].find(b => /^\\s*Info\\s*$/.test(b.textContent)) || {}).click?.(), true");
  // the Focus map (G): the key draws the chunk grid of the frame (GET /api/focusmap), the button is not greyed; G again
  // turns it off
  ok(!(await C.evaluate("document.getElementById('t-fmap')?.classList.contains('web-off')")), 'the Focus map button is not greyed');
  const fm0 = await C.evaluate('apiLog.length'), tfm = Date.now();
  await key('g', 'KeyG', 0, 'g');
  const fmr = await until('FM.on && fmReady(vFrame()) && JSON.stringify({ cols: FM.d.cols, rows: FM.d.rows, n: FM.d.p.length, chunk: FM.d.chunk, pmax: FM.d.features.p_max, ms: FM.d.measure_ms })', 120000, 200);
  ok(!!fmr && JSON.parse(fmr).n === JSON.parse(fmr).cols * JSON.parse(fmr).rows, 'G draws the focus map: ' + (fmr || 'none (' + await C.evaluate('FM.err') + ')') + ` (${Date.now() - tfm} ms on the page)`);
  ok((await C.evaluate(`apiLog.slice(${fm0}).filter(a => a.url.startsWith('/api/focusmap')).map(a => a.status).join(',')`)) === '200', 'one /api/focusmap request, 200');
  ok((await C.evaluate("document.body.innerText")).includes('focus map ('), 'the top bar names the focus map summary');
  await sleep(500); await shot('2c-focus-map');
  await key('g', 'KeyG', 0, 'g');
  ok(await until('!FM.on', 3000), 'G again turns the focus map off');
  // the camera JPEG at full size (zoom 1:1 through the page's own full-size path)
  const before = await C.evaluate('apiLog.length');
  await key('S', 'KeyS', 8, 'S');
  ok(await until('S.fullSrc === "raw"', 3000), 'Shift+S switches the full image source to RAW');
  const raw = await until(`apiLog.slice(${before}).find(a => a.url.startsWith('/api/full') && a.url.includes('r=raw'))`, 60000, 200);
  ok(raw && raw.status === 200 && !raw.fb, 'RAW view served' + (raw ? ` (${raw.ms.toFixed(0)} ms in the backend${raw.fb ? ', fallback: ' + raw.fb : ''})` : ''));
  await until('document.getElementById("rawbadge")?.textContent.startsWith("RAW")', 30000, 200);
  await sleep(1500);
  ok((await C.evaluate('document.getElementById("rawbadge")?.textContent || ""')).startsWith('RAW'), 'RAW badge: ' + await C.evaluate('document.getElementById("rawbadge")?.textContent || "(none)"'));
  await shot('3-raw-view');
  // the uncompressed RAW view (Settings > Lossless full view): through the Service Worker relay, timed
  const tm = await C.evaluate(`(async () => { const p = encodeURIComponent(S.dir + '/' + S.files[0]), out = {};
    for (const [k, q] of [['rgba', '&fmt=rgba'], ['jpeg', '']]) { const t = performance.now(), r = await fetch('/api/full?p=' + p + '&r=raw' + q), b = await r.arrayBuffer();
      out[k] = { ms: Math.round(performance.now() - t), mb: +(b.byteLength / 1e6).toFixed(1), type: r.headers.get('Content-Type'), w: r.headers.get('X-Image-Width'), h: r.headers.get('X-Image-Height') }; }
    return out; })()`);
  ok(tm.rgba.type === 'application/octet-stream' && tm.rgba.mb === +((tm.rgba.w * tm.rgba.h * 4) / 1e6).toFixed(1), `RAW view rgba ${tm.rgba.w}x${tm.rgba.h}, ${tm.rgba.mb} MB in ${tm.rgba.ms} ms; as JPEG ${tm.jpeg.mb} MB in ${tm.jpeg.ms} ms`);
  const twice = await C.evaluate(`(async () => { const p = encodeURIComponent(S.dir + '/' + S.files[1]), out = [];
    for (const k of ['thumb', 'prvw', 'full']) { const n = []; for (let i = 0; i < 2; i++) { const r = await Promise.race([fetch('/api/' + k + '?p=' + p + '&x=' + i), new Promise(ok => setTimeout(() => ok(null), 15000))]); n.push(r ? (await r.arrayBuffer()).byteLength : -1); } out.push(k + ' ' + n.join('/')); }
    return out; })()`);
  ok(twice.every(s => { const [a, b] = s.split(' ')[1].split('/').map(Number); return a > 0 && a === b; }), 'the same picture served twice from the backend cache: ' + twice.join(', '));
  const fails = await C.evaluate('apiLog.filter(a => a.status >= 400).map(a => a.status + " " + a.url)');
  ok(!fails.length, 'no failed /api reply' + (fails.length ? ': ' + fails.slice(0, 8).join('; ') : ''));
  const routes = await C.evaluate('[...new Set(apiLog.map(a => a.url.split("?")[0]))].sort().join(" ")');
  console.log('     routes the page called: ' + routes);
  // Open folder: the click opens the browser's folder dialog (stubbed here: headless Chrome has none). The default way
  // is the folder upload on Linux and without folder access, else folder access; Shift+click and the menu give the other
  const way = await C.evaluate("(navigator.userAgentData?.platform || navigator.platform || '').toLowerCase().includes('linux') || !window.showDirectoryPicker ? 'upload' : 'fs'");
  const oth = way === 'upload' ? 'fs' : 'upload';
  const plain = await C.evaluate("probeOpen(false, '#t-open')"), shifted = await C.evaluate("probeOpen(true, '#t-open')");
  ok(plain === way && shifted === oth, `Open folder opens the default way (${way}: ${plain}); Shift+click the other (${oth}: ${shifted})`);
  await C.evaluate("document.getElementById('t-open-more').click(), true");
  const viaMenu = await C.evaluate("probeOpen(false, '.web-menu button')");
  ok(viaMenu === oth, 'the Open folder menu offers the other way: ' + viaMenu);
  // a pick, kept in IndexedDB with the file's size and date
  const f0 = await C.evaluate('S.files[0]');
  const pk = await C.evaluate(`fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: S.dir, name: ${JSON.stringify(f0)}, pick: true }) }).then(r => r.status)`);
  ok(pk === 200, 'pick saved (POST /api/marks ' + pk + ')');
  // ten marks posted at once all land (one IndexedDB transaction each)
  const many = await C.evaluate(`(async () => { const post = b => fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: S.dir, ...b }) });
    const names = S.files.slice(1, 11); await Promise.all(names.map(n => post({ name: n, hero: 1 })));
    const m = (await (await fetch('/api/marks?d=' + encodeURIComponent(S.dir))).json()).marks, got = names.filter(n => m[n] && m[n].hero).length;
    await Promise.all(names.map(n => post({ name: n, hero: 0 }))); return got + '/' + names.length; })()`);
  ok(many === '10/10', 'ten marks posted at the same time all kept: ' + many);
  // a dropped folder: the walker reads every batch of a directory reader (Chromium gives at most 100 entries a call)
  const dr = await C.evaluate(`(async () => { const { dropped } = await import('./web/app/folders.js');
    const file = n => ({ isFile: true, isDirectory: false, name: n, file: (ok) => ok(new File(['x'], n)) });
    const dir = (n, kids) => ({ isFile: false, isDirectory: true, name: n, createReader: () => { let i = 0; return { readEntries: (ok) => setTimeout(() => { ok(kids.slice(i, i + 100)); i += 100; }) }; } });
    const kids = [...Array(250)].map((_, i) => file('R52_' + String(i).padStart(4, '0') + '.CR3')); kids.push(dir('sub', [file('a.CR3')]));
    const d = await dropped([{ webkitGetAsEntry: () => dir('card', kids) }]);
    return d.name + ' ' + d.files.length + ' ' + d.files.some(f => f.rel === 'sub/a.CR3'); })()`);
  ok(dr === 'card 251 true', 'a dropped folder of 251 files in batches of 100 and a subfolder is read whole: ' + dr);
  // features the browser version does not have yet are greyed (unported.js); their hotkeys only say so
  const off = await C.evaluate('[...new Set([...document.querySelectorAll(".web-off")].map(e => e.dataset.webOff))].sort().join(", ")');
  ok(!/Inspector|Blur scale|Reference noise|Copy to folder|Rating tools/.test(off), 'greyed controls (the Inspector, Blur scale, Copy to folder and Rating tools ported): ' + off);
  // Options > Debug package (web/app/debugpkg.js): the menu item builds the zip of the frame on screen and the page saves
  // it (its note in the activity area); fetched again here to read its members: the preview JPEG (Chrome's encoder, the
  // target drawn) and the session log are made only in a browser
  ok(!/Debug package/.test(off), 'the Debug package is not greyed: ' + off);
  const dpClick = await C.evaluate("(e => { if (!e) return false; e.click(); return true; })([...document.querySelectorAll('[title]')].find(e => /^Debug package\\b/.test(e.title)))");
  const dpNoteTxt = await until("/^Debug package/.test(act.idle.text || '') ? act.idle.text : null", 60000);
  ok(dpClick && /^Debug package: magpie-debug-[0-9a-f]{16}\.zip$/.test(dpNoteTxt || ''), 'the Debug package menu item builds the zip: ' + dpNoteTxt);
  let dlGot = '';
  for (let i = 0; i < 60 && !dlGot; i++) { dlGot = readdirSync(dlDir).find(n => /^magpie-debug-[0-9a-f]{16}\.zip$/.test(n)) || ''; if (!dlGot) await sleep(500); }
  ok(!!dlGot && dpNoteTxt.endsWith(dlGot), 'the zip is saved under its name (into the scratch downloads folder): ' + (dlGot || 'nothing saved'));
  const dpz = await C.evaluate(`(async () => {
    const r = await fetch('/api/debug/package?p=' + encodeURIComponent(bsPath()));
    const b = new Uint8Array(await r.arrayBuffer()), dv = new DataView(b.buffer), m = {};
    let e = b.length - 22; while (e >= 0 && dv.getUint32(e, true) !== 0x06054b50) e--;
    let p = dv.getUint32(e + 16, true);
    for (let i = 0, n = dv.getUint16(e + 10, true); i < n; i++) {
      const nl = dv.getUint16(p + 28, true), lo = dv.getUint32(p + 42, true), size = dv.getUint32(p + 24, true);
      const off = lo + 30 + dv.getUint16(lo + 26, true) + dv.getUint16(lo + 28, true);
      m[new TextDecoder().decode(b.subarray(p + 46, p + 46 + nl))] = b.subarray(off, off + size);
      p += 46 + nl + dv.getUint16(p + 30, true) + dv.getUint16(p + 32, true);
    }
    const jp = m['images/preview.jpg'], bmp = jp ? await createImageBitmap(new Blob([jp], { type: 'image/jpeg' })) : null;
    let b64 = '';
    if (jp) for (let i = 0; i < jp.length; i += 0x8000) b64 += String.fromCharCode(...jp.subarray(i, i + 0x8000));
    const log = m['logs/session.jsonl'] ? new TextDecoder().decode(m['logs/session.jsonl']).trim().split('\\n') : [];
    const man = JSON.parse(new TextDecoder().decode(m['manifest.json']));
    // privacy by content: the frame's serials (the engine's tags, read in a worker) in no member but raw/
    const tags = (await (await fetch('/api/exif?p=' + encodeURIComponent(bsPath()))).json()) || {};
    const sec = Object.entries(tags).filter(([k, v]) => /serial|owner|gps|artist|copyright|author/i.test(k) && String(v ?? '').trim().length >= 4).map(([, v]) => String(v).trim());
    const leaks = Object.keys(m).filter(n => !n.startsWith('raw/') && sec.some(s => new TextDecoder('latin1').decode(m[n]).includes(s)));
    return { status: r.status, name: r.headers.get('X-Debug-Name'), gaps: r.headers.get('X-Debug-Gaps'), members: Object.keys(m).join(','),
      jpeg: bmp ? bmp.width + 'x' + bmp.height : null, b64: btoa(b64), log: log.length, logOk: log.every(l => { try { JSON.parse(l); return true; } catch { return false; } }),
      manifestGaps: man.gaps, producer: man.producer, secrets: sec.length, leaks };
  })()`);
  ok(dpz.status === 200 && /images\/preview\.jpg/.test(dpz.members) && /logs\/session\.jsonl/.test(dpz.members) && dpz.jpeg && dpz.log > 0 && dpz.logOk,
    `the package holds the preview (${dpz.jpeg}) and the session log (${dpz.log} records): ${dpz.members}; gaps: ${(dpz.manifestGaps || []).join(' / ')}`);
  ok(!(dpz.manifestGaps || []).some(g => /preview\.jpg|session\.jsonl|no build information/.test(g)), 'no gap for the preview, the session log or the build in Chrome');
  ok(dpz.secrets > 0 && !dpz.leaks.length, `no serial, owner or GPS value (${dpz.secrets} of them) in any member but the CR3, the session log and the preview included` + (dpz.leaks.length ? ': found in ' + dpz.leaks.join(', ') : ''));
  if (dpz.b64) writeFileSync(resolve(shots, '2d-debug-preview.jpg'), Buffer.from(dpz.b64, 'base64'));
  const n0 = await C.evaluate('apiLog.length');
  // the Inspector (V): the view of the frame on screen (/api/libview), its layers from one atlas PNG, drawn on the panel's
  // canvas; the Alias Map and the Bayer Denoiser greyed; V again closes it
  await key('v', 'KeyV', 0, 'v');
  const lvd = await until("LV.data && LV.data.region && (LV.bmp.atlas || LV.bmp.crop) ? JSON.stringify({ mode: LV.data.mode, dec: LV.data.dec, layers: LV.data.layers.join(','), atlas: !!LV.data.atlas, head: LV.data.merged ? LV.data.merged.model + ' ' + LV.data.merged.level : 'none: ' + LV.data.merged_why }) : (LV.data && (LV.data.unavailable || LV.data.error) ? 'unavailable: ' + (LV.data.unavailable || LV.data.error) : null)", 30000);
  ok(lvd && !/^unavailable/.test(lvd), 'V opens the Inspector with its layers: ' + lvd);
  const lvc = await C.evaluate(`({ calls: apiLog.slice(${n0}).map(a => a.status + ' ' + a.url.split('?')[0]), px: (() => { const c = document.querySelector('#libview .lvc canvas'); if (!c || !c.width) return 0; const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4 * 97) n += d[i] !== d[0] || d[i + 1] !== d[1]; return n; })(), off: [...document.querySelectorAll('#libview .web-off')].map(e => e.dataset.webOff).sort().join(',') })`);
  ok(lvc.calls.some(u => /^200 \/api\/libview\/atlas/.test(u)) && !lvc.calls.some(u => /^[45]\d\d /.test(u)) && lvc.px > 50, 'the atlas is fetched and drawn (' + lvc.px + ' sampled pixels differ from the background): ' + lvc.calls.join(', '));
  ok(/^Alias Map(,Bayer Denoiser)?$/.test(lvc.off), 'the Alias Map chip (and the Bayer Denoiser where shown) greyed in the Inspector, nothing else: ' + (lvc.off || '(none greyed)'));
  await shot('3b-inspector');
  // the layer chips by mouse (Details > Legacy feature cards): a chip turns on and off, the section stays open and the
  // column keeps its scroll across the re-render; the greyed Alias Map chip answers with its toast
  const mclick = async sel => {
    const r = await C.evaluate(`(e => { if (!e) return null; e.scrollIntoView({ block: 'center' }); const b = e.getBoundingClientRect(); return b.width && b.height && b.top >= 0 && b.bottom <= innerHeight ? { x: b.left + b.width / 2, y: b.top + b.height / 2 } : null; })(document.querySelector(${JSON.stringify(sel)}))`);
    if (!r) return false;
    for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await C.send('Input.dispatchMouseEvent', { type, x: r.x, y: r.y, button: 'left', clickCount: type === 'mouseMoved' ? 0 : 1 });
    await sleep(400); return true;
  };
  const chipSteps = [];
  if (!(await C.evaluate("!!document.querySelector('#libview details.lvdet[open]')"))) await mclick('#libview details.lvdet > summary');
  await mclick('#libview details.lvlegacy > summary');
  chipSteps.push(await C.evaluate("!!document.querySelector('#libview details.lvlegacy[open]')") ? 'legacy open' : 'legacy closed');
  for (const want of [true, false]) {
    const hit = await mclick('#libview [data-lv="lay:tiles"]');
    chipSteps.push((hit ? 'click' : 'no click') + ' -> tiles ' + await C.evaluate('!!LV.lay.tiles') + ', legacy ' + (await C.evaluate("!!document.querySelector('#libview details.lvlegacy[open]')") ? 'open' : 'closed'));
    if (!hit || (await C.evaluate('!!LV.lay.tiles')) !== want) break;
  }
  const aHit = await mclick('#libview [data-lv="lay:alias"]');
  chipSteps.push((aHit ? 'alias click' : 'alias out of reach') + ', toast: ' + await C.evaluate("document.getElementById('toast').textContent"));
  ok(chipSteps.join('; ') === 'legacy open; click -> tiles true, legacy open; click -> tiles false, legacy open; ' + chipSteps[3] && aHit && /Alias Map: not in the browser version yet/.test(chipSteps[3]), 'the layer chips by mouse: ' + chipSteps.join('; '));
  await shot('3c-inspector-chips');
  // the heat of the selected algorithm row (GET /api/libview/heat, field/libheat.py): Box Edges' tiles, Edge Width's dots
  // and RAW Noise's blocks, drawn inside the row's outline
  const heats = [];
  for (const rid of ['afbox', 'edgewidth', 'rawnoise']) {
    const hit = await mclick(`#libview [data-lr="${rid}"]`);
    const h = hit ? await until(`(e => e && !e.busy ? (e.ok ? e.kind + ' ' + (e.rects || e.px || e.blocks || []).length : 'no: ' + e.why) : null)(LH.c.get(lhKey(LR.path, ${JSON.stringify(rid)})))`, 30000) : 'row not clickable';
    heats.push(rid + ' ' + h);
    if (rid === 'afbox') await shot('3d-inspector-heat');
  }
  await key('Escape', 'Escape');
  // every frame of the folder through the route (the Frame Noise chain's slope, fx.a): some RAW Edge Width heat has dots
  const ewAll = await C.evaluate(`Promise.all(S.files.map(n => fetch('/api/libview/heat?p=' + encodeURIComponent(S.dir + '/' + n) + '&row=edgewidth&blind=0').then(r => r.json()))).then(a => a.map(h => h.ok ? h.kind + ' ' + h.px.length : 'no').join(','))`);
  heats.push('edge width over the folder: ' + ewAll);
  ok(/dots [1-9]/.test(ewAll), 'the RAW Edge Width heat draws dots on a frame of the folder: ' + ewAll);
  ok(heats.length === 4 && /^afbox tiles [1-9]/.test(heats[0]) && heats.slice(0, 3).every(h => !/ null|not clickable/.test(h) && (!/ no: /.test(h) || /^edgewidth no: the frame has no usable noise slope$/.test(h))), 'the algorithm rows draw their heat: ' + heats.join('; '));
  await key('v', 'KeyV', 0, 'v');
  ok(!!(await until('!LV.on', 3000)), 'V again closes the Inspector');
  await key('o', 'KeyO', 0, 'o');
  await sleep(1000);
  const bad = await C.evaluate(`apiLog.slice(${n0}).filter(a => a.status >= 400).map(a => a.status + ' ' + a.url.split('?')[0])`);
  ok(!bad.length, 'Settings opens with no failed request' + (bad.length ? ': ' + bad.join(', ') : ''));
  const tko = await until("(b => b.length && b.every(e => e.classList.contains('web-off')) ? b.length : 0)([...document.querySelectorAll('[data-tkon]')])", 3000);
  ok(!!tko, 'the Burst tracker switches in Settings are greyed: ' + tko);
  // native only (owner, 2026-12-19): Follow: Registered and Burst Registration; Performance keeps the count only
  const vis = s => `[...document.querySelectorAll('${s}')].filter(e => e.getClientRects().length).length`;
  const hid = await C.evaluate(`[${vis('[data-ft="reg"]')}, ${vis('#lt-lineup')}, ${vis('#t-lineup')}, ${vis('[data-wkauto]')}, ${vis('[data-wkm]')}].join(',')`);
  ok(hid === '0,0,0,0,0', 'Registered (Follow target, buttons), Auto workers and Measure are hidden: ' + hid);
  // Rating tools (ratings.js): the Settings switch turns them on
  const rt0 = await C.evaluate('apiLog.length');
  await C.evaluate(`(b => b && !b.classList.contains('web-off') && (b.click(), true))(document.querySelector('[data-rt]'))`);
  ok(await until(`RT.on && apiLog.slice(${rt0}).some(a => a.url === '/api/ratetools' && a.method === 'POST' && a.status === 200)`, 5000), 'the Rating tools switch turns them on (POST /api/ratetools 200)');
  const wk0 = await C.evaluate('apiLog.length');
  const wkv = await C.evaluate(`(s => { if (!s || s.disabled) return 'disabled'; s.value = '2'; s.dispatchEvent(new Event('input', { bubbles: true })); s.dispatchEvent(new Event('change', { bubbles: true })); s.dispatchEvent(new PointerEvent('pointerup', { bubbles: true })); return 'set'; })(document.getElementById('wkn'))`);
  await sleep(1200);
  const wkp = await C.evaluate(`apiLog.slice(${wk0}).filter(a => a.url.startsWith('/api/workers') && a.method === 'POST').map(a => a.status)`);
  ok(wkv === 'set' && wkp.length && wkp.every(s => s === 200), 'the Analysis workers slider sets the pool: ' + wkv + ' ' + JSON.stringify(wkp));
  await shot('4-settings');
  await key('Escape', 'Escape');
  const g0 = await C.evaluate('apiLog.length');
  await key('G', 'KeyG', 8, 'G'); // Shift+G, Follow: Registered: native only, swallowed without a note
  await sleep(600);
  const gq = await C.evaluate(`({ calls: apiLog.slice(${g0}).map(a => a.url.split('?')[0]), toast: [...document.querySelectorAll('.toast, #toast')].map(t => t.textContent).join(' | ') })`);
  ok(!gq.calls.some(u => u.startsWith('/api/lineup')) && !/Registered/.test(gq.toast), 'Shift+G does nothing: ' + JSON.stringify(gq.calls));
  // a rating: 1 rates the frame on screen Sharp, Delete clears it, 1 again keeps it for the reload below
  const rf = await C.evaluate('curFrame() && curFrame().file'), rq = `fetch('/api/ratings?d=' + encodeURIComponent(S.dir)).then(r => r.json())`;
  const r0 = await C.evaluate('apiLog.length');
  await key('1', 'Digit1', 0, '1');
  ok(await until(`apiLog.slice(${r0}).some(a => a.url === '/api/rate' && a.status === 200)`, 5000) && (await C.evaluate(rq))[rf]?.grade === 'sharp', 'key 1 rates ' + rf + ' Sharp: ' + JSON.stringify((await C.evaluate(rq))[rf] || null).slice(0, 120));
  const bs = await C.evaluate(`magpieWeb.backend.ratings.cur.rows().then(rs => { const r = rs.filter(x => x.file === ${JSON.stringify(rf)}).pop() || {}; return JSON.stringify({ lim: r.bs_limits, pitch: r.bs_pitch_um, ref: r.bs_ref, src: r.bs_fd_src }); })`).catch(e => 'failed: ' + e.message);
  ok(/"lim":"1\.5;3;6","pitch":"\d/.test(bs) && /"ref":"(crop|pattern):/.test(bs), 'the rating row carries the Blur scale columns (SCALE.record): ' + bs);
  if ((await C.evaluate('curFrame() && curFrame().file')) !== rf) await key('ArrowLeft', 'ArrowLeft'); // 1 moved on to the next frame
  await until(`curFrame() && curFrame().file === ${JSON.stringify(rf)}`, 3000);
  const r1 = await C.evaluate('apiLog.length');
  await key('Delete', 'Delete');
  ok(await until(`apiLog.slice(${r1}).some(a => a.url === '/api/rate' && a.status === 200)`, 5000) && !(rf in (await C.evaluate(rq))), 'Delete clears the rating of ' + rf + ' (frame on screen: ' + await C.evaluate('curFrame() && curFrame().file') + ')');
  await key('1', 'Digit1', 0, '1');
  await until(`(${rq}).then(j => j[${JSON.stringify(rf)}])`, 5000);
  // Blur scale (R): four swatches with the matched noise of the frame on screen (n= in their URLs); Settings, Reference
  // noise: Clean drops the noise (other pictures, no n=), Matched brings it back
  const b0 = await C.evaluate('apiLog.length');
  const sws = "(a => a.length === 4 && a.every(i => i.complete && i.naturalWidth > 0) ? a.map(i => i.getAttribute('src')) : null)([...document.querySelectorAll('#bscale.on .sws img')])";
  await key('r', 'KeyR', 0, 'r');
  const m1 = await until(sws, 60000, 300);
  ok(m1 && m1.every(u => /[?&]n=/.test(u)), 'R opens the Blur scale: four swatches matched to the noise of the frame on screen' + (m1 ? '' : ': ' + await C.evaluate("document.getElementById('bscale').className + ' / ' + document.getElementById('bscale').textContent.slice(0, 160)")));
  await shot('5-blurscale');
  const bnoise = async v => { await key('o', 'KeyO', 0, 'o'); await until(`document.querySelector('[data-bnoise="${v}"]')`, 3000); await C.evaluate(`document.querySelector('[data-bnoise="${v}"]').click(), true`); await sleep(400); await key('Escape', 'Escape'); };
  await bnoise('clean');
  const c1 = await until(`(a => a && a.every(u => !/[?&]n=/.test(u)) ? a : null)(${sws})`, 60000, 300);
  const differ = m1 && c1 ? await C.evaluate(`Promise.all(${JSON.stringify([m1[1], c1[1]])}.map(u => fetch(u).then(r => r.arrayBuffer()))).then(([a, b]) => { a = new Uint8Array(a), b = new Uint8Array(b); return a.length !== b.length || a.some((v, i) => v !== b[i]); })`) : false;
  ok(c1 && differ, 'Reference noise: Clean gives the clean swatches (no n=, another picture than the matched one)');
  await bnoise('matched');
  ok(await until(`(a => a && a.every(u => /[?&]n=/.test(u)) ? 1 : 0)(${sws})`, 60000, 300), 'Reference noise: Matched brings the noise back');
  const bbad = await C.evaluate(`apiLog.slice(${b0}).filter(a => a.url.startsWith('/api/scale') && a.status >= 400).map(a => a.status + ' ' + a.url.slice(0, 120))`);
  ok(!bbad.length, 'no failed Blur scale request' + (bbad.length ? ': ' + bbad.join(', ') : ''));
  await key('r', 'KeyR', 0, 'r');
  ok(await until("!document.getElementById('bscale').classList.contains('on')", 3000), 'R hides the Blur scale');
  // Copy to folder (cull.js): C opens the dialog, B the folder dialog (a stand-in handing out a folder of the browser's
  // private storage), the copy lands there; C C copies the next frame into the last used folder
  await C.evaluate(`(async () => { const d = await navigator.storage.getDirectory(); try { await d.removeEntry('pc-copy', { recursive: true }); } catch { }
    const t = await d.getDirectoryHandle('pc-copy', { create: true }); window.showDirectoryPicker = async () => t; window.__pcCopy = t; return true; })()`);
  const has = n => `(async () => { for await (const k of __pcCopy.keys()) if (k === ${JSON.stringify(n)}) return (await (await __pcCopy.getFileHandle(k)).getFile()).size; return 0; })()`;
  const cf = await C.evaluate('curFrame().file'), c0 = await C.evaluate('apiLog.length');
  await key('c', 'KeyC', 0, 'c');
  ok(await until("document.getElementById('cull').classList.contains('open')", 3000), 'C opens the Copy to folder dialog: ' + await C.evaluate("document.getElementById('cull-title').textContent + ' / ' + document.getElementById('cull-new').placeholder"));
  await until('CU.info !== null', 5000); // the folder list loaded
  if (await C.evaluate("document.activeElement === document.getElementById('cull-new')")) await key('Tab', 'Tab'); // an empty list puts the focus in the new-folder field (as native): Tab leaves it
  const ae = await C.evaluate("document.activeElement && (document.activeElement.id || document.activeElement.tagName)");
  await key('b', 'KeyB', 0, 'b');
  const sz = await until(has(cf), 30000, 300);
  if (!sz) console.log('     copy debug: ' + await C.evaluate(`JSON.stringify({ api: apiLog.slice(${c0}).map(a => a.method + ' ' + a.status + ' ' + a.url), msg: document.getElementById('cull-msg').textContent, focus: ${JSON.stringify(String(ae))}, val: document.getElementById('cull-new').value, cu: { open: CU.open, busy: CU.busy, local: CU.info && CU.info.local, n: CU.folders.length }, pick: typeof window.showDirectoryPicker })`).catch(e => 'eval failed: ' + e.message));
  ok(sz > 0 && sz === await C.evaluate(`magpieWeb.backend.fileOf(S.dir + '/' + ${JSON.stringify(cf)}).then(x => x.f.size)`) && !(await C.evaluate("document.getElementById('cull').classList.contains('open')")), 'B: the folder chosen, ' + cf + ' copied into it (' + sz + ' bytes), the dialog closed; toast: ' + await C.evaluate("document.getElementById('toast').textContent"));
  await key('ArrowRight', 'ArrowRight');
  const cf2 = await C.evaluate('curFrame().file');
  await key('c', 'KeyC', 0, 'c');
  await key('c', 'KeyC', 0, 'c');
  ok(cf2 !== cf && (await until(has(cf2), 30000, 300)) > 0 && !(await C.evaluate("document.getElementById('cull').classList.contains('open')")), 'C C copies ' + cf2 + ' into the last used folder without the dialog');
  const marks = await C.evaluate(`fetch('/api/culls?d=' + encodeURIComponent(S.dir)).then(r => r.json()).then(j => JSON.stringify(j.files))`);
  ok(marks === JSON.stringify(Object.fromEntries([[cf, ['pc-copy']], [cf2, ['pc-copy']]].sort())), 'copy marks of both frames: ' + marks);
  const cbad = await C.evaluate(`apiLog.slice(${c0}).filter(a => a.url.startsWith('/api/cull') && a.status >= 400).map(a => a.status + ' ' + a.url)`);
  ok(!cbad.length, 'no failed copy request' + (cbad.length ? ': ' + cbad.join(', ') : ''));
  await C.evaluate("navigator.storage.getDirectory().then(d => d.removeEntry('pc-copy', { recursive: true })).then(() => true, () => false)");
  // the ratings file in a real folder handle (the Origin Private File System as the Magpie folder): the append path
  const opfs = await C.evaluate(`(async () => { const m = await import(new URL('web/app/ratings.js', document.baseURI).href), d = await navigator.storage.getDirectory();
    try { await d.removeEntry(m.FILE); } catch { }
    const c = new m.CsvRatings(d); await c.append([{ path: '/x/a.CR3', file: 'a.CR3', rating: 'sharp' }]); await c.append([{ path: '/x/b.CR3', file: 'b.CR3', rating: 'soft, "very"' }]);
    const t = await c.text(), rows = await c.rows(); await d.removeEntry(m.FILE);
    return JSON.stringify({ lines: t.split('\\r\\n').length - 1, head: t.startsWith('t,path,dir,file,rating,'), rows: rows.map(r => r.path + ' ' + r.rating) }); })()`).catch(e => 'failed: ' + e.message);
  ok(opfs === JSON.stringify({ lines: 3, head: true, rows: ['/x/a.CR3 sharp', '/x/b.CR3 soft, "very"'] }), 'web-ratings.csv in a real folder handle: header, two appends, read back: ' + opfs);
  // a hard reload loads the page without the Service Worker; the page must take it back and start
  await C.send('Page.reload', { ignoreCache: true });
  await sleep(300);
  ok(await until('!!(window.magpieWeb && typeof openDir === "function" && navigator.serviceWorker.controller)', 15000), 'page starts again after a hard reload');
  const tr = await C.evaluate('fetch("/api/tree").then(r => r.json()).then(j => Array.isArray(j.dirs))').catch(() => false);
  ok(tr, '/api answers after the hard reload');
  // the same files opened again: the pick is back; a file of another size or date would not get it
  const r2 = await C.send('DOM.getDocument');
  await C.evaluate(`(() => { const i = document.createElement('input'); i.type = 'file'; i.multiple = true; i.id = 'pc-files'; i.style.display = 'none'; document.body.append(i); return true; })()`);
  const n2 = (await C.send('DOM.querySelector', { nodeId: r2.root.nodeId, selector: '#pc-files' })).nodeId;
  await C.send('DOM.setFileInputFiles', { nodeId: n2, files });
  const dir2 = await C.evaluate(`magpieWeb.addFiles(document.getElementById('pc-files').files, ${JSON.stringify(name)})`);
  // the engine's first-pass jobs from here on: none, the rows come from this browser's store (rowcache.js)
  await C.evaluate(`(() => { window.metaJobs = 0; const e = magpieWeb.backend.engine, run = e.run.bind(e);
    e.run = (op, f, o) => { if (op === 'meta' && o && o.frame) metaJobs++; return run(op, f, o); }; return true; })()`);
  const t3 = Date.now(), again = await folderOf(dir2), ms3 = Date.now() - t3;
  const stored = await C.evaluate(`magpieWeb.backend.folders.get(${JSON.stringify(dir2)}).stored`);
  ok(again === first && stored === files.length && (await C.evaluate('metaJobs')) === 0, `after the reload the folder comes from the stored rows: ${stored} rows, ${await C.evaluate('metaJobs')} engine jobs, reply ${again === first ? 'equal to' : 'NOT equal to'} the first pass (${ms3} ms)`);
  const mk = await C.evaluate(`fetch('/api/marks?d=' + encodeURIComponent(${JSON.stringify(dir2)})).then(r => r.json())`);
  ok(dir2 === dir && mk.marks && mk.marks[f0] && mk.marks[f0].pick && Object.keys(mk.marks).length === 1, 'pick kept after the reload on the same files: ' + JSON.stringify(mk.marks));
  const rk = await C.evaluate(`Promise.all([fetch('/api/ratetools').then(r => r.json()), fetch('/api/ratings?d=' + encodeURIComponent(${JSON.stringify(dir2)})).then(r => r.json())]).then(([t, r]) => JSON.stringify({ on: t.on, setting: t.setting, rated: t.rated, files: Object.entries(r).map(([k, v]) => k + ' ' + v.grade) }))`);
  ok(rk === JSON.stringify({ on: true, setting: true, rated: 1, files: [rf + ' sharp'] }), 'Rating tools and the rating kept after the reload: ' + rk);
  // a Magpie folder chosen (the Origin Private File System's folder as one): the rating moves into its web-ratings.csv
  // with the marks, and back into this browser when the folder is left
  const mv = await C.evaluate(`(async () => { const st = await import(new URL('web/app/store.js', document.baseURI).href), rm = await import(new URL('web/app/ratings.js', document.baseURI).href);
    const sw = magpieWeb.backend.store, home = sw.cur, d = await navigator.storage.getDirectory(), q = () => fetch('/api/ratings?d=' + encodeURIComponent(${JSON.stringify(dir2)})).then(r => r.json());
    for (const f of [rm.FILE, st.FolderStore.FILE]) try { await d.removeEntry(f); } catch { }
    await sw.use(await st.FolderStore.open(d));
    const inFolder = (await new rm.CsvRatings(d).rows()).map(r => r.file + ' ' + r.rating), shown = Object.keys(await q()), kind = magpieWeb.backend.ratings.kind;
    await sw.use(home);
    const back = Object.keys(await q()), kind2 = magpieWeb.backend.ratings.kind;
    for (const f of [rm.FILE, st.FolderStore.FILE]) try { await d.removeEntry(f); } catch { }
    return JSON.stringify({ kind, inFolder, shown, kind2, back }); })()`).catch(e => 'failed: ' + e.message);
  ok(mv === JSON.stringify({ kind: 'folder', inFolder: [rf + ' sharp'], shown: [rf], kind2: 'browser', back: [rf] }), 'a Magpie folder takes the rating into web-ratings.csv and gives it back when left: ' + mv);
  await C.evaluate(`fetch('/api/marks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ d: ${JSON.stringify(dir2)}, name: ${JSON.stringify(f0)}, pick: false }) }).then(r => r.status)`);
  // the real button path with files: Open folder (upload, stubbed to hand over the test files) opens them in the Library
  const viaBtn = await C.evaluate(`(async () => { const files = document.getElementById('pc-files').files, click = HTMLInputElement.prototype.click;
    HTMLInputElement.prototype.click = function () { if (this.webkitdirectory) { Object.defineProperty(this, 'files', { value: files }); setTimeout(() => this.onchange()); } else click.call(this); };
    try { magpieWeb.openFolder('upload'); await new Promise(r => setTimeout(r, 200)); } finally { HTMLInputElement.prototype.click = click; } return true; })()`);
  // (the reload's addFiles above holds '/Photos', so this second source of the same folder is '/Photos (2)'; marks
  // follow the folder's base name, sources.js)
  ok(viaBtn && await until(`S.dir === '/Photos (2)' && S.frames.size === ${files.length}`, 60000), 'Open folder via Upload with files opens them in the Library: ' + await C.evaluate('S.dir + " " + S.frames.size'));
  // Settings, Caches: the stored rows are listed, and Reset of Focus results drops them; the folder is analysed again
  const ch = await C.evaluate("fetch('/api/caches').then(r => r.json())");
  const foc = (ch.sections || []).find(s => s.id === 'focus');
  ok(foc && foc.entries.startsWith(`${files.length} frames saved`), 'Caches lists the stored rows: ' + (foc ? foc.entries : JSON.stringify(ch)));
  const rs = await C.evaluate("(metaJobs = 0, fetch('/api/caches/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: 'focus', d: S.dir }) }).then(r => r.json()))");
  const foc2 = (rs.sections || []).find(s => s.id === 'focus');
  ok(rs.ok && foc2 && foc2.entries.startsWith('0 frames saved'), 'Reset of Focus results: ' + rs.msg + ' / ' + (foc2 ? foc2.entries : ''));
  // (the page asks for its folder's status meanwhile, which starts the new pass at once)
  const after = await folderOf('/Photos (2)');
  await key('o', 'KeyO', 0, 'o');
  await sleep(500);
  await C.evaluate("([...document.querySelectorAll('#settings *')].find(e => e.children.length <= 1 && /^\\W*Caches\\s*$/.test(e.textContent)) || {}).click?.(), true");
  await sleep(800); await shot('5-caches');
  // the page's own Reset button with Settings open: once the new pass ends, the open panel shows the saved frames again
  // (woodpecker-6: it kept the counts of the moment of the reset)
  await C.evaluate("(metaJobs = 0, window.confirm = () => true, document.querySelector('#settings button[data-cache=\"focus\"]').click(), true)");
  const zero = await until("document.getElementById('settings').innerText.includes(' 0 frames saved') || /^0 frames saved/m.test(document.getElementById('settings').innerText)", 20000, 20);
  ok(!!zero, 'Reset in Settings: the open Caches panel shows 0 frames saved at once');
  const panel = await until(`(t => t.includes('${files.length} frames saved') ? t.match(/\\d+ frames saved[^·\\n]*/)[0] : null)(document.getElementById('settings').innerText)`, 60000, 200);
  ok(!!panel, 'after Reset in Settings the open Caches panel follows the new pass: ' + (panel || await C.evaluate("(document.getElementById('settings').innerText.match(/\\d+ frames saved[^·\\n]*/) || ['none'])[0]")));
  await key('Escape', 'Escape');
  ok(!!after && (await C.evaluate('metaJobs')) === files.length, `after the reset the folder is analysed again: ${await C.evaluate('metaJobs')} engine jobs`);
  // the session log (sessionlog.js): the page's records reach this browser's log; its page reads them and exports them
  await sleep(2500); // the page posts its records every 2 s
  const sl = await C.evaluate("Promise.all([fetch('/api/sessionlogs').then(r => r.json()), fetch('/api/sessionlog').then(r => r.json())]).then(([a, b]) => ({ cur: a.current, n: a.files.length, kinds: [...new Set(b.records.map(r => r.src + ':' + r.kind))].slice(0, 12), recs: b.records.length }))");
  ok(sl.cur && sl.recs > 1 && sl.kinds.includes('server:startup') && sl.kinds.some(k => k.startsWith('client:')), 'the session log holds this load: ' + JSON.stringify(sl));
  const lp = await C.evaluate("document.querySelector('[data-logpage]') ? 'button' : 'no button'");
  await C.send('Page.navigate', { url: `http://127.0.0.1:${port}/magpie/log.html` });
  const rowsN = await until("document.querySelectorAll('#rows tr').length", 15000);
  const lpg = await C.evaluate("({ file: document.getElementById('file').value, exp: !!document.getElementById('web-export'), info: document.getElementById('info').textContent })");
  ok(rowsN > 1 && lpg.exp && lpg.file === sl.cur, `the log page shows this session (${rowsN} rows, ${lpg.info}) with Export (Settings link: ${lp})`);
  await shot('6-log');
} finally {
  for (const p of problems) console.log('     ' + p);
  ok(!problems.length, problems.length + ' page errors');
  C.close();
  srv.kill('SIGINT');
}
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
