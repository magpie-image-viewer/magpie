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

// the browser version's IndexedDB: marks (folder path -> entries) and handles (remembered folders, magpiefolder.js)
export function openDb(name = 'magpie-web') {
  return new Promise((ok, no) => {
    const r = indexedDB.open(name, 2);
    r.onupgradeneeded = () => { for (const s of ['marks', 'handles']) if (!r.result.objectStoreNames.contains(s)) r.result.createObjectStore(s); };
    r.onsuccess = () => ok(r.result);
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
  // dir: a FileSystemDirectoryHandle with readwrite permission
  constructor(dir, data) { this.dir = dir; this.data = data; this.kind = 'folder'; this.name = dir.name; this.chain = Promise.resolve(); }
  static FILE = 'web-marks.json';
  static async open(dir) {
    let data = {};
    try {
      const t = JSON.parse(await (await (await dir.getFileHandle(FolderStore.FILE)).getFile()).text());
      if (t && t.format === FORMAT && t.folders && typeof t.folders === 'object') data = t.folders;
      else throw new Error(FolderStore.FILE + ' in this folder is not a Magpie browser marks file');
    } catch (e) {
      if (!(e && e.name === 'NotFoundError')) throw e;
    }
    return new FolderStore(dir, data);
  }
  // one write after another; createWritable writes a swap file and replaces the file on close
  save() {
    const body = JSON.stringify({ format: FORMAT, folders: this.data }, null, 1);
    this.chain = this.chain.then(async () => { const w = await (await this.dir.getFileHandle(FolderStore.FILE, { create: true })).createWritable(); await w.write(body); await w.close(); });
    return this.chain;
  }
  async marks(d) { return structuredClone(this.data[d] || {}); }
  async setMarks(d, ents) { this.data[d] = ents; await this.save(); }
  async update(d, fn) { const e = this.data[d] || {}; if (fn(e) !== false) { this.data[d] = e; await this.save(); } }
  async all() { return structuredClone(this.data); }
}

export class SwitchStore {
  constructor(cur) { this.cur = cur; }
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
