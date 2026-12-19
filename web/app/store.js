// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/store.js - the user's state of the browser version (marks for now), in one of three places:
//   IdbStore: this browser's IndexedDB (every browser; the default)
//   FolderStore: the Magpie folder, a folder on this computer the user chose (File System Access, Chromium), in its
//     file web-marks.json (not the native viewer's marks.json: the browser's folder paths are its own)
//   MemoryStore: when IndexedDB is not available
// SwitchStore is what the backend holds; it passes every call to the current one (magpiefolder.js switches it).
// Entries: {folder path: {key: {pick, reject, hero}}}, key = file name|size:date (backend.js markKey).
// update(d, fn): fn(ents) changes the folder's entries in place and returns false to write nothing; marks posted at
// the same time never overwrite each other (one IndexedDB transaction; one write after another in the folder).
export const FORMAT = 'magpie-web-marks/1';

export class MemoryStore {
  constructor() { this.m = new Map(); this.kind = 'memory'; }
  async marks(d) { return this.m.get(d) || {}; }
  async setMarks(d, ents) { this.m.set(d, ents); }
  async update(d, fn) { const e = this.m.get(d) || {}; if (fn(e) !== false) this.m.set(d, e); }
  async all() { return Object.fromEntries(this.m); }
}

// the browser version's IndexedDB: marks (folder path -> entries), handles (remembered folders, magpiefolder.js) and
// rows (the analysed rows, rowcache.js; version 3)
export function openDb(name = 'magpie-web') {
  return new Promise((ok, no) => {
    const r = indexedDB.open(name, 6); // 4: the session log ('logs', sessionlog.js); 5: the ratings ('ratings', ratings.js); 6: the copy log ('culls', cull.js)
    r.onupgradeneeded = () => {
      for (const s of ['marks', 'handles', 'rows', 'logs']) if (!r.result.objectStoreNames.contains(s)) r.result.createObjectStore(s);
      for (const s of ['ratings', 'culls']) if (!r.result.objectStoreNames.contains(s)) r.result.createObjectStore(s, { autoIncrement: true }); // rows in the order written
    };
    // another tab still runs an older Magpie and holds the old version open
    r.onblocked = () => no(Object.assign(new Error('Close the other Magpie tabs, then reload this one: they run an older version.'), { blocked: true }));
    r.onsuccess = () => {
      const db = r.result;
      // a newer Magpie in another tab needs the storage: let it go and say so
      db.onversionchange = () => { db.close(); window.toast && window.toast('Magpie was updated in another tab: reload this one', true); };
      ok(db);
    };
    r.onerror = () => no(r.error);
  });
}

export function idbReq(db, name, mode, fn) {
  return new Promise((ok, no) => {
    const t = db.transaction(name, mode), r = fn(t.objectStore(name));
    t.oncomplete = () => ok(r && r.result);
    t.onerror = () => no(t.error);
    t.onabort = () => no(t.error || new Error('IndexedDB transaction aborted'));
  });
}

export class IdbStore {
  constructor(db) { this.db = db; this.kind = 'browser'; }
  req(mode, fn) { return idbReq(this.db, 'marks', mode, fn); }
  async marks(d) { return (await this.req('readonly', s => s.get(d))) || {}; }
  async setMarks(d, ents) { await this.req('readwrite', s => s.put(ents, d)); }
  async update(d, fn) {
    await this.req('readwrite', s => { const g = s.get(d); g.onsuccess = () => { const e = g.result || {}; if (fn(e) !== false) s.put(e, d); }; return g; });
  }
  async clear() { await this.req('readwrite', s => s.clear()); }
  async all() {
    const [ks, vs] = await Promise.all([this.req('readonly', s => s.getAllKeys()), this.req('readonly', s => s.getAll())]);
    return Object.fromEntries(ks.map((k, i) => [k, vs[i]]));
  }
}

export class FolderStore {
  // dir: a FileSystemDirectoryHandle with readwrite permission. Every call reads the file again, and a change reads,
  // changes and writes it under one lock of this browser (Web Locks), so two tabs on one folder keep both their marks.
  constructor(dir) { this.dir = dir; this.kind = 'folder'; this.name = dir.name; }
  static FILE = 'web-marks.json';
  static async open(dir) { const s = new FolderStore(dir); await s.read(); return s; } // a foreign file throws here
  async read() {
    let t;
    try { t = JSON.parse(await (await (await this.dir.getFileHandle(FolderStore.FILE)).getFile()).text()); } catch (e) {
      if (e && e.name === 'NotFoundError') return {};
      throw e;
    }
    if (!(t && t.format === FORMAT && t.folders && typeof t.folders === 'object')) throw new Error(FolderStore.FILE + ' in this folder is not a Magpie browser marks file');
    return t.folders;
  }
  async write(data) { const w = await (await this.dir.getFileHandle(FolderStore.FILE, { create: true })).createWritable(); await w.write(JSON.stringify({ format: FORMAT, folders: data }, null, 1)); await w.close(); }
  locked(fn) { return navigator.locks ? navigator.locks.request('magpie-web-folder-store', fn) : fn(); }
  async marks(d) { return (await this.read())[d] || {}; }
  async setMarks(d, ents) { await this.locked(async () => { const data = await this.read(); data[d] = ents; await this.write(data); }); }
  async update(d, fn) { await this.locked(async () => { const data = await this.read(), e = data[d] || {}; if (fn(e) !== false) { data[d] = e; await this.write(data); } }); }
  async all() { return this.read(); }
}

export class SwitchStore {
  constructor(cur) { this.cur = cur; this.onUse = null; } // onUse(next): the ratings follow the marks (main.js)
  get kind() { return this.cur.kind; }
  marks(d) { return this.cur.marks(d); }
  setMarks(d, ents) { return this.cur.setMarks(d, ents); }
  update(d, fn) { return this.cur.update(d, fn); }
  all() { return this.cur.all(); }
  // switch to another store, taking the current store's entries along (they win: they are what the page shows).
  // Entries leave IndexedDB when they move into a folder, so an old browser copy never comes back over a later change
  // in the folder; a Magpie folder is the user's own and is left as it is.
  async use(next) {
    if (next === this.cur) return;
    const prev = this.cur, all = await prev.all();
    await mergeInto(next, all, true);
    this.cur = next;
    if (prev.kind === 'browser' && next.kind === 'folder') await prev.clear();
    if (this.onUse) await this.onUse(next);
  }
}

// add entries {folder: {key: mark}} to a store; overwrite: an entry the store has is replaced (import), else kept
export async function mergeInto(store, folders, overwrite = false) {
  let n = 0;
  for (const [d, ents] of Object.entries(folders || {})) {
    if (!ents || typeof ents !== 'object') continue;
    await store.update(d, cur => {
      let changed = false;
      for (const [k, m] of Object.entries(ents)) if (m && typeof m === 'object' && (overwrite || !(k in cur))) { cur[k] = { pick: m.pick ? 1 : 0, reject: m.reject && !m.pick ? 1 : 0, hero: m.hero ? 1 : 0 }; changed = true; n++; }
      return changed;
    });
  }
  return n;
}
