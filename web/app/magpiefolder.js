// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/magpiefolder.js - the Magpie folder (where the browser version keeps picks; owner picks in
// notes/2026-12-07-browser-port-spike.md sections 10 and 11) and the folders it remembers:
//   - restore(): at start, the folders remembered in IndexedDB (photo folders opened with folder access or dropped,
//     and the Magpie folder) that the browser still allows are opened again; the others wait for the reconnect sheet
//   - the top-bar chip "Magpie folder" beside the activity area, with a status dot: green a folder, amber a folder
//     to reconnect, grey this browser. Its menu: choose or change the folder, keep picks in this browser, export and
//     import picks (every browser)
//   - the reconnect sheet: the remembered folders with ticks; Reconnect asks the browser once for each ticked one
//   - step 2 of the welcome card, after the first photos are open: choose a Magpie folder or keep picks in this browser
// Photo folders are opened for reading only; the Magpie folder is the only folder the browser version writes to.
import { HandleSource } from './sources.js';
import { FolderStore, FORMAT, idbReq, mergeInto } from './store.js';

const DECIDED = 'magpie-web-mf'; // localStorage: 'folder' or 'browser' once step 2 was answered
const canFs = () => typeof window.showDirectoryPicker === 'function';
const MODE = { photos: 'read', magpie: 'readwrite' };
const toast = (m, bad) => window.toast && window.toast(m, bad);

// remembered folders: IndexedDB 'handles', key -> {kind: 'photos' | 'magpie', name, handle, at}
export async function remembered(db) {
  const [ks, vs] = await Promise.all([idbReq(db, 'handles', 'readonly', s => s.getAllKeys()), idbReq(db, 'handles', 'readonly', s => s.getAll())]);
  return ks.map((key, i) => ({ key, ...vs[i] })).sort((a, b) => b.at - a.at);
}
export async function remember(db, kind, handle) {
  for (const r of await remembered(db)) if (r.kind === kind && (kind === 'magpie' || (await r.handle.isSameEntry(handle).catch(() => false)))) await forget(db, r.key);
  const photos = (await remembered(db)).filter(r => r.kind === 'photos');
  for (const r of photos.slice(11)) await forget(db, r.key); // at most 12 photo folders
  const key = kind + ':' + Date.now() + ':' + Math.random().toString(36).slice(2, 8);
  await idbReq(db, 'handles', 'readwrite', s => s.put({ kind, name: handle.name, handle, at: Date.now() }, key));
}
export const forget = (db, key) => idbReq(db, 'handles', 'readwrite', s => s.delete(key));

// a folder can be allowed and still gone (an unplugged drive, a deleted folder)
const reachable = async h => { try { for await (const _ of h.keys()) break; return true; } catch { return false; } };
const perm = async (h, kind) => { try { return await h.queryPermission({ mode: MODE[kind] }); } catch { return 'denied'; } };

// at start: open what the browser still allows -> {photos: [page paths], pending: [remembered]}
export async function restore({ db, stores, sources }) {
  const out = { photos: [], pending: [] };
  let list = [];
  try { list = (await remembered(db)).filter(r => r.kind !== 'copy'); } catch { return out; } // copy folders: asked at a copy (cull.js)
  for (const r of list) {
    if ((await perm(r.handle, r.kind)) !== 'granted') { out.pending.push(r); continue; }
    if (!(await reachable(r.handle))) { out.pending.push({ ...r, gone: true }); continue; }
    try {
      if (r.kind === 'photos') out.photos.push(sources.add(new HandleSource(r.handle)).path);
      else await stores.use(await FolderStore.open(r.handle));
    } catch (e) { out.pending.push(r); }
  }
  return out;
}

const css = `
#web-mf{display:inline-flex;align-items:center;gap:6px;margin-right:6px;white-space:nowrap}
#web-mf .dot{width:8px;height:8px;border-radius:50%;background:#888}
#web-mf.folder .dot{background:#3fb950}#web-mf.pending .dot{background:#d29922}
#web-mf .val{opacity:.75;max-width:180px;overflow:hidden;text-overflow:ellipsis}
.web-menu .note{padding:4px 10px;opacity:.7;font-size:12px;max-width:260px;white-space:normal}
#web-step2{position:absolute;inset:0;display:grid;place-items:start center;padding-top:8vh;z-index:6;pointer-events:none}
#web-step2[hidden],#web-reconnect[hidden]{display:none}
#web-step2 .card,#web-reconnect .card{pointer-events:auto;width:min(520px,90%);background:var(--panel,#2b2c30);border:1px solid var(--edge,#3c3d42);border-radius:8px;padding:18px 20px;box-shadow:0 8px 30px rgba(0,0,0,.4)}
#web-step2 h2,#web-reconnect h2{margin:0 0 10px;font-size:16px}
#web-step2 p,#web-reconnect p{opacity:.8;margin:0 0 12px}
.web-step{font-size:11px;opacity:.6;margin:0 0 4px;text-transform:uppercase;letter-spacing:.04em}
#web-reconnect{position:fixed;inset:0;display:grid;place-items:start center;padding-top:12vh;z-index:50;background:rgba(0,0,0,.45)}
#web-reconnect ul{list-style:none;margin:0 0 14px;padding:0}
#web-reconnect li{display:flex;align-items:center;gap:8px;padding:5px 0;border-bottom:1px solid var(--edge,#3c3d42)}
#web-reconnect li .k{opacity:.6;font-size:12px;margin-left:auto}
#web-reconnect li .x{padding:0 6px}
`;

export function setupMagpieFolder({ db, stores, idb, sources, pending, opened }) {
  const st = document.createElement('style');
  st.textContent = css;
  document.head.append(st);
  let waiting = pending.slice(); // remembered folders the browser has not allowed yet
  const photoHandles = () => sources.list().filter(s => s.kind === 'handle').map(s => s.handle);

  // the chip
  const chip = document.createElement('button');
  chip.id = 'web-mf';
  chip.innerHTML = '<span class="dot"></span><span class="lbl">Magpie folder</span><span class="val"></span>';
  const anchor = document.getElementById('tb-loading');
  if (anchor) anchor.before(chip); else document.body.append(chip);
  const render = () => {
    const wait = waiting.find(r => r.kind === 'magpie');
    chip.className = stores.kind === 'folder' ? 'folder' : wait ? 'pending' : 'browser';
    chip.querySelector('.val').textContent = stores.kind === 'folder' ? stores.cur.name : wait ? wait.name + ' (reconnect)' : 'In this browser';
    chip.title = (stores.kind === 'folder' ? 'Picks are kept in the folder ' + stores.cur.name + ' (file ' + FolderStore.FILE + ').'
      : wait ? 'The Magpie folder ' + wait.name + ' needs your OK again; picks go to this browser until then.'
        : 'Picks are kept in this browser.') + ' Click to change, export or import picks. No hotkey';
  };
  render();

  const menu = items => {
    document.querySelectorAll('.web-menu').forEach(m => m.remove());
    const m = document.createElement('div');
    m.className = 'web-menu';
    const r = chip.getBoundingClientRect();
    m.style.top = r.bottom + 2 + 'px'; m.style.right = Math.max(4, innerWidth - r.right) + 'px';
    for (const it of items) {
      if (it.note) { const n = document.createElement('div'); n.className = 'note'; n.textContent = it.note; m.append(n); continue; }
      const b = document.createElement('button');
      b.textContent = it.label; b.title = it.tip + ' No hotkey';
      b.onclick = () => { m.remove(); it.run(); };
      m.append(b);
    }
    document.body.append(m);
    setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }));
  };
  chip.onclick = e => {
    e.stopPropagation();
    const wait = waiting.find(r => r.kind === 'magpie'), items = [];
    if (canFs()) {
      if (wait) items.push({ label: 'Reconnect ' + wait.name, tip: 'Ask the browser again for the Magpie folder ' + wait.name + '.', run: () => reconnect([wait]) });
      items.push({ label: stores.kind === 'folder' ? 'Change Magpie folder\u{2026}' : 'Choose Magpie folder\u{2026}', tip: 'Keep picks in a folder on this computer: they stay when this browser\u{2019}s data is cleared, and another browser can use the same folder.', run: choose });
      if (stores.kind === 'folder' || wait) items.push({ label: 'Keep picks in this browser', tip: 'Stop using the Magpie folder; the picks come along. The folder and its file stay as they are.', run: toBrowser });
      if (waiting.length) items.push({ label: 'Reconnect folders\u{2026}', tip: 'The remembered folders the browser has not allowed again yet (' + waiting.map(r => r.name).join(', ') + ').', run: showSheet });
    } else items.push({ note: 'Picks are kept in this browser. A Magpie folder needs Chrome or Edge.' });
    items.push({ label: 'Export picks\u{2026}', tip: 'Save all picks, rejects and heroes as a file (' + FORMAT + ').', run: exportPicks });
    items.push({ label: 'Import picks\u{2026}', tip: 'Add the picks of an exported file; they replace marks of the same files.', run: importPicks });
    menu(items);
  };

  async function choose() {
    let h;
    try { h = await window.showDirectoryPicker({ id: 'magpie-folder', mode: 'readwrite', startIn: 'documents' }); } catch (e) {
      if (!(e && e.name === 'AbortError')) toast('Could not open that folder: ' + ((e && e.message) || e), true);
      return false;
    }
    // never write into a photo folder: not the same, not inside one, not one that holds one (open or remembered)
    const photos = [...photoHandles(), ...(await remembered(db)).filter(r => r.kind === 'photos').map(r => r.handle)];
    for (const p of photos) if ((await p.resolve(h).catch(() => null)) || (await h.resolve(p).catch(() => null))) return toast('That folder is, holds or sits inside a photo folder. Choose another folder for Magpie\u{2019}s files.', true), false;
    for await (const [n, e] of h.entries()) if (e.kind === 'file' && /\.cr3$/i.test(n)) return toast('That folder holds CR3 files. Choose another folder for Magpie\u{2019}s files.', true), false;
    try {
      await stores.use(await FolderStore.open(h));
    } catch (e) { toast('Could not use that folder: ' + ((e && e.message) || e), true); return false; }
    await remember(db, 'magpie', h);
    waiting = waiting.filter(r => r.kind !== 'magpie');
    localStorage.setItem(DECIDED, 'folder');
    render(); hideStep2(); await refreshMarks();
    toast('Picks are kept in the Magpie folder ' + h.name);
    return true;
  }
  async function toBrowser() {
    await stores.use(idb);
    for (const r of await remembered(db)) if (r.kind === 'magpie') await forget(db, r.key);
    waiting = waiting.filter(r => r.kind !== 'magpie');
    localStorage.setItem(DECIDED, 'browser');
    render(); hideStep2(); await refreshMarks();
    toast('Picks are kept in this browser');
  }
  async function exportPicks() {
    const blob = new Blob([JSON.stringify({ format: FORMAT, folders: await stores.all() }, null, 1)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'magpie-picks.json';
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }
  function importPicks() {
    const i = document.createElement('input');
    i.type = 'file'; i.accept = '.json,application/json';
    i.onchange = async () => {
      try {
        const t = JSON.parse(await i.files[0].text());
        if (!t || t.format !== FORMAT) throw new Error('not a Magpie picks file');
        const n = await mergeInto(stores, t.folders, true);
        await refreshMarks();
        toast(n + ' marks imported');
      } catch (e) { toast('Import failed: ' + ((e && e.message) || e), true); }
    };
    i.click();
  }

  // the reconnect sheet
  const sheet = document.createElement('div');
  sheet.id = 'web-reconnect'; sheet.hidden = true;
  document.body.append(sheet);
  // the page's marks of the open folder again, after the store changed (a switch, an import, a reconnect)
  async function refreshMarks() {
    if (!(typeof S === 'object' && S && S.dir && typeof marksLoad === 'function')) return;
    const d = S.dir;
    try {
      const j = await (await fetch('/api/marks?d=' + encodeURIComponent(d))).json();
      if (S.dir !== d) return;
      MK.m[d] = {}; MK.h[d] = [];
      await marksLoad(d, j.marks);
      if (S.view && S.view.length) marksTouched(S.view.map(f => f.file));
    } catch { /* the page shows the old marks until the folder is opened again */ }
  }
  async function reconnect(list) {
    const got = [], no = [];
    for (const r of list) {
      // one browser question per folder, and none for a folder it already allows
      let p = await perm(r.handle, r.kind);
      if (p !== 'granted') { try { p = await r.handle.requestPermission({ mode: MODE[r.kind] }); } catch { p = 'denied'; } }
      if (p !== 'granted') { no.push(r.name + ' (not allowed)'); continue; }
      if (!(await reachable(r.handle))) { no.push(r.name + ' (not found: unplugged or moved?)'); continue; }
      try {
        if (r.kind === 'photos') got.push(sources.add(new HandleSource(r.handle)).path);
        else await stores.use(await FolderStore.open(r.handle));
        waiting = waiting.filter(x => x !== r);
      } catch (e) { toast('Could not open ' + r.name + ': ' + ((e && e.message) || e), true); }
    }
    render();
    if (no.length) toast('Not reconnected: ' + no.join(', ') + '. The Magpie folder button lists them again.', true);
    if (!waiting.some(r => r.kind === 'magpie')) await refreshMarks();
    if (got.length) await opened(got[0]);
    return got;
  }
  function showSheet() {
    if (!waiting.length) return;
    sheet.innerHTML = '<div class="card"><h2>Reconnect your folders</h2><p>The browser asks again for each folder after a restart.</p><ul></ul><div class="btns"><button class="web-primary go">Reconnect</button> <button class="later">Not now</button></div></div>';
    const ul = sheet.querySelector('ul');
    for (const r of waiting) {
      const li = document.createElement('li');
      li.innerHTML = '<label><input type="checkbox" checked> <span class="n"></span></label><span class="k"></span><button class="x" title="Forget this folder. No hotkey">\u{00d7}</button>';
      li.querySelector('.n').textContent = r.name;
      li.querySelector('.k').textContent = (r.kind === 'magpie' ? 'Magpie folder' : 'Photos') + (r.gone ? ' (not found)' : '');
      li.querySelector('.x').onclick = async () => { await forget(db, r.key); waiting = waiting.filter(x => x !== r); li.remove(); render(); if (!waiting.length) sheet.hidden = true; };
      li.r = r;
      ul.append(li);
    }
    sheet.querySelector('.go').onclick = async () => {
      const ticked = [...ul.children].filter(li => li.querySelector('input').checked).map(li => li.r);
      sheet.hidden = true;
      await reconnect(ticked);
    };
    sheet.querySelector('.go').title = 'Ask the browser again for each ticked folder. No hotkey';
    sheet.querySelector('.later').title = 'Close; the Magpie folder button in the top bar offers this again. No hotkey';
    sheet.querySelector('.later').onclick = () => { sheet.hidden = true; };
    sheet.hidden = false;
  }
  if (canFs()) showSheet();

  // step 2 of the welcome card
  const main = document.getElementById('main');
  const step2 = document.createElement('div');
  step2.id = 'web-step2'; step2.hidden = true;
  (main || document.body).append(step2);
  function hideStep2() { step2.hidden = true; }
  const welcome = document.querySelector('#web-welcome .card');
  if (welcome && !localStorage.getItem(DECIDED) && stores.kind !== 'folder') welcome.insertAdjacentHTML('afterbegin', '<div class="web-step">Step 1 of 2</div>');
  function maybeStep2() {
    if (localStorage.getItem(DECIDED) || stores.kind === 'folder' || waiting.some(r => r.kind === 'magpie')) return;
    step2.innerHTML = canFs()
      ? '<div class="card"><div class="web-step">Step 2 of 2</div><h2>Where to keep your picks</h2><p>Choose a Magpie folder on this computer for your picks, or keep them in this browser for now.</p><div class="btns"><button class="web-primary go">Choose Magpie folder\u{2026}</button> <button class="later">Keep in this browser for now</button></div></div>'
      : '<div class="card"><div class="web-step">Step 2 of 2</div><h2>Where to keep your picks</h2><p>Your picks are kept in this browser. Export them from the Magpie folder button in the top bar.</p><div class="btns"><button class="web-primary later">OK</button></div></div>';
    const go = step2.querySelector('.go');
    if (go) { go.title = 'Keep picks in a folder on this computer. No hotkey'; go.onclick = () => choose(); }
    const later = step2.querySelector('.later');
    later.title = 'Picks stay in this browser; the Magpie folder button in the top bar changes it later. No hotkey';
    later.onclick = () => { localStorage.setItem(DECIDED, 'browser'); hideStep2(); };
    step2.hidden = false;
  }
  return { render, maybeStep2, showSheet, choose };
}
