// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/main.js - starts the browser version inside the viewer page: the backend (backend.js) on the engine
// workers, answering the Service Worker's /api messages. window.magpieWeb lets the folder screens (and the checks)
// add folders.
import { Backend, WORKERS_KEY } from './backend.js';
import { SETTINGS_KEY as SCALE_KEY } from './blurscale.js';
import { loadScorer } from './score.js';
import { Pool, DEFAULT_SIZE } from './pool.js';
import { SessionLog } from './sessionlog.js';
import { Sources, HandleSource, FileListSource, fromFileList } from './sources.js';
import { openDb, IdbStore, MemoryStore, SwitchStore } from './store.js';
import { Ratings, IdbRatings, MemRatings, CsvRatings, RowLog } from './ratings.js';
import { Cull, IdbFolders, MemFolders, CULL_COLS, LOG_FILE, photoRefuse, setupCopyText, setupCopyDownload } from './cull.js';
const RATETOOLS_KEY = 'magpie-web-ratetools'; // localStorage: the Rating tools switch ('1' on, '0' off; none: on once a rating is stored)
import { RowCache } from './rowcache.js';
import { BUILD } from './buildid.js';
import { setupFolders } from './folders.js';
import { restore, remember, setupMagpieFolder } from './magpiefolder.js';
import { setupCopyPicks } from './copypicks.js';

// Open folder (POST /api/root/pick, as af_viewer.post_root_pick): the browser's folder dialog. Chromium: a directory
// handle opened for reading (showDirectoryPicker); other browsers: a folder input. -> {ok, root, open} or {cancelled}.
// The page's click is still the user's gesture here: the request came from it a moment ago.
async function pickFolder(sources, backend, upload = false, db = null) {
  let path;
  if (window.showDirectoryPicker && !upload) {
    let h;
    try { h = await window.showDirectoryPicker({ id: 'magpie-photos', mode: 'read' }); } catch (e) {
      if (e && e.name === 'AbortError') return { cancelled: true };
      throw e;
    }
    path = ((await sources.same(h)) || sources.add(new HandleSource(h))).path;
    if (db) await remember(db, 'photos', h).catch(() => {}); // opened again after a reload (magpiefolder.js)
  } else {
    const files = await new Promise(ok => {
      const i = document.createElement('input');
      i.type = 'file'; i.webkitdirectory = true; i.multiple = true;
      i.onchange = () => ok(i.files);
      i.oncancel = () => ok(null);
      i.click();
    });
    if (!files || !files.length) return { cancelled: true };
    path = sources.add(fromFileList(files)).path;
  }
  const dirs = await backend.tree(), first = dirs.find(d => (d.path === path || d.path.startsWith(path + '/')) && d.raw > 0);
  return { ok: true, root: path, open: first ? first.path : path };
}

export async function start() {
  const sources = new Sources();
  let saved = NaN;
  try { saved = Number(localStorage.getItem(WORKERS_KEY)); } catch (e) { /* no storage */ }
  const engine = new Pool(new URL('../engine/worker.js', import.meta.url), saved > 0 ? saved : DEFAULT_SIZE);
  engine.background(document.hidden);
  document.addEventListener('visibilitychange', () => engine.background(document.hidden));
  // marks: IndexedDB, or the Magpie folder once chosen (magpiefolder.js); memory when IndexedDB is missing
  let db = null, idb;
  try { db = await openDb(); idb = new IdbStore(db); } catch (e) { if (e && e.blocked) throw e; idb = new MemoryStore(); }
  const stores = new SwitchStore(idb);
  // the analysed rows are kept in IndexedDB for this build (rowcache.js); rows of older builds are deleted
  const rows = db ? new RowCache(db, BUILD) : null;
  if (rows) rows.prune().catch(() => {});
  // the session log (sessionlog.js): this page load's records, kept in this browser
  const log = db ? new SessionLog(db, { build: BUILD, workers: engine.size, cpus: navigator.hardwareConcurrency || null }) : null;
  // the ratings of Rating tools (ratings.js): web-ratings.csv in the Magpie folder once chosen, else IndexedDB; they move
  // with the marks; the Rating tools switch is kept in this browser
  const rhome = db ? new IdbRatings(db) : new MemRatings();
  const prefs = { get: () => { try { const v = localStorage.getItem(RATETOOLS_KEY); return v === null ? null : v === '1'; } catch { return null; } },
    set: v => { try { localStorage.setItem(RATETOOLS_KEY, v ? '1' : '0'); } catch { /* no storage */ } } };
  const ratings = new Ratings(rhome, prefs);
  // the Blur scale settings (reference source, pattern, reference noise, your reference per burst), as config.json natively
  const scalePrefs = { get: () => { try { return JSON.parse(localStorage.getItem(SCALE_KEY) || 'null'); } catch { return null; } },
    set: v => { try { localStorage.setItem(SCALE_KEY, JSON.stringify(v)); } catch { /* no storage: this session only */ } } };
  // Copy to folder (cull.js): granted folders in IndexedDB; the copy log beside the ratings (web-culls.csv)
  const chome = db ? new IdbRatings(db, 'culls') : new MemRatings(), clog = new RowLog(chome);
  const canPick = typeof window.showDirectoryPicker === 'function';
  const cull = new Cull({
    folders: db ? new IdbFolders(db) : new MemFolders(), log: clog,
    pick: canPick ? () => window.showDirectoryPicker({ id: 'magpie-copy', mode: 'readwrite' }).catch(e => { if (e && e.name === 'AbortError') return null; throw e; }) : null,
    refuse: photoRefuse(sources),
  });
  stores.onUse = async next => {
    await ratings.use(next.kind === 'folder' ? new CsvRatings(next.dir) : rhome);
    await clog.use(next.kind === 'folder' ? new CsvRatings(next.dir, { file: LOG_FILE, cols: CULL_COLS, need: ['path', 'dest', 'status'], what: 'copy log' }) : chome);
  };
  const backend = new Backend({ sources, engine, store: stores, rows, log, ratings, cull, scalePrefs, scorer: loadScorer(new URL('./scorewasm.js', import.meta.url).href) });
  // the folders the browser still allows are open before the page's first request
  const back = db ? await restore({ db, stores, sources }) : { photos: [], pending: [] };
  let ui = null, mf = null;
  const opened = async path => {
    ui && ui.sync(sources.list().length);
    mf && mf.maybeStep2();
    const dirs = await backend.tree(), first = dirs.find(d => (d.path === path || d.path.startsWith(path + '/')) && d.raw > 0);
    await window.loadTree(first ? first.path : path);
  };
  navigator.serviceWorker.onmessage = async ev => {
    if (!ev.data || ev.data.type !== 'magpie-api') return;
    const port = ev.ports[0];
    const t0 = performance.now();
    try {
      const r = await backend.handle(ev.data);
      if (log) log.http(ev.data.method || 'GET', ev.data.url, r.status, performance.now() - t0); // failed or slow only
      // a body the backend keeps (its image caches) goes as a copy; only a fresh one (r.own: a RAW render) is transferred
      let body = r.body;
      if (ArrayBuffer.isView(body)) body = r.own && !body.byteOffset && body.byteLength === body.buffer.byteLength ? body.buffer : body.slice().buffer;
      else if (body instanceof ArrayBuffer && !r.own) body = body.slice(0);
      port.postMessage({ status: r.status, headers: r.headers, body }, body instanceof ArrayBuffer && r.own ? [body] : []);
    } catch (e) {
      port.postMessage({ status: 500, headers: { 'Content-Type': 'text/plain' }, body: String((e && e.message) || e) });
    }
  };
  backend.pickFolder = () => pickFolder(sources, backend, false, db);
  window.magpieWeb = {
    backend, sources,
    addHandle: h => sources.add(new HandleSource(h)).path,
    addFiles: (files, name) => { const p = sources.add(fromFileList(files, name)).path; ui && ui.sync(sources.list().length); return p; },
    // Open folder from the page's buttons (folders.js): the dialog opens inside the click (a browser shows it only
    // during a user gesture), then the page opens the first folder with frames, as after POST /api/root/pick.
    // way 'upload': the folder input; 'fs': folder access (Chromium)
    openFolder: async way => {
      const upload = way === true || way === 'upload';
      try {
        const j = await pickFolder(sources, backend, upload, db);
        if (j.cancelled) {
          // a plain cancel needs no message; on Linux, where Chrome refuses folders under /run, a short hint
          if (!upload && /linux/i.test(navigator.userAgentData?.platform || navigator.platform || '')) window.toast('Tip: for a USB drive or your home folder, use Open folder via Upload');
          return;
        }
        await opened(j.root);
      } catch (e) {
        window.toast('Open folder failed: ' + ((e && e.message) || e), true);
      }
    },
    // a dropped folder: files = [{rel, file}] under its name
    addList: async (name, files) => opened(sources.add(new FileListSource(name, files)).path),
    // a folder dropped in Chromium comes as a directory handle: remembered like one opened with folder access
    addDirHandle: async h => { const p = ((await sources.same(h)) || sources.add(new HandleSource(h))).path; if (db) await remember(db, 'photos', h).catch(() => {}); return opened(p); },
    stores, db,
    // after the page's script: the folder buttons, the Magpie folder chip and the reconnect sheet
    setupFolders: async () => {
      ui = setupFolders({ open: way => window.magpieWeb.openFolder(way), addList: (n, f) => window.magpieWeb.addList(n, f), addDirHandle: h => window.magpieWeb.addDirHandle(h) });
      ui.sync(sources.list().length);
      if (db) mf = setupMagpieFolder({ db, stores, idb, sources, pending: back.pending, opened });
      setupCopyPicks({ backend });
      setupCopyText();
      if (!canPick) setupCopyDownload({ backend });
      if (back.photos.length && !(typeof S === 'object' && S && S.dir)) await opened(back.photos[0]); // S: the page's state
    },
  };
  return window.magpieWeb;
}
