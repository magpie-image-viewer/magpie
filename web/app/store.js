// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/store.js - the user's state of the browser version (marks for now). IdbStore keeps it in this browser's
// IndexedDB, so picks survive a reload: the backend stores each file's mark with the file's size and date and shows
// it again only on a file with the same ones (an uploaded folder opened again; another folder of the same name does
// not inherit). MemoryStore is the fallback when IndexedDB is not available. The Magpie folder store comes next.
// update(d, fn): fn(ents) changes the folder's entries in place and returns false to write nothing; one transaction,
// so marks posted at the same time do not overwrite each other.
export class MemoryStore {
  constructor() { this.m = new Map(); this.kind = 'memory'; }
  async marks(d) { return this.m.get(d) || {}; }
  async setMarks(d, ents) { this.m.set(d, ents); }
  async update(d, fn) { const e = this.m.get(d) || {}; if (fn(e) !== false) this.m.set(d, e); }
}

export class IdbStore {
  constructor(db) { this.db = db; this.kind = 'indexeddb'; }
  static open(name = 'magpie-web') {
    return new Promise((ok, no) => {
      const r = indexedDB.open(name, 1);
      r.onupgradeneeded = () => r.result.createObjectStore('marks');
      r.onsuccess = () => ok(new IdbStore(r.result));
      r.onerror = () => no(r.error);
    });
  }
  req(mode, fn) {
    return new Promise((ok, no) => {
      const t = this.db.transaction('marks', mode), r = fn(t.objectStore('marks'));
      t.oncomplete = () => ok(r.result);
      t.onerror = () => no(t.error);
      t.onabort = () => no(t.error || new Error('IndexedDB transaction aborted'));
    });
  }
  async marks(d) { return (await this.req('readonly', s => s.get(d))) || {}; }
  async setMarks(d, ents) { await this.req('readwrite', s => s.put(ents, d)); }
  async update(d, fn) {
    await this.req('readwrite', s => { const g = s.get(d); g.onsuccess = () => { const e = g.result || {}; if (fn(e) !== false) s.put(e, d); }; return g; });
  }
}

export async function openStore() {
  try { return await IdbStore.open(); } catch { return new MemoryStore(); }
}
